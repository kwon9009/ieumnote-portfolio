// F4-3: 단추 3층 지킴이 — 상담사 화면의 단추가 모두 계층 클래스(채움 · 테두리 · 글자만 · 칩)를 달았는지, 원소 선택자로 단추 모양을 주는 CSS 규칙이 없는지,
// 폼마다 채움이 하나 이하인지, 학생 검사 화면 · 로그인 · 잠금 창의 모양이 그대로인지(계산 스타일을 JSON으로 남겨 전후 비교) 본다. 시연 데이터(seed)가 든 서버에서.
// F4-4-b: 케이스 화면 배치도 본다 — 화면 순서 = 코드 순서(order · 뒤집기 · grid 열 위치 지정 · aside 없음), 가로 스크롤 없음, 펼친 입력창이 열 폭을 넘지 않음,
// 화면 폭 1000px 이상이면 이름 줄 아래가 2단(왼쪽 열 케이스 | 오른쪽 열 검사 이력, 두 열의 첫 줄이 같은 높이), 좁으면 1단(이력이 아래).
// 학생 화면(케이스가 없는 학생)은 .case-columns 없이 .case 자체가 격자다: 왼쪽 상담일지, 오른쪽 검사 이력 (F22-e)
// 환경변수: BASE · EDGE · PROFILE · DEMO_PASSWORD(scenario.mjs와 같음), OUT(JSON · 스크린숏 폴더, 기본 e2e/out), LABEL(JSON 이름, 기본 now),
// COMPARE(앞서 남긴 JSON 경로 — 주면 학생 화면 스타일이 하나라도 다르면 실패), WIDTH · HEIGHT(화면 크기, 기본 1280 × 900 — 케이스 배치는 2단 경계 바로 위아래인 1200 · 1199로 돌린다)
import { spawn } from "node:child_process"
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs"
import { join, resolve } from "node:path"
import ts from "typescript" // .tsx를 읽는 데만 — 빌드(tsc)에 쓰는 devDependencies 그대로
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9364, BASE = process.env.BASE || "http://localhost:5173", PROFILE = resolve(process.env.PROFILE || "e2e/profiles/tiers"), OUT = process.env.OUT || "e2e/out" // 절대 경로로 — 상대 경로를 주면 Edge가 뜨자마자 꺼진다
const LABEL = process.env.LABEL || "now", COMPARE = process.env.COMPARE
const WIDTH = Number(process.env.WIDTH || 1280), HEIGHT = Number(process.env.HEIGHT || 900)
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!"
const SRC = new URL("../src/", import.meta.url)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

let passed = 0, total = 0
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail !== "" ? `  — ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`) }

// ── 정적 검사 ① 소스의 <button>마다 className에 계층 클래스가 있는가 — 조건에 따라서만 그려지는 단추까지 본다.
// TypeScript 파서로 읽으므로 주석 · 문자열 속 따옴표나 '<button'에 흔들리지 않는다. className을 낱말로 나눠 이름이 꼭 맞아야 한다('period-chip'은 'chip'이 아니다).
// 예외: 자기 모양을 가진 버튼은 그 이름으로 통과한다. 달력 칸(calendar-cell), 학생 검사 화면 버튼(take-*), 출석번호 버튼(go-number),
// 그림검사 기록 창의 탭(drawing-tab)과 그림을 크게 보는 버튼(drawing-slot-view, 그림 자체가 버튼이다). 자기 모양 버튼은 태블릿 크기 규칙도 따로 받아야 한다(index.css의 pointer: coarse).
// 제출 버튼(type="submit")이 '.login form button' 모양을 쓰는 화면도 예외다: 로그인, 첫 등록, 백업에서 복원, 잠금 창
const TIERS = new Set(["fill-button", "line-button", "link-button", "chip", "calendar-cell", "take-primary", "take-skip", "take-exit", "go-number", "drawing-tab", "drawing-slot-view"])
const SUBMIT_EXEMPT = ["pages/LoginPage.tsx", "pages/SetupPage.tsx", "pages/RestorePage.tsx", "components/SessionExpired.tsx", "components/TrialDoor.tsx"]
function tsxFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? tsxFiles(path) : name.endsWith(".tsx") ? [path] : []
  })
}
// className 값의 모든 갈래에 계층 이름이 있는가 — 조건식(a ? "x" : "y")은 두 갈래 다, 모르는 식(변수 · 함수 호출)은 '없음'으로 본다
function tiered(value) {
  if (!value) return false
  if (ts.isJsxExpression(value) || ts.isParenthesizedExpression(value)) return tiered(value.expression)
  if (ts.isConditionalExpression(value)) return tiered(value.whenTrue) && tiered(value.whenFalse)
  let text = null
  if (ts.isStringLiteral(value) || ts.isNoSubstitutionTemplateLiteral(value)) text = value.text
  if (ts.isTemplateExpression(value)) text = [value.head.text, ...value.templateSpans.map((span) => span.literal.text)].join("\0") // `chip ${…}` — 끼운 값에 붙은 조각은 이름으로 치지 않는다
  return text !== null && text.split(/\s+/).some((name) => TIERS.has(name))
}
const srcDir = decodeURIComponent(SRC.pathname).replace(/^\/([A-Za-z]:)/, "$1")
const untiered = []
let buttons = 0
for (const file of tsxFiles(srcDir)) {
  const rel = file.slice(srcDir.length).replace(/\\/g, "/")
  const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const visit = (node) => {
    if ((ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) && node.tagName.getText(source) === "button") {
      buttons++
      const attr = (name) => node.attributes.properties.find((one) => ts.isJsxAttribute(one) && one.name.getText(source) === name)?.initializer
      const exempt = SUBMIT_EXEMPT.includes(rel) && attr("type")?.text === "submit"
      if (!exempt && !tiered(attr("className"))) untiered.push(`${rel}:${source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1}`)
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
}
check(`소스: 계층 클래스 없는 <button> 없음(${buttons}개, 예외는 로그인 모양의 제출 버튼과 자기 모양 버튼)`, buttons > 0 && untiered.length === 0, untiered.join(" "))

// ── 정적 검사 ② index.css에 원소 선택자로 단추 모양을 주는 규칙(.note-form button 같은)이 없는가 — 특이도가 계층 클래스보다 높아서
// 클래스를 바르게 달아도 모양을 덮는다. 선택자를 쉼표로 나눠 마지막 덩어리에 'button'이 있으면 잡는다. '.login form button'만 예외
const CSS_EXEMPT = new Set([".login form button", ".login form button:disabled"])
function splitTop(text, isSeparator) { // 괄호 · 대괄호 밖의 구분자로만 나눈다 — ':is(a, b)'의 쉼표나 '[class~="x"]'는 그대로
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
for (const mark of css.matchAll(/[{};]/g)) { // '{' 바로 앞이 선택자 목록 — @media 같은 at-규칙 머리는 뺀다
  const head = css.slice(from, mark.index).trim()
  if (mark[0] === "{" && head !== "" && !head.startsWith("@")) selectors.push(...splitTop(head, (c) => c === ",").map((one) => one.replace(/\s+/g, " ")))
  from = mark.index + 1
}
const elementRules = selectors.filter((one) => /(^|[(,\s])button(?![\w-])/.test(splitTop(one, (c) => /[\s>+~]/.test(c)).at(-1) ?? "") && !CSS_EXEMPT.has(one))
check(`index.css: 원소 선택자로 단추 모양을 주는 규칙 없음(선택자 ${selectors.length}개 — '.login form button'만 예외)`, selectors.length > 0 && elementRules.length === 0, elementRules.join(" | "))

// ── 브라우저
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((resolve) => { const n = ++id; pending.set(n, resolve); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 100) { if (await evaluate(expr)) return true; await sleep(100) } return false }
async function go(url) { await send("Page.navigate", { url }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(400) }
const fill = (selector, value) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
// 누르기 — 찾지 못하면 'MISSING'(audit가 실패로 센다)
const click = (sel) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); if (!el) return 'MISSING'; el.click(); return 'clicked' })()`)
const clickText = (sel, text) => evaluate(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(sel)})].find((e) => e.textContent.trim() === ${JSON.stringify(text)}); if (!el) return 'MISSING'; el.click(); return 'clicked' })()`)
const shot = async (name) => { const r = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.result.data, "base64")) }
const api = (method, path, body) => evaluate(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }${body ? `, body: ${JSON.stringify(JSON.stringify(body))}` : ""} }).then(async (r) => ({ status: r.status, body: r.status === 204 ? null : await r.json() }))`)

// 상담사 화면 한 상태: 계층 클래스 없는 단추 수 · 채움이 둘 이상인 폼
const AUDIT = `(() => {
  const tier = '.fill-button, .line-button, .link-button, .chip, .calendar-cell'
  const loose = [...document.querySelectorAll('.app-header button, .app-main button')].filter((b) => !b.matches(tier)).map((b) => b.textContent.trim().slice(0, 20))
  const forms = [...document.querySelectorAll('.app-main form')].map((f) => f.querySelectorAll('.fill-button').length).filter((n) => n > 1)
  return { loose, forms, buttons: document.querySelectorAll('.app-header button, .app-main button').length }
})()`
// 그 상태를 알리는 요소(shown)가 보일 때만 감사한다 — 누를 단추를 못 찾았거나(clicked가 'MISSING') 칸이 안 열리면 실패.
// 단추 글자나 선택자가 바뀌어 칸을 못 연 채로 통과하지 않게
async function audit(state, shown, clicked = "clicked") {
  if (clicked === "MISSING" || !(await waitFor(shown, 5000))) {
    check(`${state}: 열리지 않음`, false, clicked === "MISSING" ? "누를 단추를 찾지 못함" : `안 보임: ${shown}`)
    return
  }
  await sleep(200)
  const r = await evaluate(AUDIT)
  check(`${state}: 계층 없는 단추 0 · 채움 둘 이상인 폼 0 (단추 ${r?.buttons ?? "?"}개)`, !!r && r.buttons > 0 && r.loose.length === 0 && r.forms.length === 0, r ? JSON.stringify({ loose: r.loose, forms: r.forms }) : "no result")
}

// 케이스 배치 (F4-4-b): 화면 순서 = 코드 순서 — 케이스 안 어디에도 order · 뒤집기(*-reverse) · dense가 없고, 두 열은 grid 위치를 지정하지 않는다.
// aside(따로 읽는 영역)도 없다. 가로 스크롤이 없고 열 안의 펼친 입력창 · 그래프(학생 정보 · 일정 추가 · 종결 · 일지 수정)가 열 폭을 넘지 않는다.
// 오른쪽 열엔 검사 이력이 있고, 2단이면 두 열의 첫 내용(상태 표시줄 · '검사 이력' 제목)이 같은 높이에서 시작한다 — 열 상자 자체는 grid라 늘 같은 높이라서 첫 내용끼리 본다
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
  if (columns) await waitFor("!!document.querySelector('.case-side .history-title')", 5000) // 검사 이력은 따로 받아 온다 — 오른쪽 열이 찬 뒤에 잰다
  const r = await evaluate(LAYOUT)
  const two = WIDTH >= 1000 // index.css의 .case-columns 경계와 같은 값(전엔 1200이라 적혀 있었다. F22-e에서 맞춤)
  const shape = columns ? (two ? "2단(왼쪽 열 케이스 | 오른쪽 열 검사 이력)" : "1단(검사 이력이 아래)") : "2단 없음"
  check(`${state}: 배치 ${shape} · 화면 순서 = 코드 순서 · 가로 스크롤 없음`, !!r && r.asides === 0 && r.moved.length === 0 && r.placed.length === 0 && r.scrollX <= 0 && r.overflow <= 0
    && (columns ? r.columns && r.history && (two ? r.grid && r.sideBy : !r.grid && r.below) : !r.columns), r ?? "no result")
}

// 학생 검사 화면 · 로그인 · 잠금 창: 계산 스타일 — 이 단위가 바꾸면 안 되는 모양
const PROPS = ["font-family", "font-size", "font-weight", "line-height", "letter-spacing", "color", "background-color", "border-top-width", "border-top-style", "border-top-color",
  "border-radius", "padding-top", "padding-right", "padding-bottom", "padding-left", "box-shadow", "text-decoration-line"]
const styles = {}
async function record(group, selectors) {
  const got = await evaluate(`(() => { const out = {}; for (const sel of ${JSON.stringify(selectors)}) { const el = document.querySelector(sel); if (!el) { out[sel] = null; continue } const s = getComputedStyle(el); out[sel] = Object.fromEntries(${JSON.stringify(PROPS)}.map((p) => [p, s.getPropertyValue(p)])) } return out })()`)
  styles[group] = got
  const missing = Object.entries(got ?? {}).filter(([, v]) => v === null).map(([k]) => k)
  if (missing.length) console.log(`  (${group}: 없는 요소 ${missing.join(", ")})`)
}

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다 — EDGE(${EDGE}) · PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true })
    if (m.method === "Runtime.exceptionThrown") console.log("  [page exception]", JSON.stringify(m.params.exceptionDetails).slice(0, 300))
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false })

  // 로그인 화면
  await go(`${BASE}/login`)
  await waitFor("!!document.querySelector('input[type=email]')")
  await record("login", [".brand", ".login h2", ".login label", ".login input", ".login form button"])
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await evaluate("document.querySelector('button[type=submit]').click()")
  check("로그인 → 홈", await waitFor("location.pathname === '/' && !!document.querySelector('.dash-main')", 15000))
  await sleep(600)

  // 홈 · '일정 추가' 칸 · 알림 창 · 관리 창(F5-2b)
  await audit("홈", "!!document.querySelector('.dash-main')")
  await audit("홈 '상담일지 추가' 칸", "!!document.querySelector('.dash-main .schedule-form')", await clickText(".dash-label button", "상담일지 추가"))  // 일정 칸은 왼쪽 열 (결정 60)
  await audit("머리말 알림 창", "!!document.querySelector('.alerts-panel')", await click(".alerts-button"))
  await click(".alerts-button"); await sleep(200)
  await audit("헤더 관리 창", "!!document.querySelector('.manage-panel') && !document.querySelector('.manage-status').textContent.includes('불러오는 중')", await click(".manage-button"))
  await click(".manage-button"); await sleep(200)

  // 학생 목록, '종결' 탭, 학생 등록. 전의 '담당 없음' 선택 버튼은 진행 상태 탭(진행중, 종결, 전체)으로 바뀌었다 (F18-g, 검사는 F22-c에서 맞춤)
  await go(`${BASE}/students`)
  await audit("학생 목록", "!!document.querySelector('.student-table')")
  await go(`${BASE}/students?tab=closed`)
  await audit("학생 목록 '종결' 탭", "document.querySelector('.students-tabs .chip[aria-pressed=true]')?.textContent.startsWith('종결') && !document.querySelector('.students').textContent.includes('불러오는 중')")
  await go(`${BASE}/students/new`)
  await audit("학생 등록", "!!document.querySelector('form.register-one')")
  // 전교생 명단(CSV)은 제목 줄의 버튼으로 여는 창 안에 있다 (F22-e)
  await audit("학생 등록 '명단 업로드' 창", "!!document.querySelector('.modal input[name=file]')", await clickText(".page-head button", "명단 업로드 (CSV)"))

  // 케이스(2-1-07): 학생 정보 · 상담일지 추가 · 종결 · 일지 수정(결정 69: 창으로) · 삭제한 일지 — 하나씩 열며
  const rows = (await api("GET", "/api/students")).body
  const haru = rows.find((row) => row.display_code === "2-1-07")
  await go(`${BASE}/cases/${haru.latest_case.id}`); await waitFor("!!document.querySelector('.case-head')")
  await record("counselor-back", [".case > .link-button"])
  await audit("케이스", "!!document.querySelector('.case-next')")
  await layout("케이스")
  await shot(`tiers-${LABEL}-case`)
  await audit("케이스 '학생 정보' 칸", "!!document.querySelector('.student-info')", await click(".student-info-button"))
  await layout("케이스 '학생 정보' 칸")
  await click(".student-info-button"); await waitFor("!document.querySelector('.student-info')")
  await audit("케이스 '상담일지 추가' 창", "!!document.querySelector('.case .schedule-form')", await clickText(".notes-head button", "상담일지 추가"))  // 결정 69: 창으로 연다
  await layout("케이스 '상담일지 추가' 창")
  await clickText(".modal .note-form-buttons button", "취소"); await waitFor("!document.querySelector('.modal')", 3000)
  await audit("케이스 '종결' 칸", "!!document.querySelector('.case-close')", await clickText(".case-meta button", "종결"))
  await layout("케이스 '종결' 칸")
  await go(`${BASE}/cases/${haru.latest_case.id}`); await waitFor("!!document.querySelector('.note-actions')")
  await audit("케이스 일지 '수정'", "!!document.querySelector('li.note .note-form')", await clickText(".note-actions button", "수정"))
  await layout("케이스 일지 '수정'")
  await audit("케이스 삭제한 일지 펼침", "!!document.getElementById('discarded-notes')", await click(".discarded-notes > button"))
  await layout("케이스 삭제한 일지 펼침")

  // 케이스 없는 학생 · 검사 시작 · 월간 일정 — 날짜 창은 시드 일정이 있는 오늘 칸을 열어 일정 줄의 단추와 '시각 변경' 칸까지 본다
  const noCase = rows.find((row) => row.latest_case === null)
  if (!noCase) {
    check("학생 화면 '학생 정보' 칸: 케이스 없는 담당 학생이 없음(시드)", false)
  } else {
    await go(`${BASE}/students/${noCase.id}`); await waitFor("!!document.querySelector('.student-info-button')")
    await audit("학생 화면 '학생 정보' 칸", "!!document.querySelector('.student-info')", await click(".student-info-button"))
    await layout("학생 화면", { columns: false })
  }
  await go(`${BASE}/assess`)
  await audit("검사 시작", "!!document.querySelector('.assess-start')")
  await go(`${BASE}/schedule`)
  await audit("월간 일정", "!!document.querySelector('.calendar-cell')")
  await audit("월간 날짜 창(오늘)", "!!document.querySelector('.modal .schedule-list')", await click(".calendar-cell[aria-current=date]"))
  await audit("월간 날짜 창 '시각 변경'", "!!document.querySelector('.modal .schedule-move')", await clickText(".modal .schedule-actions button", "시각 변경"))
  await clickText(".modal .schedule-move button", "취소"); await waitFor("!document.querySelector('.modal .schedule-move')")
  await audit("월간 날짜 창 '상담일지 추가'", "!!document.querySelector('.modal .schedule-form')", await clickText(".modal-head button", "상담일지 추가"))

  // 결과(마친 실시) · 종이 입력(실시 중) — 종이 실시는 API로 만들고 끝나면 지운다
  const run = (await api("GET", `/api/students/${haru.id}/runs`)).body?.runs?.find((one) => one.finished_at !== null) ?? null
  if (!run) {
    check("검사 결과: 2-1-07의 마친 실시가 없음(시드)", false)
  } else {
    await go(`${BASE}/runs/${run.id}`)
    await audit("검사 결과", "!!document.querySelector('.result-summary')")
  }
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10)
  const paper = await api("POST", "/api/runs", { student_id: haru.id, assessment_id: "phq_a", mode: "paper", administered_on: today })
  if (paper.status !== 201) {
    check(`종이 입력: 종이 실시를 만들지 못함(${paper.status})`, false)
  } else {
    await go(`${BASE}/runs/${paper.body.id}/paper`)
    await audit("종이 입력", "!!document.querySelector('.paper')")
    await go(`${BASE}/runs/${paper.body.id}`)
    await audit("실시 중 결과", "!!document.querySelector('.result-open')")
    await api("DELETE", `/api/runs/${paper.body.id}`)
  }

  // 잠금 창 — 머리말 '잠금'
  await go(`${BASE}/`); await waitFor("!!document.querySelector('.dash-main')")
  await clickText(".app-header button", "잠금")
  check("머리말 '잠금' → 잠금 창", await waitFor("!!document.querySelector('.relogin')", 5000))
  await record("relogin", [".relogin", ".relogin h2", ".relogin p", ".relogin input", ".relogin form button", ".relogin .link-button"])
  await shot(`tiers-${LABEL}-relogin`)
  await fill(".relogin input[type=password]", PASSWORD)
  await evaluate("document.querySelector('.relogin form button').click()")
  await waitFor("!document.querySelector('.relogin')", 8000)

  // 학생 검사 화면 — 검사 모드(화면 실시)로 시작해 안내 · 문항 · 선생님 확인 창의 모양을 적는다(실시는 끝나면 지운다)
  const take = await api("POST", "/api/runs", { student_id: haru.id, assessment_id: "phq_a", mode: "onscreen" })
  if (take.status !== 201) {
    check(`학생 검사 화면: 검사 모드 실시를 만들지 못함(${take.status})`, false)
  } else {
    await evaluate(`sessionStorage.setItem('ieumnote.testRun', '${take.body.id}')`)
    await go(`${BASE}/runs/${take.body.id}/take`); await waitFor("!!document.querySelector('.take-card')", 8000)
    await record("take-intro", [".take-page", ".take-bar", ".take-exit", ".take-card", ".take-title", ".take-question", ".take-text", ".take-primary", ".take-help", ".take-phone"])
    await shot(`tiers-${LABEL}-take-intro`)
    await evaluate("document.querySelector('.take-primary').click()"); await waitFor("!!document.querySelector('.take-option')", 5000)
    await record("take-item", [".take-instruction", "legend.take-question", ".take-option", ".take-skip", ".take-note", ".take-nav .take-primary", ".take-count", ".take-hint", ".take-progress"])
    await shot(`tiers-${LABEL}-take-item`)
    await evaluate("document.querySelector('.take-exit').click()"); await waitFor("!!document.querySelector('.take-password')", 5000)
    await record("take-exit", [".take-body h2.take-question", ".take-field", ".take-password", ".take-nav .link-button"])
    await shot(`tiers-${LABEL}-take-exit`)
    await evaluate("sessionStorage.removeItem('ieumnote.testRun')")
    await api("DELETE", `/api/runs/${take.body.id}`)
  }

  writeFileSync(`${OUT}/tiers-${LABEL}.json`, JSON.stringify(styles, null, 1))
  console.log(`  학생 화면 스타일 → ${OUT}/tiers-${LABEL}.json`)
  if (COMPARE) {
    const before = JSON.parse(readFileSync(COMPARE, "utf8"))
    const diffs = []
    for (const [group, sels] of Object.entries(before)) {
      for (const [sel, props] of Object.entries(sels ?? {})) {
        for (const [prop, value] of Object.entries(props ?? {})) {
          const now = styles[group]?.[sel]?.[prop]
          if (now !== value) diffs.push(`${group} ${sel} ${prop}: ${value} → ${now}`)
        }
      }
    }
    check("학생 검사 화면 · 로그인 · 잠금 창 · '← 돌아가기' 모양 그대로", diffs.length === 0, diffs.slice(0, 12).join(" | "))
  }
  console.log(`\n${passed}/${total} checks passed`)
} catch (err) {
  console.error("ERROR", err)
  process.exitCode = 1
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? (passed === total ? 0 : 1)) }
