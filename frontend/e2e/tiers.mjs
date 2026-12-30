// 버튼이 정해진 모양(채움, 테두리, 글자, 필터) 가운데 하나를 쓰는지 소스와 화면에서 검사한다
// LABEL을 주면 학생 화면과 로그인의 계산된 스타일을 JSON으로 남기고, COMPARE를 주면 앞의 것과 비교한다
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import ts from "typescript"
import { OUT, PASSWORD, check, fail, finish, launch, sleep } from "./browser.mjs"

const LABEL = process.env.LABEL || "now",
  COMPARE = process.env.COMPARE
const WIDTH = Number(process.env.WIDTH || 1280),
  HEIGHT = Number(process.env.HEIGHT || 900)
const SRC = new URL("../src/", import.meta.url)

// 소스 검사 1. <button>의 className
const TIERS = new Set([
  "fill-button",
  "line-button",
  "link-button",
  "chip",
  "calendar-cell",
  "take-primary",
  "take-skip",
  "take-exit",
  "go-number",
  "drawing-tab",
  "drawing-slot-view",
])
const SUBMIT_EXEMPT = [
  "pages/LoginPage.tsx",
  "pages/SetupPage.tsx",
  "pages/RestorePage.tsx",
  "components/SessionExpired.tsx",
  "components/TrialDoor.tsx",
]
function tsxFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? tsxFiles(path) : name.endsWith(".tsx") ? [path] : []
  })
}
// 조건식은 두 갈래를 모두 본다
function tiered(value) {
  if (!value) return false
  if (ts.isJsxExpression(value) || ts.isParenthesizedExpression(value))
    return tiered(value.expression)
  if (ts.isConditionalExpression(value)) return tiered(value.whenTrue) && tiered(value.whenFalse)
  let text = null
  if (ts.isStringLiteral(value) || ts.isNoSubstitutionTemplateLiteral(value)) text = value.text
  if (ts.isTemplateExpression(value))
    text = [value.head.text, ...value.templateSpans.map((span) => span.literal.text)].join("\0")
  return text !== null && text.split(/\s+/).some((name) => TIERS.has(name))
}
const srcDir = decodeURIComponent(SRC.pathname).replace(/^\/([A-Za-z]:)/, "$1")
const untiered = []
let buttons = 0
for (const file of tsxFiles(srcDir)) {
  const rel = file.slice(srcDir.length).replace(/\\/g, "/")
  const source = ts.createSourceFile(
    file,
    readFileSync(file, "utf8"),
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX,
  )
  const visit = (node) => {
    if (
      (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) &&
      node.tagName.getText(source) === "button"
    ) {
      buttons++
      const attr = (name) =>
        node.attributes.properties.find(
          (one) => ts.isJsxAttribute(one) && one.name.getText(source) === name,
        )?.initializer
      const exempt = SUBMIT_EXEMPT.includes(rel) && attr("type")?.text === "submit"
      if (!exempt && !tiered(attr("className")))
        untiered.push(
          `${rel}:${source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1}`,
        )
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
}
check(
  `소스: 정해진 모양이 아닌 <button> 없음(${buttons}개, 예외는 로그인 모양의 제출 버튼과 자기 모양 버튼)`,
  buttons > 0 && untiered.length === 0,
  untiered.join(" "),
)

// 소스 검사 2. 요소 선택자로 버튼의 모양을 정한 규칙. 특이도가 클래스보다 높아 모양을 덮어쓴다
const CSS_EXEMPT = new Set([".login form button", ".login form button:disabled"])
function splitTop(text, isSeparator) {
  const parts = [""]
  let depth = 0
  for (const c of text) {
    if (c === "(" || c === "[") depth++
    if (c === ")" || c === "]") depth--
    if (depth === 0 && isSeparator(c)) parts.push("")
    else parts[parts.length - 1] += c
  }
  return parts.map((part) => part.trim()).filter((part) => part !== "")
}
const css = readFileSync(new URL("index.css", SRC), "utf8").replace(/\/\*[\s\S]*?\*\//g, " ")
const selectors = []
let from = 0
for (const mark of css.matchAll(/[{};]/g)) {
  const head = css.slice(from, mark.index).trim()
  if (mark[0] === "{" && head !== "" && !head.startsWith("@"))
    selectors.push(...splitTop(head, (c) => c === ",").map((one) => one.replace(/\s+/g, " ")))
  from = mark.index + 1
}
const elementRules = selectors.filter(
  (one) =>
    /(^|[(,\s])button(?![\w-])/.test(splitTop(one, (c) => /[\s>+~]/.test(c)).at(-1) ?? "") &&
    !CSS_EXEMPT.has(one),
)
check(
  `index.css: 요소 선택자로 버튼 모양을 정한 규칙 없음(선택자 ${selectors.length}개, '.login form button'만 예외)`,
  selectors.length > 0 && elementRules.length === 0,
  elementRules.join(" | "),
)

// 화면 검사
const browser = await launch()
const page = await browser.firstPage()
const { evaluate, waitFor, go, fill, api, resize, shot } = page

const click = (sel) =>
  evaluate(
    `(() => { const el = document.querySelector(${JSON.stringify(sel)}); if (!el) return 'MISSING'; el.click(); return 'clicked' })()`,
  )
const clickText = (sel, text) =>
  evaluate(
    `(() => { const el = [...document.querySelectorAll(${JSON.stringify(sel)})].find((e) => e.textContent.trim() === ${JSON.stringify(text)}); if (!el) return 'MISSING'; el.click(); return 'clicked' })()`,
  )

const AUDIT = `(() => {
  const tier = '.fill-button, .line-button, .link-button, .chip, .calendar-cell'
  const loose = [...document.querySelectorAll('.app-header button, .app-main button')].filter((b) => !b.matches(tier)).map((b) => b.textContent.trim().slice(0, 20))
  const forms = [...document.querySelectorAll('.app-main form')].map((f) => f.querySelectorAll('.fill-button').length).filter((n) => n > 1)
  return { loose, forms, buttons: document.querySelectorAll('.app-header button, .app-main button').length }
})()`
// 창을 열지 못한 채 통과하지 않도록 shown이 보일 때만 센다
async function audit(state, shown, clicked = "clicked") {
  if (clicked === "MISSING" || !(await waitFor(shown, 5000))) {
    check(
      `${state}: 열리지 않음`,
      false,
      clicked === "MISSING" ? "누를 버튼을 찾지 못함" : `안 보임: ${shown}`,
    )
    return
  }
  await sleep(200)
  const r = await evaluate(AUDIT)
  check(
    `${state}: 정해진 모양이 아닌 버튼과 채움 버튼이 둘 이상인 폼이 없다(버튼 ${r?.buttons ?? "?"}개)`,
    !!r && r.buttons > 0 && r.loose.length === 0 && r.forms.length === 0,
    r ? JSON.stringify({ loose: r.loose, forms: r.forms }) : "no result",
  )
}

// 케이스 화면의 2단. 화면 순서가 코드 순서와 같고 가로로 넘치지 않아야 한다
const LAYOUT = `(() => {
  const root = document.querySelector('.app-main .case')
  if (!root) return null
  const moved = [root, ...root.querySelectorAll('*')].filter((el) => { const s = getComputedStyle(el); return s.order !== '0' || s.flexDirection.endsWith('-reverse') || s.flexWrap === 'wrap-reverse' || s.gridAutoFlow.includes('dense') })
  const columns = root.querySelector(':scope > .case-columns')
  const placed = columns ? [...columns.children].filter((el) => { const s = getComputedStyle(el); return s.gridColumnStart !== 'auto' || s.gridRowStart !== 'auto' }) : []
  const main = columns?.querySelector(':scope > .case-main'), side = columns?.querySelector(':scope > .case-side')
  const m = main?.getBoundingClientRect(), d = side?.getBoundingClientRect()
  const mf = main?.firstElementChild?.getBoundingClientRect(), df = side?.firstElementChild?.getBoundingClientRect()
  return {
    asides: root.querySelectorAll('aside, [role=complementary]').length, moved: moved.map((el) => String(el.className)), placed: placed.map((el) => el.className),
    scrollX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    overflow: Math.max(main ? main.scrollWidth - main.clientWidth : 0, side ? side.scrollWidth - side.clientWidth : 0),
    columns: !!columns, grid: !!columns && getComputedStyle(columns).display === 'grid', history: !!side?.querySelector(':scope > .history'),
    sideBy: !!(m && d && mf && df) && m.right <= d.left && Math.abs(mf.top - df.top) < 1, below: !!(m && d) && d.top >= m.bottom - 1,
  }
})()`
async function layout(state, { columns = true } = {}) {
  if (columns) await waitFor("!!document.querySelector('.case-side .history-title')", 5000)
  const r = await evaluate(LAYOUT)
  const two = WIDTH >= 1000
  const shape = columns
    ? two
      ? "2단(왼쪽 열 케이스 | 오른쪽 열 검사 이력)"
      : "1단(검사 이력이 아래)"
    : "2단 없음"
  check(
    `${state}: 배치 ${shape}, 화면 순서가 코드 순서와 같고 가로 스크롤 없음`,
    !!r &&
      r.asides === 0 &&
      r.moved.length === 0 &&
      r.placed.length === 0 &&
      r.scrollX <= 0 &&
      r.overflow <= 0 &&
      (columns
        ? r.columns && r.history && (two ? r.grid && r.sideBy : !r.grid && r.below)
        : !r.columns),
    r ?? "no result",
  )
}

// 비교할 계산된 스타일
const PROPS = [
  "font-family",
  "font-size",
  "font-weight",
  "line-height",
  "letter-spacing",
  "color",
  "background-color",
  "border-top-width",
  "border-top-style",
  "border-top-color",
  "border-radius",
  "padding-top",
  "padding-right",
  "padding-bottom",
  "padding-left",
  "box-shadow",
  "text-decoration-line",
]
const styles = {}
async function record(group, selectors) {
  const got = await evaluate(
    `(() => { const out = {}; for (const sel of ${JSON.stringify(selectors)}) { const el = document.querySelector(sel); if (!el) { out[sel] = null; continue } const s = getComputedStyle(el); out[sel] = Object.fromEntries(${JSON.stringify(PROPS)}.map((p) => [p, s.getPropertyValue(p)])) } return out })()`,
  )
  styles[group] = got
  const missing = Object.entries(got ?? {})
    .filter(([, v]) => v === null)
    .map(([k]) => k)
  if (missing.length) console.log(`  (${group}: 없는 요소 ${missing.join(", ")})`)
}

try {
  await resize(WIDTH, HEIGHT)
  await go("/login")
  await waitFor("!!document.querySelector('input[type=email]')")
  await record("login", [
    ".brand",
    ".login h2",
    ".login label",
    ".login input",
    ".login form button",
  ])
  await page.login()

  await audit("홈", "!!document.querySelector('.dash-main')")
  await audit(
    "홈 '상담일지 추가' 칸",
    "!!document.querySelector('.dash-main .schedule-form')",
    await clickText(".dash-label button", "상담일지 추가"),
  )
  await audit(
    "헤더 알림 창",
    "!!document.querySelector('.alerts-panel')",
    await click(".alerts-button"),
  )
  await click(".alerts-button")
  await sleep(200)
  await audit(
    "헤더 관리 창",
    "!!document.querySelector('.manage-panel') && !document.querySelector('.manage-status').textContent.includes('불러오는 중')",
    await click(".manage-button"),
  )
  await click(".manage-button")
  await sleep(200)

  await go("/students")
  await audit("학생 목록", "!!document.querySelector('.student-table')")
  await go("/students?tab=closed")
  await audit(
    "학생 목록 '종결' 탭",
    "document.querySelector('.students-tabs .chip[aria-pressed=true]')?.textContent.startsWith('종결') && !document.querySelector('.students').textContent.includes('불러오는 중')",
  )
  await go("/students/new")
  await audit("학생 등록", "!!document.querySelector('form.register-one')")
  await audit(
    "학생 등록 '명단 업로드' 창",
    "!!document.querySelector('.modal input[name=file]')",
    await clickText(".page-head button", "명단 업로드 (CSV)"),
  )

  const rows = (await api("GET", "/api/students")).body
  const haru = rows.find((row) => row.display_code === "2-1-07")
  await go(`/cases/${haru.latest_case.id}`)
  await waitFor("!!document.querySelector('.case-head')")
  await record("counselor-back", [".case > .link-button"])
  await audit("케이스", "!!document.querySelector('.case-next')")
  await layout("케이스")
  await shot(`tiers-${LABEL}-case.png`)
  await audit(
    "케이스 '학생 정보' 칸",
    "!!document.querySelector('.student-info')",
    await click(".student-info-button"),
  )
  await layout("케이스 '학생 정보' 칸")
  await click(".student-info-button")
  await waitFor("!document.querySelector('.student-info')")
  await audit(
    "케이스 '상담일지 추가' 창",
    "!!document.querySelector('.case .schedule-form')",
    await clickText(".notes-head button", "상담일지 추가"),
  )
  await layout("케이스 '상담일지 추가' 창")
  await clickText(".modal .note-form-buttons button", "취소")
  await waitFor("!document.querySelector('.modal')", 3000)
  await audit(
    "케이스 '종결' 칸",
    "!!document.querySelector('.case-close')",
    await clickText(".case-meta button", "종결"),
  )
  await layout("케이스 '종결' 칸")
  await go(`/cases/${haru.latest_case.id}`)
  await waitFor("!!document.querySelector('.note-actions')")
  await audit(
    "케이스 일지 '수정'",
    "!!document.querySelector('li.note .note-form')",
    await clickText(".note-actions button", "수정"),
  )
  await layout("케이스 일지 '수정'")
  await audit(
    "케이스 삭제한 일지 펼침",
    "!!document.getElementById('discarded-notes')",
    await click(".discarded-notes > button"),
  )
  await layout("케이스 삭제한 일지 펼침")

  const noCase = rows.find((row) => row.latest_case === null)
  if (!noCase) {
    check("학생 화면 '학생 정보' 칸: 케이스 없는 담당 학생이 없음(seed)", false)
  } else {
    await go(`/students/${noCase.id}`)
    await waitFor("!!document.querySelector('.student-info-button')")
    await audit(
      "학생 화면 '학생 정보' 칸",
      "!!document.querySelector('.student-info')",
      await click(".student-info-button"),
    )
    await layout("학생 화면", { columns: false })
  }
  await go("/assess")
  await audit("검사 시작", "!!document.querySelector('.assess-start')")
  await go("/schedule")
  await audit("월간 일정", "!!document.querySelector('.calendar-cell')")
  await audit(
    "월간 날짜 창(오늘)",
    "!!document.querySelector('.modal .schedule-list')",
    await click(".calendar-cell[aria-current=date]"),
  )
  await audit(
    "월간 날짜 창 '시각 변경'",
    "!!document.querySelector('.modal .schedule-move')",
    await clickText(".modal .schedule-actions button", "시각 변경"),
  )
  await clickText(".modal .schedule-move button", "취소")
  await waitFor("!document.querySelector('.modal .schedule-move')")
  await audit(
    "월간 날짜 창 '상담일지 추가'",
    "!!document.querySelector('.modal .schedule-form')",
    await clickText(".modal-head button", "상담일지 추가"),
  )

  // 종이 실시는 API로 만들고 끝나면 삭제한다
  const run =
    (await api("GET", `/api/students/${haru.id}/runs`)).body?.runs?.find(
      (one) => one.finished_at !== null,
    ) ?? null
  if (!run) {
    check("검사 결과: 2-1-07의 마친 실시가 없음(seed)", false)
  } else {
    await go(`/runs/${run.id}`)
    await audit("검사 결과", "!!document.querySelector('.result-summary')")
  }
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10)
  const paper = await api("POST", "/api/runs", {
    student_id: haru.id,
    assessment_id: "phq_a",
    mode: "paper",
    administered_on: today,
  })
  if (paper.status !== 201) {
    check(`종이 입력: 종이 실시를 만들지 못함(${paper.status})`, false)
  } else {
    await go(`/runs/${paper.body.id}/paper`)
    await audit("종이 입력", "!!document.querySelector('.paper')")
    await go(`/runs/${paper.body.id}`)
    await audit("실시 중 결과", "!!document.querySelector('.result-open')")
    await api("DELETE", `/api/runs/${paper.body.id}`)
  }

  await go("/")
  await waitFor("!!document.querySelector('.dash-main')")
  await clickText(".app-header button", "잠금")
  check(
    "헤더의 '잠금'을 누르면 잠금 창이 뜬다",
    await waitFor("!!document.querySelector('.relogin')", 5000),
  )
  await record("relogin", [
    ".relogin",
    ".relogin h2",
    ".relogin p",
    ".relogin input",
    ".relogin form button",
    ".relogin .link-button",
  ])
  await shot(`tiers-${LABEL}-relogin.png`)
  await fill(".relogin input[type=password]", PASSWORD)
  await evaluate("document.querySelector('.relogin form button').click()")
  await waitFor("!document.querySelector('.relogin')", 8000)

  const take = await api("POST", "/api/runs", {
    student_id: haru.id,
    assessment_id: "phq_a",
    mode: "onscreen",
  })
  if (take.status !== 201) {
    check(`학생 검사 화면: 검사 모드 실시를 만들지 못함(${take.status})`, false)
  } else {
    await evaluate(`sessionStorage.setItem('ieumnote.testRun', '${take.body.id}')`)
    await go(`/runs/${take.body.id}/take`)
    await waitFor("!!document.querySelector('.take-card')", 8000)
    await record("take-intro", [
      ".take-page",
      ".take-bar",
      ".take-exit",
      ".take-card",
      ".take-title",
      ".take-question",
      ".take-text",
      ".take-primary",
      ".take-help",
      ".take-phone",
    ])
    await shot(`tiers-${LABEL}-take-intro.png`)
    await evaluate("document.querySelector('.take-primary').click()")
    await waitFor("!!document.querySelector('.take-option')", 5000)
    await record("take-item", [
      ".take-instruction",
      "legend.take-question",
      ".take-option",
      ".take-skip",
      ".take-note",
      ".take-nav .take-primary",
      ".take-count",
      ".take-hint",
      ".take-progress",
    ])
    await shot(`tiers-${LABEL}-take-item.png`)
    await evaluate("document.querySelector('.take-exit').click()")
    await waitFor("!!document.querySelector('.take-password')", 5000)
    await record("take-exit", [
      ".take-body h2.take-question",
      ".take-field",
      ".take-password",
      ".take-nav .link-button",
    ])
    await shot(`tiers-${LABEL}-take-exit.png`)
    await evaluate("sessionStorage.removeItem('ieumnote.testRun')")
    await api("DELETE", `/api/runs/${take.body.id}`)
  }

  writeFileSync(`${OUT}/tiers-${LABEL}.json`, JSON.stringify(styles, null, 1))
  console.log(`  학생 화면 스타일: ${OUT}/tiers-${LABEL}.json`)
  if (COMPARE) {
    const before = JSON.parse(readFileSync(COMPARE, "utf8"))
    const diffs = []
    for (const [group, sels] of Object.entries(before)) {
      for (const [sel, props] of Object.entries(sels ?? {})) {
        for (const [prop, value] of Object.entries(props ?? {})) {
          const now = styles[group]?.[sel]?.[prop]
          if (now !== value) diffs.push(`${group} ${sel} ${prop}: ${value}에서 ${now}`)
        }
      }
    }
    check(
      "학생 검사 화면, 로그인, 잠금 창, '← 돌아가기'의 모양이 그대로다",
      diffs.length === 0,
      diffs.slice(0, 12).join(" | "),
    )
  }
} catch (err) {
  fail(err)
} finally {
  await finish(browser)
}
