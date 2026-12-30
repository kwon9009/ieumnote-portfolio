// 모든 화면을 차례로 열어 가로 넘침, 글자 대비, 어색하게 꺾인 글, 누르는 영역의 크기를 잰다
import { readFileSync, writeFileSync } from "node:fs"
import { resolve } from "node:path"
import { OUT, PASSWORD, check, fail, finish, isLocal, launch, sleep } from "./browser.mjs"

const WIDTH = Number(process.env.WIDTH || 1440)
const HEIGHT = Number(process.env.HEIGHT || 900)
const TOUCH = process.env.TOUCH === "1"
const MIN = Number(process.env.MIN || 40) // 누르는 영역의 최소 높이(px). 터치 환경에서만 본다
const AXE = process.env.AXE ? readFileSync(resolve(process.env.AXE), "utf8") : null
const TAG = `audit-${WIDTH}${TOUCH ? "t" : ""}`

const browser = await launch()
const page = await browser.firstPage()
const { send, evaluate, waitFor, go, fill, choose, api, resize, shot, errors } = page

const clickText = (scope, text) =>
  evaluate(
    `(() => { const el = [...document.querySelectorAll(${JSON.stringify(scope)})].find((b) => b.innerText.trim() === ${JSON.stringify(text)}); if (el) el.click(); return !!el })()`,
  )

// 페이지 안에서 실행한다. 대비의 기준은 보통 글자 4.5:1, 큰 글자 3:1이고 일부러 흐리게 둔 곳(QUIET)은 뺀다
const MEASURE = `(() => {
  const QUIET = '[disabled], [aria-disabled="true"], .memo[data-done="true"], .schedule-item[data-status="done"], .calendar-cell[data-other="true"] .calendar-date, .calendar-cell[data-weekend="true"] .calendar-date'
  const seen = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0 }
  const short = (text) => text.trim().split(String.fromCharCode(10)).join(' ').slice(0, 18)
  const doc = document.documentElement, root = document.querySelector('.app-main > :not(.app-notices)')
  const out = { x: root ? Math.round(root.getBoundingClientRect().left) : null, overflowX: doc.scrollWidth - doc.clientWidth, contrast: [], small: [], broken: [], outside: [], glued: [] }
  const parse = (c) => { const m = c.match(/rgba?[(]([^)]+)[)]/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 } }
  const mix = (top, base) => ({ r: top.r * top.a + base.r * (1 - top.a), g: top.g * top.a + base.g * (1 - top.a), b: top.b * top.a + base.b * (1 - top.a), a: 1 })
  const bgOf = (el) => { const layers = []; for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break } } let base = { r: 255, g: 255, b: 255, a: 1 }; for (const c of layers.reverse()) base = mix(c, base); return base }
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b) }
  const hex = (c) => '#' + [c.r, c.g, c.b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')
  const fails = {}
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const text = n.nodeValue.trim(), el = n.parentElement
    if (!text || !el || !seen(el) || el.closest('svg') || el.closest(QUIET)) continue
    const s = getComputedStyle(el), fg0 = parse(s.color); if (!fg0) continue
    const size = parseFloat(s.fontSize), weight = Number(s.fontWeight) || 400
    const bg = bgOf(el), fg = mix(fg0, bg), a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
    if (ratio < (size >= 24 || (size >= 18.66 && weight >= 700) ? 3 : 4.5)) { const key = hex(fg) + ' on ' + hex(bg); fails[key] ||= { ratio: Math.round(ratio * 100) / 100, n: 0, eg: short(text) }; fails[key].n++ }
  }
  out.contrast = Object.entries(fails).map(([k, v]) => k + ' ' + v.ratio + ':1, ' + v.n + '곳, 예: ' + v.eg)
  // 글자가 어색하게 꺾인 곳: 버튼과 짧은 링크(14자까지)가 두 줄이 된 것, 붙임표가 든 이름(GAD-7, 2-1-07)이 붙임표에서 줄이 갈린 것
  const lineCount = (range) => { const rects = [...range.getClientRects()].filter((c) => c.width > 0 && c.height > 0).sort((a, b) => a.top - b.top); let lines = 0, top = -1e9; for (const c of rects) { if (c.top - top > c.height * 0.6) { lines++; top = c.top } } return lines }
  for (const el of document.querySelectorAll('.fill-button, .line-button, .link-button, .chip, a[href]')) {
    const text = (el.innerText || '').trim()
    if (!seen(el) || el.closest('svg') || !text || text.length > 14 || text.includes(String.fromCharCode(10))) continue
    const range = document.createRange(); range.selectNodeContents(el)
    if (lineCount(range) > 1) out.broken.push('두 줄: ' + short(text))
  }
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let n = texts.nextNode(); n; n = texts.nextNode()) {
    const el = n.parentElement
    if (!el || !seen(el) || el.closest('svg') || n.nodeValue.trim().length > 24) continue  // 이름표처럼 짧은 글만 본다. 긴 문장(상담사가 적은 글)의 줄바꿈은 따지지 않는다
    for (const m of n.nodeValue.matchAll(/[A-Za-z0-9]-[A-Za-z0-9]/g)) {
      const before = document.createRange(), after = document.createRange()
      before.setStart(n, m.index); before.setEnd(n, m.index + 2); after.setStart(n, m.index + 2); after.setEnd(n, m.index + 3)
      const a = before.getClientRects()[0], b = after.getClientRects()[0]
      if (a && b && b.top - a.top > a.height * 0.6) { out.broken.push('붙임표에서 갈림: ' + short(n.nodeValue)); break }
    }
  }
  // 제 상자 밖으로 나간 곳 (2026-12-30): 테두리가 있는 가장 가까운 상자(패널, 양식의 구역, 창)의 오른쪽 끝을 넘은 입력창, 버튼, 링크, 표. 화면이 넘치지 않아도 상자 밖으로 나갈 수 있다.
  // 옆으로 밀어 보는 상자(overflow-x) 안의 것은 뺀다. 창과 사이드바 창은 옆으로 밀리면 안 되므로 따로 본다
  for (const el of document.querySelectorAll('.app-main :is(input:not([type=hidden]), select, textarea, button, a[href], table)')) {
    if (!seen(el) || el.closest('svg')) continue
    for (let box = el.parentElement; box && box !== document.body; box = box.parentElement) {
      const s = getComputedStyle(box)
      if (s.overflowX !== 'visible') break
      if (parseFloat(s.borderLeftWidth) > 0 && parseFloat(s.borderRightWidth) > 0) {
        const over = Math.round(el.getBoundingClientRect().right - box.getBoundingClientRect().right)
        if (over > 0) out.outside.push(over + 'px ' + (String(el.className).split(' ')[0] || el.tagName.toLowerCase()) + ' ' + short(el.innerText || el.name || el.getAttribute('aria-label') || ''))
        break
      }
    }
  }
  for (const box of document.querySelectorAll('.modal, .header-panel')) {
    if (seen(box) && box.scrollWidth > box.clientWidth) out.outside.push('창이 옆으로 ' + (box.scrollWidth - box.clientWidth) + 'px 밀림 ' + short(box.innerText))
  }
  // 맞닿은 상자 (2026-12-30): 모서리가 둥근 상자(패널, 카드)가 틈 없이 이웃하거나 창의 가장자리에 붙은 곳. 두 단이 위아래로 쌓이는 폭에서 생기기 쉽다.
  // 고르는 줄(label)은 일부러 이어 붙인 목록이라 뺀다. 내용 위에 뜨는 창(position: fixed)은 창끼리만 견준다
  const layerOf = (el) => { for (let e = el; e; e = e.parentElement) { if (getComputedStyle(e).position === 'fixed') return e } return null }
  const boxes = [...document.querySelectorAll('main, section, fieldset, form, div')].filter((el) => {
    const s = getComputedStyle(el), r = el.getBoundingClientRect()
    return seen(el) && r.width >= 150 && r.height >= 30 && parseFloat(s.borderTopLeftRadius) >= 8 && parseFloat(s.borderBottomRightRadius) >= 8 && (parseFloat(s.borderTopWidth) > 0 || (parse(s.backgroundColor)?.a ?? 0) > 0)
  }).map((el) => ({ el, r: el.getBoundingClientRect(), layer: layerOf(el), name: String(el.className).split(' ')[0] + ' ' + short(el.querySelector('h1, h2, h3, legend')?.innerText || el.innerText || '') }))
  for (const a of boxes) {
    if ((a.r.left < 1 || a.r.right > doc.clientWidth - 1) && !boxes.some((b) => b !== a && b.el.contains(a.el))) out.glued.push('창 가장자리에 붙음: ' + a.name)
    for (const b of boxes) {
      if (a === b || a.layer !== b.layer || a.el.contains(b.el) || b.el.contains(a.el)) continue
      const down = b.r.top - a.r.bottom, side = b.r.left - a.r.right
      const across = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), along = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top)
      if ((Math.abs(down) < 4 && across > 40) || (Math.abs(side) < 4 && along > 20)) out.glued.push('틈 없음: ' + a.name + ' / ' + b.name)
    }
  }
  if (${TOUCH}) {
    for (const el of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, summary')) {
      if (!seen(el) || el.closest('svg')) continue
      const hit = (el.type === 'checkbox' || el.type === 'radio') && el.closest('label') ? el.closest('label') : el, r = hit.getBoundingClientRect()
      if (r.height < ${MIN} - 0.5 || r.width < 23.5) out.small.push(Math.round(r.width) + 'x' + Math.round(r.height) + ' ' + (String(el.className).split(' ')[0] || el.tagName.toLowerCase()) + ' ' + short(hit.innerText || el.value || el.getAttribute('aria-label') || ''))
    }
  }
  return out
})()`

const rows = []
// 지금 화면을 재고 전체 높이로 스크린샷을 남긴다
async function record(name) {
  await sleep(250)
  const m = await evaluate(MEASURE)
  if (!m) throw new Error(`${name}: 화면을 재지 못했습니다`)
  if (AXE) {
    if (!(await evaluate("typeof window.axe === 'object'")))
      await send("Runtime.evaluate", { expression: AXE })
    m.axe = await evaluate(
      "axe.run(document, { resultTypes: ['violations'] }).then((r) => r.violations.map((v) => v.impact + ' ' + v.id + ' ' + v.nodes.length + '곳'))",
    )
  }
  const height = Math.min(
    Math.max(await evaluate("document.documentElement.scrollHeight"), HEIGHT),
    3000,
  )
  await resize(WIDTH, height, { touch: TOUCH })
  await shot(`${TAG}-${name}.png`)
  await resize(WIDTH, HEIGHT, { touch: TOUCH })
  rows.push({
    name,
    ...m,
    title: await evaluate("document.title"),
    tab: await evaluate(
      "document.querySelector('.export-tabs [aria-pressed=true]')?.innerText.trim() ?? null",
    ),
    heading: await evaluate("document.querySelector('.exports-head h2')?.innerText.trim() ?? null"),
    trouble: await evaluate(
      "!!document.querySelector('.trouble, .take-body[role=alert], .login-page[role=alert]')",
    ),
  })
  console.log(
    `${name.padEnd(16)} 시작 ${String(m.x ?? "-").padStart(4)}px  넘침 ${m.overflowX}  상자 밖 ${m.outside.length}  붙은 상자 ${m.glued.length}  대비 미달 ${m.contrast.length}  꺾인 글자 ${m.broken.length}${TOUCH ? `  작은 곳 ${m.small.length}` : ""}`,
  )
}

try {
  await resize(WIDTH, HEIGHT, { touch: TOUCH })
  await go("/login")
  await waitFor("!!document.querySelector('input[type=email]')")
  await record("login")
  await page.login()
  await waitFor("!!document.querySelector('.dash-columns')")
  await record("home")
  await evaluate("document.querySelector('.alerts-button')?.click()")
  await sleep(500)
  await record("home-alerts")
  await evaluate("document.querySelector('.manage-button')?.click()")
  await sleep(600)
  await record("home-manage")
  if (WIDTH <= 600) {
    // 휴대폰에서는 메뉴가 접힌 채 시작하고, 펼치면 내용 위에 뜬다
    const nav = "document.querySelector('.app-shell')?.dataset.nav"
    await go("/")
    await waitFor("!!document.querySelector('.dash-columns')")
    if ((await evaluate(nav)) !== "closed")
      throw new Error("휴대폰 폭인데 메뉴가 펼쳐진 채 시작합니다")
    await evaluate("document.querySelector('.nav-toggle').click()")
    await waitFor(`${nav} === 'open'`)
    await record("home-menu")
    await evaluate("document.querySelector('.app-nav a[href=\"/schedule\"]')?.click()")
    if (!(await waitFor(`location.pathname === '/schedule' && ${nav} === 'closed'`, 3000)))
      throw new Error(
        "휴대폰 폭에서 메뉴의 '일정'을 눌러도 일정 화면으로 가면서 메뉴가 접히지 않습니다",
      )
    await go("/")
    await waitFor("!!document.querySelector('.dash-columns')")
    if ((await evaluate(nav)) !== "closed")
      throw new Error("휴대폰 폭에서 전에 펼친 메뉴가 새로 연 화면을 덮습니다")
  }
  await go("/schedule")
  await waitFor("!!document.querySelector('.calendar-grid')")
  await record("schedule")
  await evaluate("document.querySelector('.calendar-cell[aria-current]')?.click()")
  await sleep(600)
  await record("schedule-day")
  await go("/students")
  await waitFor("!!document.querySelector('.student-table')")
  await record("students")
  await go("/students/new")
  await waitFor("!!document.querySelector('form.register-one')")
  await record("register")
  await clickText(".page-head button", "명단 업로드 (CSV)")
  await waitFor("!!document.querySelector('.modal input[name=file]')", 4000)
  await record("register-csv")
  const students = (await api("GET", "/api/students")).body
  const haru = students.find((r) => r.display_code === "2-1-07")
  const noCase = students.find((r) => r.latest_case === null)
  if (!haru?.latest_case)
    throw new Error("2-1-07 학생의 케이스가 없습니다. seed 직후의 DB에서 돌려 주세요")
  await go(`/cases/${haru.latest_case.id}`)
  await waitFor("!!document.querySelector('.note-list, .note-form')")
  await waitFor("!!document.querySelector('.history')")
  await record("case")
  await clickText(".notes-head button", "상담일지 추가")
  await waitFor("!!document.querySelector('.modal form')", 4000)
  await record("case-log")
  // 축어록
  const caseNotes = (await api("GET", `/api/cases/${haru.latest_case.id}`)).body?.notes ?? []
  const talk = caseNotes.find((note) => !note.pre_intake)
  if (talk) {
    await go(`/notes/${talk.id}/transcript`)
    await waitFor("!!document.querySelector('.transcript-page h2')")
    await record("transcript")
  }
  // 축어록이 있는 회기
  const kept = caseNotes.find(
    (note) => !note.pre_intake && note.transcript_status && note.id !== talk?.id,
  )
  if (kept) {
    await go(`/notes/${kept.id}/transcript`)
    await waitFor("!!document.querySelector('.transcript-page h2')")
    await record("transcript-kept")
  }
  if (noCase) {
    await go(`/students/${noCase.id}`)
    await waitFor("!!document.querySelector('.history')")
    await record("student")
  }
  await clickText("button, a", "학생 정보")
  await sleep(600)
  await record("student-info")
  await go(`/assess?student=${haru.id}`)
  await waitFor("!!document.querySelector('.picked-student')")
  await record("assess-start")
  await go("/assess")
  await waitFor("!!document.querySelector('.assess-start .student-search')")
  await fill(".assess-start .student-search", "강")
  await sleep(400)
  await record("assess-search")
  await go("/assess/class")
  await sleep(700)
  await record("class-start")
  // 학급 검사에서 반을 고른 화면
  await choose(".class-pick label:nth-child(1) select", 2)
  await sleep(250)
  await choose(".class-pick label:nth-child(2) select", 1)
  if (!(await waitFor("!!document.querySelector('.class-members')", 4000)))
    throw new Error("학급 검사 화면에서 2학년 1반을 골라도 학생 체크 목록이 나오지 않습니다")
  await record("class-members")
  // 외부 검사 결과
  await go("/external")
  await waitFor("!!document.querySelector('.external-page .pick-search')")
  await record("external")
  await fill(".external-page .pick-search", "강하")
  await sleep(400)
  await clickText(".external-page .pick-list button", "강하루 2-1-07")
  await waitFor("!!document.querySelector('.external-entry form')", 4000)
  await record("external-form")
  const history = (await api("GET", `/api/students/${haru.id}/runs`)).body
  const run = (history.runs ?? []).find((r) => r.finished_at)
  if (run) {
    await go(`/runs/${run.id}`)
    await sleep(900)
    await record("result")
  }
  // 서류
  await go("/exports")
  await waitFor("!!document.querySelector('.exports-head h2')")
  await record("exports")
  for (const [i, tab] of ["ledger", "record", "certificate", "results", "summary"].entries()) {
    if (tab === "certificate") {
      await evaluate("document.querySelectorAll('.export-tabs button')[1]?.click()")
      if (
        !(await waitFor("new URLSearchParams(location.search).get('tab') === 'certificate'", 4000))
      )
        throw new Error(
          "'상담기록과 확인서' 화면에서 둘째 버튼(상담 사실 확인서)을 눌러도 확인서가 열리지 않습니다",
        )
    } else {
      await go(`/exports?tab=${tab}`)
      await waitFor("!!document.querySelector('.exports-head h2')")
    }
    await sleep(700)
    await record(`exports-${i + 2}`)
  }
  // 학생을 고른 서류와 그림검사 기록지
  for (const tab of ["record", "certificate"]) {
    await go(`/exports?tab=${tab}&student=${haru.id}`)
    await waitFor("!!document.querySelector('.doc-sheet')")
    await sleep(400)
    await record(`doc-${tab}`)
  }
  await go("/forms/drawing/htp")
  await waitFor("!!document.querySelector('.drawing-form')")
  await record("doc-drawing")
  await go("/settings")
  await sleep(1200)
  await record("settings")
  // 설정과 내 정보
  for (const key of ["seal", "accounts", "ai"]) {
    await go(`/settings?s=${key}`)
    await sleep(900)
    await record(`settings-${key}`)
  }
  await go("/me")
  await sleep(900)
  await record("me")
  await go("/assessments")
  await sleep(900)
  await record("assessments")
  await go("/assessments/new")
  await sleep(900)
  await record("assessment-new")
  await go("/planned")
  await sleep(500)
  await record("planned")
  // 학생 화면. 검사 화면을 열면 탭이 검사 모드가 되므로 비밀번호를 넣어 끝낸다
  await go("/go")
  await waitFor("!!document.querySelector('.go-code')")
  await record("go")
  if (isLocal) {
    const post = async (path, body = {}) => (await api("POST", path, body)).body
    // 상담사가 보는 실시 화면
    const paper = await post("/api/runs", {
      student_id: haru.id,
      assessment_id: "gad_7",
      mode: "paper",
    })
    if (!paper?.id) throw new Error("종이 응답 입력 화면을 잴 실시를 만들지 못했습니다")
    await go(`/runs/${paper.id}/paper`)
    await waitFor("!!document.querySelector('.paper-row[role=radiogroup]')")
    await record("paper")
    await api("DELETE", `/api/runs/${paper.id}`)
    const klass = await post("/api/class-sessions", {
      assessment_id: "gad_7",
      grade: 2,
      class_no: 1,
    })
    if (!klass?.id) throw new Error("학급 실시 화면을 잴 학급 실시를 열지 못했습니다")
    await go(`/class/${klass.id}`)
    await waitFor("!!document.querySelector('.class-row:not(.class-row-head)')")
    await record("class")
    await post(`/api/class-sessions/${klass.id}/close`)
    const made = await post("/api/runs", {
      student_id: haru.id,
      assessment_id: "gad_7",
      mode: "onscreen",
    })
    if (!made?.id) throw new Error("학생 검사 화면을 잴 실시를 만들지 못했습니다")
    await post(`/api/runs/${made.id}/code`)
    await go(`/runs/${made.id}/code`)
    await waitFor("!!document.querySelector('.code-big')")
    await record("code")
    await go(`/runs/${made.id}/take`)
    await waitFor("!!document.querySelector('.take-nav .take-primary')")
    await sleep(500)
    await record("take-intro")
    await evaluate("document.querySelector('.take-nav .take-primary').click()")
    await waitFor("!!document.querySelector('.take-option')")
    await record("take-item")
    await evaluate("document.querySelector('.take-exit').click()")
    await waitFor("!!document.querySelector('.take-password')")
    await record("take-exit")
    await fill(".take-password", PASSWORD)
    await evaluate("document.querySelector('.take-nav .take-primary').click()")
    await waitFor("!!document.querySelector('.take-ended')")
    await record("take-ended")
    await api("DELETE", `/api/runs/${made.id}`)
  } else
    console.log(
      "종이 응답 입력, 코드, 학급 실시, 학생 검사 화면은 건너뜁니다. 실시를 만들었다가 지워야 해서 이 PC의 개발 서버에서만 잽니다",
    )

  // 판정
  const inside = rows.filter((r) => r.x !== null)
  check(
    "본문이 시작하는 자리가 모든 상담사 화면에서 같다",
    new Set(inside.map((r) => r.x)).size === 1,
    inside.map((r) => `${r.name} ${r.x}px`),
  )
  check(
    "가로 넘침 없음",
    rows.every((r) => r.overflowX === 0),
    rows.filter((r) => r.overflowX !== 0).map((r) => `${r.name} ${r.overflowX}px`),
  )
  check(
    "입력창, 버튼, 링크, 표가 제 상자 밖으로 나가지 않는다",
    rows.every((r) => r.outside.length === 0),
    rows.flatMap((r) => r.outside.map((o) => `${r.name}: ${o}`)),
  )
  check(
    "상자끼리 맞닿거나 창의 가장자리에 붙지 않는다",
    rows.every((r) => r.glued.length === 0),
    rows.flatMap((r) => r.glued.map((g) => `${r.name}: ${g}`)),
  )
  check(
    "글자 대비 4.5:1 이상(일부러 흐리게 둔 곳은 빼고)",
    rows.every((r) => r.contrast.length === 0),
    rows.flatMap((r) => r.contrast.map((c) => `${r.name}: ${c}`)),
  )
  check(
    "글자가 어색하게 꺾이지 않는다(버튼과 짧은 링크는 한 줄, 붙임표가 든 이름은 붙임표에서 갈리지 않음)",
    rows.every((r) => r.broken.length === 0),
    rows.flatMap((r) => r.broken.map((b) => `${r.name}: ${b}`)),
  )
  if (TOUCH)
    check(
      `누르는 곳의 높이 ${MIN}px 이상, 폭 24px 이상`,
      rows.every((r) => r.small.length === 0),
      rows.flatMap((r) => r.small.map((s) => `${r.name}: ${s}`)),
    )
  // 오류 안내가 뜬 화면은 재지 못한 것이므로 실패로 본다
  check(
    "화면을 그리지 못했다는 안내가 뜬 화면이 없다",
    rows.every((r) => !r.trouble),
    rows.filter((r) => r.trouble).map((r) => r.name),
  )
  // 탭 제목은 화면 이름이 먼저 온다(WCAG 2.4.2). 학생 이름은 넣지 않는다
  const TITLE = {
    login: "로그인",
    home: "홈",
    schedule: "일정",
    students: "학생 목록",
    register: "학생 등록",
    case: "상담 및 검사 기록",
    student: "상담 및 검사 기록",
    "assess-start": "개인 검사",
    "class-start": "학급 검사",
    external: "외부 검사 결과",
    "external-form": "외부 검사 결과",
    result: "검사 결과",
    exports: "나이스 업로드",
    settings: "설정",
    me: "내 정보",
    assessments: "검사 관리",
    "assessment-new": "검사 등록",
    planned: "준비 중인 기능",
    "doc-record": "학생별 상담기록",
    "doc-certificate": "상담 사실 확인서",
    "doc-drawing": "그림검사 기록지",
    paper: "응답 입력",
    class: "학급 실시",
    code: "다른 기기에서 실시",
    go: "마음 체크인",
    "take-intro": "마음 체크인",
    "take-item": "마음 체크인",
    "take-exit": "마음 체크인",
    "take-ended": "마음 체크인",
  }
  const people = students.flatMap((one) => [one.name, one.display_code])
  const wrongTitle = (r) =>
    !r.title.endsWith(" - 이음노트") ||
    (TITLE[r.name] !== undefined && r.title !== `${TITLE[r.name]} - 이음노트`) ||
    people.some((word) => r.title.includes(word)) ||
    (r.name.startsWith("exports-") && r.title !== `${r.tab ?? r.heading} - 이음노트`)
  check(
    "탭의 제목이 화면마다 그 화면의 이름이고(서류 화면은 고른 서류의 이름) 학생의 이름과 코드가 없다",
    !rows.some(wrongTitle),
    rows.filter(wrongTitle).map((r) => `${r.name}: ${r.title}`),
  )
  if (AXE) {
    const found = new Map()
    for (const r of rows)
      for (const v of r.axe || []) {
        const key = v.split(" ").slice(0, 2).join(" ")
        found.set(key, (found.get(key) || 0) + 1)
      }
    console.log(
      `axe-core 규칙(참고, 판정에는 넣지 않는다): ${found.size === 0 ? "걸린 것 없음" : `${found.size}가지`}`,
    )
    for (const [key, n] of found) console.log(`     ${key}: 화면 ${n}개`)
  }
  if (errors.length > 0) {
    console.log("화면 오류:")
    for (const e of [...new Set(errors)].slice(0, 5)) console.log("     " + e)
  }
  writeFileSync(`${OUT}/${TAG}.json`, JSON.stringify(rows, null, 1))
  console.log(
    `화면 ${rows.length}개, 폭 ${WIDTH}px${TOUCH ? ", 터치 환경" : ""}. 그림과 ${TAG}.json은 ${OUT}`,
  )
} catch (err) {
  fail(err)
} finally {
  await finish(browser)
}
