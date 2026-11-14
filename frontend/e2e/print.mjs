// F4-4-b: 인쇄 자동 검사. 인쇄 규칙이 index.css 끝의 @media print 한 곳에만 있는지(visibility 없음, 그 밖의 @media는 모두 screen),
// 인쇄 모드(CDP Emulation.setEmulatedMedia: 종이에 찍지 않고 인쇄용 CSS만 켠다)로 케이스와 학생 화면은 화면 대신 인쇄용 서류로(상담일지와 검사 이력 전부),
// 결과 화면도 화면 대신 인쇄용 서류로(문항 전부), 홈, 학생 목록, 월간 일정은 빈 종이로,
// 잠금 중엔 잠금 창만 나오는지 본다. seed 바로 뒤의 서버에서 돌린다(확인 안 한 위기 응답 알림이 있어야 한다). 기록은 고치지 않는다(접속기록에 로그인과 잠금 줄만 남는다).
// 환경변수: BASE, EDGE, PROFILE, DEMO_PASSWORD (scenario.mjs와 같음)
import { spawn } from "node:child_process"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9366, BASE = process.env.BASE || "http://localhost:5173", PROFILE = resolve(process.env.PROFILE || "e2e/profiles/print") // 절대 경로로 — 상대 경로를 주면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!"
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

let passed = 0, total = 0
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail !== "" ? `  — ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`) }

// ── 코드 검사 (주석을 뺀 index.css): @media print는 하나 · 파일 맨 끝 · 안에 visibility와 .badge-soon('무응답 보정'도 이 배지라 남긴다)이 없고, 그 밖의 @media는 모두 screen(화면 전용 배치)
const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, " ")
const medias = [...css.matchAll(/@media([^{]*)\{/g)].map((m) => ({ query: m[1].trim(), at: m.index }))
const prints = medias.filter((m) => /\bprint\b/.test(m.query))
function blockAt(start) { // start의 '{'부터 짝이 맞는 '}'까지
  let depth = 0
  for (let i = css.indexOf("{", start); i < css.length; i++) {
    if (css[i] === "{") depth++
    else if (css[i] === "}" && --depth === 0) return css.slice(start, i + 1)
  }
  return css.slice(start)
}
const printBlock = prints.length === 1 ? blockAt(prints[0].at) : ""
check("index.css: @media print는 하나 · 파일 맨 끝 · 안에 visibility · .badge-soon 없음", prints.length === 1 && css.trimEnd().endsWith(printBlock) && !/visibility|badge-soon/.test(printBlock), prints.map((m) => m.query))
const others = medias.filter((m) => !/\bprint\b/.test(m.query))
check(`index.css: 그 밖의 @media ${others.length}개는 모두 screen(화면 전용 배치 — 인쇄엔 닿지 않는다)`, others.length > 0 && others.every((m) => /^screen\b/.test(m.query)), others.map((m) => m.query))

// ── 브라우저: 1280 × 900(케이스가 2단인 폭)에서 화면을 띄운 뒤 인쇄 모드만 켜고 끈다
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((resolve) => { const n = ++id; pending.set(n, resolve); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 100) { if (await evaluate(expr)) return true; await sleep(100) } return false }
async function go(url) { await send("Page.navigate", { url }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(400) }
const fill = (selector, value) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
const api = (method, path) => evaluate(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }).then(async (r) => ({ status: r.status, body: r.status === 204 ? null : await r.json() }))`)
const printing = async (on) => { await send("Emulation.setEmulatedMedia", { media: on ? "print" : "" }); await sleep(200) }

// 보이는가 = 상자 크기가 0이 아니다(display:none이면 0). SHOWN(선택자) → 보이는 요소들
const SHOWN = `((sel) => [...document.querySelectorAll(sel)].filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 }))`
const count = (selectors) => evaluate(`Object.fromEntries(${JSON.stringify(selectors)}.map((sel) => [sel, ${SHOWN}(sel).length]))`)
// 인쇄에 남으면 안 되는 것: 버튼과 링크 버튼(버튼 종류 클래스), 입력 양식, 입력창, 페이지 번호, 선택 버튼, 준비 중, 지운 일지, 헤더(시연 표시만 남는다)
const CONTROLS = `[...${SHOWN}('.app-main :is(button, .fill-button, .line-button, .link-button, form, input, textarea, .pager, .chip, .soon-item, .discarded-notes, li.note-discarded)'),
  ...${SHOWN}('.app-header > :not(.server-status[data-status=demo])')].map((el) => el.tagName.toLowerCase() + '.' + String(el.className).split(' ')[0] + ' ' + el.textContent.trim().slice(0, 12))`

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다 — EDGE(${EDGE}) · PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Runtime.exceptionThrown") console.log("  [page exception]", JSON.stringify(m.params.exceptionDetails).slice(0, 300))
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
  await go(`${BASE}/login`); await waitFor("!!document.querySelector('input[type=email]')")
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await evaluate("document.querySelector('button[type=submit]').click()")
  check("로그인 → 홈", await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns .memo-form')", 15000))  // 홈엔 표가 없다(결정 60). 메모 양식이 뜨면 다 그려진 것이다('내일 N건' 줄은 F22-e에서 뺐다)

  const students = (await api("GET", "/api/students")).body
  const haru = students.find((row) => row.display_code === "2-1-07")
  const caseUrl = `${BASE}/cases/${haru.latest_case.id}`
  const caseReady = "!!document.querySelector('.case-side .history-title') && !!document.querySelector('.trend-chart') && !!document.querySelector('.note-list')"

  // 케이스 ①: 화면의 상담일지와 검사 이력은 열 건씩 페이지로 나뉜다(F18-g). 종이에는 화면 대신 인쇄용 서류(CaseSheet와 검사 이력의 인쇄용 표)가 찍히고,
  // 거기에는 일지와 이력이 전부 실린다 (F22-h, 결정 2026-11-13). 전체 수는 서버 응답에서 센다.
  // seed의 케이스는 일지 5건, 이력 4줄이라 한 페이지뿐이다. 여러 페이지에서 보려면 heavy.mjs로 자료를 넣은 뒤 이 검사를 돌린다(README의 '대량 데이터 확인')
  const detail = (await api("GET", `/api/cases/${haru.latest_case.id}`)).body
  const noteTotal = detail.notes.length
  const history = (await api("GET", `/api/students/${haru.id}/runs`)).body
  const rowTotal = history.runs.length + history.external_results.length + history.drawing_records.length
  await go(caseUrl); await waitFor(caseReady)
  const onScreen = await evaluate(`({ notes: ${SHOWN}('.note-list:not(#discarded-notes) > li.note').length, rows: ${SHOWN}('.history-row:not(.history-head)').length, sheet: ${SHOWN}('.case-sheet, .history-sheet').length })`)
  await printing(true)
  const onPaper = await evaluate(`({ entries: ${SHOWN}('.case-sheet-entry').length, rows: ${SHOWN}('.history-sheet tbody tr').length, screenParts: ${SHOWN}('.case-head, .case-main, .note-list, .history-rows, .pager').length })`)
  await printing(false)
  check("케이스 화면: 상담일지와 검사 이력은 한 페이지에 열 건까지, 인쇄용 서류는 보이지 않음", onScreen.notes === Math.min(noteTotal, 10) && onScreen.rows === Math.min(rowTotal, 10) && onScreen.sheet === 0, { noteTotal, rowTotal, onScreen })
  check("케이스 인쇄: 화면 대신 서류가 찍히고 상담일지와 검사 이력이 전부 실림", noteTotal > 0 && rowTotal > 0 && onPaper.entries === noteTotal && onPaper.rows === rowTotal && onPaper.screenParts === 0, { noteTotal, rowTotal, onPaper })

  // 케이스 ②: 지운 일지를 펼친 채로 인쇄한다. 서류의 제목, 인적사항 표, 구역의 제목 띠, 일지, 검사 이력의 표, 그래프는 남고 버튼과 지운 일지는 빠진다
  await go(caseUrl); await waitFor(caseReady)
  await evaluate("document.querySelector('.discarded-notes > button')?.click()")
  const opened = await waitFor("!!document.getElementById('discarded-notes')", 5000)
  const screenGrid = await evaluate("getComputedStyle(document.querySelector('.case-columns')).display")
  await printing(true)
  const caseShown = await count([".case-sheet-title", ".case-sheet-table", ".case-sheet-bar", ".case-sheet-entry", ".history-title h3", ".history-sheet tbody tr", ".trend-chart svg"])
  // 인적사항 표의 이름 칸과 값 칸, 이름 칸의 바탕. 회색 바탕은 인쇄 창의 '배경 그래픽'을 켜지 않아도 찍혀야 한다(print-color-adjust: exact)
  const caseState = await evaluate(`(() => {
    const cells = Object.fromEntries([...document.querySelectorAll('.case-sheet > .case-sheet-table:first-of-type th')].map((th) => [th.textContent, th.nextElementSibling.textContent]))
    const label = getComputedStyle(document.querySelector('.case-sheet-table th'))
    return { grid: getComputedStyle(document.querySelector('.case-columns')).display, cells, back: label.backgroundColor, exact: label.getPropertyValue('print-color-adjust') || label.getPropertyValue('-webkit-print-color-adjust') }
  })()`)
  const caseControls = await evaluate(CONTROLS)
  check(`케이스 인쇄: 1단(화면은 ${screenGrid === "grid" ? "2단" : screenGrid})`, screenGrid === "grid" && caseState.grid !== "grid", caseState.grid)
  check("케이스 인쇄: 서류의 제목, 표, 구역의 제목 띠, 일지, 검사 이력의 표, 그래프가 남음", Object.values(caseShown).every((n) => n > 0), caseShown)
  check("케이스 인쇄(지운 일지 펼친 채): 버튼 · 링크 버튼 · 입력 양식 · 선택 버튼 · 준비 중 · 지운 일지 · 헤더가 빠짐", opened && caseControls.length === 0, { opened, caseControls })
  check("케이스 인쇄: 인적사항 표에 이름, 학년-반-번호, 상담 기간, 위험도가 적히고 이름 칸의 회색 바탕은 배경 설정과 상관없이 찍힘", caseState.cells["이름"] === haru.name && caseState.cells["학년-반-번호"] === "2-1-07"
    && caseState.cells["상담 기간"].startsWith(`${detail.opened_at.slice(0, 10)}~`) && ["위기", "주의", "관찰", "일반"].includes(caseState.cells["위험도"]) && caseState.back !== "rgba(0, 0, 0, 0)" && caseState.exact === "exact", caseState)
  await printing(false)

  // 헤더 '관리' 창(F5-2b)을 연 채 인쇄해도 창이 종이에 남지 않는다 — 헤더 묶음 안에 있어 헤더와 함께 빠진다
  await evaluate("document.querySelector('.manage-button')?.click()")
  const manageOpen = await waitFor("!!document.querySelector('.manage-panel')", 5000)
  await printing(true)
  const manageShown = await evaluate(`${SHOWN}('.manage-panel, .manage-panel button').length`)
  check("관리 창을 연 채 케이스 인쇄: 창 · 그 안 버튼이 남지 않음", manageOpen && manageShown === 0, { manageOpen, manageShown })
  await printing(false)
  await evaluate("document.querySelector('.manage-button')?.click()")

  // 케이스 없는 학생의 화면 (F22-h): 같은 서류가 찍힌다. 기록은 전부 실리고 버튼과 페이지 번호는 빠진다. seed의 2-3-11은 기록이 한 건이다
  const loose = students.find((row) => row.display_code === "2-3-11")
  const looseTotal = (await api("GET", `/api/students/${loose.id}/notes`)).body.length
  await go(`${BASE}/students/${loose.id}`); await waitFor("!!document.querySelector('.note-list')")
  const looseScreen = await evaluate(`({ notes: ${SHOWN}('.note-list > li.note').length, sheet: ${SHOWN}('.case-sheet').length })`)
  await printing(true)
  const loosePaper = await evaluate(`({ title: ${SHOWN}('.case-sheet-title').length, entries: ${SHOWN}('.case-sheet-entry').length, screenParts: ${SHOWN}('.case-head, .quick-notes, .history-rows, .pager').length, controls: ${CONTROLS} })`)
  await printing(false)
  check("케이스 없는 학생 화면의 인쇄: 화면 대신 서류가 찍히고 기록이 전부 실림, 버튼과 페이지 번호는 빠짐", looseTotal > 0 && looseScreen.notes === Math.min(looseTotal, 10) && looseScreen.sheet === 0
    && loosePaper.title === 1 && loosePaper.entries === looseTotal && loosePaper.screenParts === 0 && loosePaper.controls.length === 0, { looseTotal, looseScreen, loosePaper })

  // 결과 화면(위기 응답 실시): 종이에는 화면 대신 인쇄용 서류(ResultSheet)가 찍힌다 (F22-i). 제목, 표, 문항 전부, 안내 글이 남고 화면 쪽과 버튼은 빠진다.
  // 표에는 이름, 검사, 연도까지 적은 실시일, 총점이 적히고, 알림마다 확인했는지가 글자로 적힌다(미확인이면 '미확인')
  const runs = (await api("GET", `/api/students/${haru.id}/runs`)).body.runs
  const crisisRun = runs.find((run) => run.alert_level === "crisis")
  const run = (await api("GET", `/api/runs/${crisisRun.id}`)).body
  await go(`${BASE}/runs/${crisisRun.id}`); await waitFor("!!document.querySelector('.result-flag') && !!document.querySelector('.result-items')")
  const resultScreen = await evaluate(`({ sheet: ${SHOWN}('.result-sheet').length, items: ${SHOWN}('.result-item').length })`)
  await printing(true)
  const resultShown = await count([".case-sheet-title", ".case-sheet-table", ".case-sheet-bar", ".result-sheet-items tbody tr", ".result-sheet-note"])
  const resultPaper = await evaluate(`(() => {
    const cells = Object.fromEntries([...document.querySelectorAll('.result-sheet > .case-sheet-table:not(.result-sheet-items) th')].map((th) => [th.textContent, th.nextElementSibling.textContent]))
    return { cells, rows: ${SHOWN}('.result-sheet-items tbody tr').length, crisisRows: ${SHOWN}('.result-sheet-items tr[data-alert="crisis"]').length,
      alertLines: [...document.querySelectorAll('.result-sheet-alert')].map((line) => line.textContent).filter((text) => text.includes('미확인') || text.includes(' 확인 ')).length,
      screenParts: ${SHOWN}('.result-head, .result-summary, .result-items-block, .result-foot').length }
  })()`)
  const resultControls = await evaluate(CONTROLS)
  await printing(false)
  check("결과 화면: 문항은 그대로 보이고 인쇄용 서류는 보이지 않음", resultScreen.sheet === 0 && resultScreen.items === run.items.length, resultScreen)
  check("결과 인쇄: 화면 대신 서류가 찍히고 문항이 전부 실림, 제목과 표와 안내 글이 남고 버튼은 빠짐", Object.values(resultShown).every((n) => n > 0) && resultPaper.rows === run.items.length
    && resultPaper.screenParts === 0 && resultControls.length === 0, { resultShown, rows: resultPaper.rows, screenParts: resultPaper.screenParts, resultControls })
  check("결과 인쇄: 표에 이름, 검사, 연도까지 적은 실시일, 총점이 적히고 알림마다 확인했는지가 글자로 적힘, 위기 응답 문항의 줄 표시", resultPaper.cells["이름"] === haru.name && resultPaper.cells["검사"] === run.assessment.name
    && resultPaper.cells["실시일"].startsWith(`${run.started_at.slice(0, 4)}년`) && resultPaper.cells["총점"].startsWith(`${run.total_score} / ${run.max_score}`)
    && resultPaper.alertLines === run.alerts.length && run.alerts.length > 0 && resultPaper.crisisRows > 0, resultPaper)

  // 홈 · 학생 목록 · 월간 일정: 빈 종이 — 학생 이름 · 위험도 명단이 종이로 남지 않게(화면이 다 뜬 뒤, 본문이 하나도 보이지 않는다)
  const blank = {}
  for (const [path, ready] of [["/", ".dash-columns .memo-form"], ["/students", ".student-table"], ["/schedule", ".calendar-cell"]]) {
    await go(`${BASE}${path}`)
    if (!(await waitFor(`!!document.querySelector(${JSON.stringify(ready)})`))) { blank[path] = "안 뜸"; continue }
    await printing(true)
    // 시연 서버의 '시연용, 가상 데이터' 표시는 본문이 아니다. 종이에 남는 것이 맞으니 세지 않는다(F22-h: 시연 서버에서 돌리면 이 검사만 실패했다)
    blank[path] = await evaluate(`${SHOWN}('.app-main *').filter((el) => !el.closest('.app-notices')).length`)
    await printing(false)
  }
  check("홈 · 학생 목록 · 월간 일정 인쇄: 빈 종이(본문이 하나도 안 보임)", Object.values(blank).every((n) => n === 0), blank)

  // 시연 표시: 시연 서버(APP_ENV=demo)에서만 헤더에 뜨고 인쇄에도 남는다 — 그 밖의 서버에선 이 검사를 건너뛴다
  const health = (await api("GET", "/api/health")).body
  if (health?.env === "demo") {
    await go(caseUrl); await waitFor("!!document.querySelector('.server-status')")
    await printing(true)
    check("시연 서버 인쇄: '시연용 · 가상 데이터' 표시가 남음", (await evaluate(`${SHOWN}('.server-status[data-status=demo]').length`)) === 1)
    await printing(false)
  } else {
    console.log(`  (시연 표시: 서버가 ${health?.env ?? "?"} — demo일 때만 본다)`)
  }

  // 잠금 중 인쇄: 잠금 창만 — 뒤 화면은 자리까지 빠진다(화면에선 visibility로 숨겨 자리가 남는다)
  await go(caseUrl); await waitFor("!!document.querySelector('.case-head')")
  await evaluate("[...document.querySelectorAll('.account button')].find((b) => b.textContent.trim() === '잠금')?.click()")
  const locked = await waitFor("!!document.querySelector('.relogin')", 5000)
  await printing(true)
  const lock = await evaluate(`({ behind: ${SHOWN}('#root > :not(.relogin-backdrop)').length, window: ${SHOWN}('.relogin').length })`)
  check("잠금 중 인쇄: 잠금 창만(뒤 화면은 자리까지 빠짐)", locked && lock.behind === 0 && lock.window === 1, lock)
  await printing(false)

  console.log(`\n${passed}/${total} checks passed`)
} catch (err) {
  console.error("ERROR", err)
  process.exitCode = 1
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? (passed === total ? 0 : 1)) }
