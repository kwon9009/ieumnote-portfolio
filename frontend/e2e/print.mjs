// F4-4-b: 인쇄 자동 검사. 인쇄 규칙이 index.css 끝의 @media print 한 곳에만 있는지(visibility 없음, 그 밖의 @media는 모두 screen),
// 인쇄 모드(CDP Emulation.setEmulatedMedia: 종이에 찍지 않고 인쇄용 CSS만 켠다)로 케이스와 학생 화면은 화면 대신 인쇄용 서류로(상담일지와 검사 이력 전부),
// 결과 화면도 화면 대신 인쇄용 서류로(문항 전부), 실적 내보내기의 서류와 그림검사 기록지는 같은 모양으로(제출하는 행정 서류와 상담 서류의 맨 아래에 확인서와 같은 맺음 부분),
// 인쇄되는 화면마다 '인쇄' 버튼, 홈, 학생 목록, 월간 일정은 빈 종이로,
// 여백이 있는 종이에 쪽 구분 표시의 상자가 있고 인쇄 창의 '머리글과 바닥글'을 켜도 브라우저의 날짜와 주소가 찍히지 않는지(F23-d),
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

// 종이의 틀 (F23-d): 여백이 있는 종이는 위 여백에 쪽 구분 표시의 상자, 아래 여백에 빈 상자를 둔다. 같은 가장자리에 우리 상자가 있으면 브라우저가 머리글과 바닥글을 찍지 않는다.
// 상자는 이름 없는 @page에 한 번 적고(이름 있는 페이지에도 적용된다), 첫 쪽은 한 쪽짜리 서류에 아무것도 찍지 않는 셈법을 쓴다. 상자를 끄는 곳은 여백이 0인 검사지뿐이다
const pageRules = [...css.matchAll(/@page([^{]*)[{]/g)].map((m) => ({ name: m[1].trim(), body: blockAt(m.index).replace(/ +/g, " ") }))
const marginBox = (name, box) => { const body = pageRules.find((rule) => rule.name === name)?.body ?? "", at = body.indexOf(`@${box}`); return at < 0 ? "" : body.slice(at, body.indexOf("}", at) + 1) }
check("index.css: 여백이 있는 종이는 위 여백에 쪽 구분 표시('(3쪽 중 1쪽)', 한 쪽짜리에는 없음), 아래 여백에 빈 상자. 상자를 끄는 곳은 여백이 0인 검사지뿐",
  marginBox("", "top-right").includes('"(" counter(pages) "쪽 중 " counter(page) "쪽)"') && marginBox("", "bottom-center").includes('content: ""')
  && marginBox(":first", "top-right").includes("counter(pages, page-mark-open) counter(pages, page-mark-total) counter(pages, page-mark-first)")
  && pageRules.filter((rule) => rule.body.includes("content: none")).every((rule) => rule.body.includes("margin: 0;")),
  pageRules.map((rule) => rule.name))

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

// 인쇄 창이 만드는 PDF를 받아 이름이 붙은 글꼴과 쪽수를 읽는다 (F23-d). 브라우저의 머리글과 바닥글(날짜, 제목, 주소, 쪽 번호)은 서류에 없는 글꼴로 찍힌다.
// 그래서 '머리글과 바닥글'을 켠 것과 끈 것의 글꼴과 쪽수가 같으면 찍히지 않은 것이다. PDF는 늘 인쇄용 CSS로 만들어진다
async function pdfLook(headerFooter) {
  const res = await send("Page.printToPDF", { printBackground: false, preferCSSPageSize: true, displayHeaderFooter: headerFooter })
  const data = Buffer.from(res.result.data, "base64").toString("latin1")
  const fonts = [...new Set((data.match(/BaseFont ?.[A-Z]+.[A-Za-z0-9_-]+/g) ?? []).map((name) => name.split("+").pop()))].sort().join()
  return { fonts, pages: data.split("/Type /Page").length - data.split("/Type /Pages").length }
}
const browserMarks = async () => { const on = await pdfLook(true), off = await pdfLook(false); return { on, off, clean: on.fonts === off.fonts && on.pages === off.pages } }
const marks = {} // 서류마다 잰 것: 브라우저의 머리글과 바닥글이 찍히지 않았는가

// 보이는가 = 상자 크기가 0이 아니다(display:none이면 0). SHOWN(선택자) → 보이는 요소들
const SHOWN = `((sel) => [...document.querySelectorAll(sel)].filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 }))`
const count = (selectors) => evaluate(`Object.fromEntries(${JSON.stringify(selectors)}.map((sel) => [sel, ${SHOWN}(sel).length]))`)
// 인쇄에 남으면 안 되는 것: 버튼과 링크 버튼(버튼 종류 클래스), 입력 양식, 입력창, 페이지 번호, 선택 버튼, 준비 중, 지운 일지, 헤더(시연 표시만 남는다)
const CONTROLS = `[...${SHOWN}('.app-main :is(button, .fill-button, .line-button, .link-button, form, input, textarea, .pager, .chip, .soon-item, .discarded-notes, li.note-discarded)'),
  ...${SHOWN}('.app-header > :not(.server-status[data-status=demo])')].map((el) => el.tagName.toLowerCase() + '.' + String(el.className).split(' ')[0] + ' ' + el.textContent.trim().slice(0, 12))`
// 맺음 부분이 든 줄이 그 서류의 마지막 표의 마지막 줄인가 (F22-j). scope는 서류나 표의 선택자다
const END_ROW = `((scope) => {
  const row = ${SHOWN}('.doc-end-row').find((one) => one.closest(scope))
  if (!row || row !== row.parentElement.lastElementChild || !row.querySelector('.doc-signs')) return false
  for (let next = row.closest('table').nextElementSibling; next; next = next.nextElementSibling) if (next.tagName === 'TABLE' && next.getBoundingClientRect().height > 0) return false
  return true
})`
// 맺음 부분에 적힌 것: 날짜, 서명 줄의 칸들(이름표, 이름, '(서명)'), 학교장의 줄. 칸을 나눈 표가 아니라 글 줄이다(요구 사항 2026-11-15: 상담 사실 확인서처럼)
const SIGNS = `((block) => block ? { date: block.querySelector('.doc-date')?.textContent ?? '', lines: [...block.querySelectorAll('.doc-sign-lines > span')].map((cell) => cell.textContent).join('|'),
  head: block.querySelector('.doc-head')?.textContent ?? '' } : null)`
// 맺음 부분의 모양: 줄의 종류와 차례, 줄마다의 정렬과 글자 크기와 굵기와 위아래 여백. 서명란이 있는 서류는 모두 확인서와 같아야 한다(요구 사항 2026-11-15)
const CLOSING_LOOK = `(() => {
  const box = ${SHOWN}('.doc-closing').pop()
  if (!box) return null
  const one = (sel) => { const el = box.querySelector(sel); if (!el) return ''; const s = getComputedStyle(el); return [s.textAlign, s.fontSize, s.fontWeight, s.marginTop, s.marginBottom, s.color].join(' ') }
  return { kids: [...box.children].map((el) => el.className).join(), date: one('.doc-date'), lines: one('.doc-sign-lines') + ' ' + getComputedStyle(box.querySelector('.doc-sign-lines')).justifyContent,
    mark: one('.doc-sign-mark'), head: one('.doc-head'), headText: box.querySelector('.doc-head')?.textContent ?? '' }
})()`
const now = new Date(), todayWords = `${now.getFullYear()}년 ${now.getMonth() + 1}월 ${now.getDate()}일`
const PRINT_BUTTONS = (scope) => `[...document.querySelectorAll('${scope} button')].filter((one) => one.innerText.trim() === '인쇄' && one.getBoundingClientRect().height > 0).length`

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
  const me = (await api("GET", "/api/auth/me")).body
  const signLines = `상담사|${me.name}|(서명)`
  const headLine = `${(await api("GET", "/api/settings")).body.school.name} 학교장 (직인)`.trim()   // 학교장의 줄: 학교 설정의 학교 이름, 직인 자리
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
  const onScreen = await evaluate(`({ notes: ${SHOWN}('.note-list:not(#discarded-notes) > li.note').length, rows: ${SHOWN}('.history-row:not(.history-head)').length, sheet: ${SHOWN}('.case-sheet, .history-sheet').length, printButton: ${SHOWN}('.case-head .print-button').length })`)
  await printing(true)
  const onPaper = await evaluate(`({ entries: ${SHOWN}('.case-sheet-entry').length, rows: ${SHOWN}('.history-sheet tbody tr:not(.doc-end-row)').length, screenParts: ${SHOWN}('.case-head, .case-main, .note-list, .history-rows, .pager').length,
    endRow: ${END_ROW}('.history-sheet'),
    whens: [...document.querySelectorAll('.case-sheet-entry')].map((entry) => [...entry.querySelectorAll('th')].find((th) => th.textContent === '상담일시')?.nextElementSibling.textContent ?? ''),
    dates: [...document.querySelectorAll('.history-sheet tbody tr:not(.doc-end-row)')].map((row) => row.cells[0].textContent),
    values: [...document.querySelectorAll('.case-sheet-entry')].map((entry) => ['상담회기', '상담방법', '상담대상', '상담유형', '상담영역', '상담주제']
      .map((name) => [...entry.querySelectorAll('th')].find((th) => th.textContent === name)?.nextElementSibling.textContent ?? '?').join('|')),
    labels: [...document.querySelectorAll('.case-sheet-entry')[0]?.querySelectorAll('th') ?? []].map((th) => th.textContent).join(','), signs: ${SHOWN}('.doc-signs').map((block) => ${SIGNS}(block)) })`)
  marks.case = await browserMarks()
  await printing(false)
  check("케이스 화면: 상담일지와 검사 이력은 한 페이지에 열 건까지, 인쇄용 서류는 보이지 않음", onScreen.notes === Math.min(noteTotal, 10) && onScreen.rows === Math.min(rowTotal, 10) && onScreen.sheet === 0, { noteTotal, rowTotal, onScreen })
  check("케이스 인쇄: 화면 대신 서류가 찍히고 상담일지와 검사 이력이 전부 실림", noteTotal > 0 && rowTotal > 0 && onPaper.entries === noteTotal && onPaper.rows === rowTotal && onPaper.screenParts === 0, { noteTotal, rowTotal, onPaper })
  // 일지의 칸은 교육부 Wee 가이드 [서식 4] 상담 일지(예시)의 칸이고(학생별 상담기록과 같다), 서류의 맨 아래에 맺음 부분이 하나 있다.
  // 확인서와 같은 꼴이다: 인쇄한 날짜, 상담사의 서명 줄, 학교장의 줄과 직인 자리 (F22-j)
  check("케이스 인쇄: 일지의 칸이 서식 4의 칸(상담회기, 상담일시, 상담방법, 상담대상, 상담유형, 상담영역, 상담주제, 상담내용, 향후계획)이고 맨 아래에 맺음 부분(날짜, 상담사의 서명 줄, 학교장과 직인)",
    onPaper.labels === "상담회기,상담일시,상담방법,상담대상,상담유형,상담영역,상담주제,상담내용,향후계획" && onPaper.signs.length === 1 && onPaper.signs[0].date === todayWords && onPaper.signs[0].lines === signLines
    && onPaper.signs[0].head === headLine, { labels: onPaper.labels, signs: onPaper.signs, todayWords, headLine })
  // 종이의 일지와 검사 이력은 시간순이다(화면의 목록은 최근 것부터). 학생별 상담기록, 공식 대장 예시와 같은 순서다 (F22-j)
  const ascending = (list) => list.length > 1 && list.every((value, index) => index === 0 || list[index - 1] <= value)
  check("케이스 인쇄: 상담일지와 검사 이력은 시간순(화면의 목록은 최근 것부터)", ascending(onPaper.whens) && ascending(onPaper.dates),
    { whens: onPaper.whens.map((when) => when.slice(0, 13)), dates: onPaper.dates })
  // 일지 칸에 적는 말(본인, 대면, 자동으로 만드는 상담주제 문장)은 화면이 따로 만든다(labels.ts의 FORM4_TARGET, FORM4_METHOD, autoLine).
  // 서버가 학생별 상담기록에 적는 값(services/exports.py)과 어긋나지 않는지 본다. 읽기만 한다
  const record = (await api("GET", `/api/exports/record/${haru.id}`)).body
  const sameAsRecord = record.notes.filter((note) => note.case_id === haru.latest_case.id).map((note) => [
    note.session_no !== null ? `${note.session_no}회기` : note.pre_intake ? "접수 전 기록" : note.target === "본인" ? "-" : `${note.target} 상담`,
    note.method, note.target, note.group ?? "-", note.neis_type ?? "", note.topic ?? ""].join("|"))
  check("케이스 인쇄: 일지 칸의 값(회기, 방법, 대상, 유형, 영역, 주제)이 서버가 학생별 상담기록에 적는 값과 같음",
    sameAsRecord.length === noteTotal && JSON.stringify(onPaper.values) === JSON.stringify(sameAsRecord), { paper: onPaper.values.slice(0, 3), record: sameAsRecord.slice(0, 3) })

  // 기간을 골라 인쇄 (F22-j, 요구 사항 2026-11-15): '인쇄' 버튼의 창에서 기간을 고르면 종이에는 그 기간의 일지만 실린다. 창은 종이에 찍히지 않고, 창을 닫으면 전부로 돌아간다.
  // 인쇄 창을 실제로 열지 않게 window.print를 세는 함수로 바꿔 둔다(이 페이지에서만)
  const noteDays = detail.notes.map((note) => note.held_at.slice(0, 10)).sort()
  const spanFrom = noteDays[Math.floor(noteDays.length / 2)], spanTo = noteDays[noteDays.length - 1]
  const inSpan = noteDays.filter((day) => day >= spanFrom && day <= spanTo).length
  await evaluate("window.print = () => { window.printCalls = (window.printCalls || 0) + 1 }")
  await evaluate("document.querySelector('.print-button').click()")
  await waitFor("!!document.querySelector('.print-range')")
  await evaluate("[...document.querySelectorAll('.print-range .chip')].find((chip) => chip.innerText.trim() === '기간').click()")
  await waitFor("!!document.querySelector('.print-range input[aria-label=시작]')")
  await fill(".print-range input[aria-label=시작]", spanFrom); await fill(".print-range input[aria-label=끝]", spanTo)
  await evaluate("document.querySelector('.print-range .fill-button').click()"); await sleep(300)
  await printing(true)
  const ranged = await evaluate(`({ entries: ${SHOWN}('.case-sheet-entry').length, calls: window.printCalls || 0, window: ${SHOWN}('.print-range').length, charts: ${SHOWN}('.trend-chart').length })`)
  await printing(false)
  await evaluate("[...document.querySelectorAll('.print-range .line-button')].find((button) => button.innerText.trim() === '닫기').click()"); await sleep(300)
  await printing(true)
  const afterClose = await evaluate(`${SHOWN}('.case-sheet-entry').length`)
  await printing(false)
  check("케이스 인쇄: 기간을 고르면 그 기간의 상담일지만 실리고 고르는 창은 찍히지 않음, 창을 닫으면 전부로 돌아감",
    inSpan > 0 && inSpan < noteTotal && ranged.entries === inSpan && ranged.calls === 1 && ranged.window === 0 && ranged.charts === 0 && afterClose === noteTotal, { spanFrom, spanTo, inSpan, ranged, afterClose })

  // '사례개념화 포함' (F22-j, 결정 2026-11-15): 사례개념화를 적어 둔 케이스에서만 인쇄 창에 체크가 보인다. 고르기 전에는 전체면 싣고 기간이면 뺀다.
  // 직접 고르면 그 값을 따르고, 창을 닫으면 서류는 다시 전부를 싣는다. seed의 케이스에는 사례개념화가 없어 체크가 보이지 않는 것만 본다.
  // heavy.mjs로 자료를 넣은 뒤에 돌리면 체크의 동작까지 본다. 창은 앞에서 고른 '기간' 그대로 열린다
  const written = Object.values(detail.formulation ?? {}).some((value) => typeof value === "string" && value.trim() !== "")
  const paperFormulation = async () => {
    await printing(true)
    const shown = await evaluate(`({ bar: ${SHOWN}('.case-sheet-bar').filter((bar) => bar.textContent === '사례개념화').length, entries: ${SHOWN}('.case-sheet-entry').length })`)
    await printing(false)
    return shown
  }
  const pressPrint = async () => { await evaluate("document.querySelector('.print-range .fill-button').click()"); await sleep(300) }
  const closeWindow = async () => { await evaluate("[...document.querySelectorAll('.print-range .line-button')].find((button) => button.innerText.trim() === '닫기').click()"); await sleep(300) }
  const box = "document.querySelector('.print-range input[type=checkbox]')"
  await evaluate("document.querySelector('.print-button').click()"); await waitFor("!!document.querySelector('.print-range')")
  const option = await evaluate(`({ box: !!${box}, checked: ${box}?.checked ?? null })`)
  if (written) {
    await pressPrint(); const periodOff = await paperFormulation()
    await evaluate(`${box}.click()`); await pressPrint(); const periodOn = await paperFormulation()
    await evaluate("[...document.querySelectorAll('.print-range .chip')].find((chip) => chip.innerText.trim() === '전체').click()")
    await evaluate(`${box}.click()`); await pressPrint(); const wholeOff = await paperFormulation()
    await closeWindow(); const closed = await paperFormulation()
    check("케이스 인쇄: '사례개념화 포함'을 고르기 전에는 기간 인쇄에서 빠지고, 켜면 기간 인쇄에도 실리고, 끄면 전체 인쇄에서도 빠짐. 창을 닫으면 다시 전부",
      option.box && option.checked === false && periodOff.bar === 0 && periodOn.bar === 1 && periodOn.entries === inSpan && wholeOff.bar === 0 && wholeOff.entries === noteTotal
      && closed.bar === 1 && closed.entries === noteTotal, { option, periodOff, periodOn, wholeOff, closed })
  } else {
    await closeWindow()
    check("케이스 인쇄: 사례개념화를 적지 않은 케이스의 인쇄 창에는 '사례개념화 포함'이 보이지 않음", !option.box, option)
  }

  // 케이스 ②: 지운 일지를 펼친 채로 인쇄한다. 서류의 제목, 인적사항 표, 구역의 제목, 일지, 검사 이력의 표, 그래프는 남고 버튼과 지운 일지는 빠진다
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
  check("케이스 인쇄: 서류의 제목, 표, 구역의 제목, 일지, 검사 이력의 표, 그래프가 남음", Object.values(caseShown).every((n) => n > 0), caseShown)
  check("케이스 인쇄(지운 일지 펼친 채): 버튼 · 링크 버튼 · 입력 양식 · 선택 버튼 · 준비 중 · 지운 일지 · 헤더가 빠짐", opened && caseControls.length === 0, { opened, caseControls })
  check("케이스 인쇄: 인적사항 표에 학생명, 학년/반, 상담 기간, 위험도가 적히고 이름 칸의 회색 바탕은 배경 설정과 상관없이 찍힘", caseState.cells["학생명"] === haru.name && caseState.cells["학년/반"] === "2-1 (7번)"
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
  const looseScreen = await evaluate(`({ notes: ${SHOWN}('.note-list > li.note').length, sheet: ${SHOWN}('.case-sheet').length, printButton: ${SHOWN}('.case-head .print-button').length })`)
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
  const resultScreen = await evaluate(`({ sheet: ${SHOWN}('.result-sheet').length, items: ${SHOWN}('.result-item').length, printButton: ${SHOWN}('.result-head .print-button').length })`)
  // 결과 화면의 '인쇄' 버튼 (F22-j, 요구 사항 2026-11-15): 누르면 인쇄 창이 열린다. 실제로 열지 않게 세는 함수로 바꿔 둔다(이 페이지에서만)
  await evaluate("window.print = () => { window.printCalls = (window.printCalls || 0) + 1 }; document.querySelector('.result-head .print-button')?.click()")
  const resultPrintCalls = await evaluate("window.printCalls || 0")
  await printing(true)
  const resultShown = await count([".case-sheet-title", ".case-sheet-table", ".case-sheet-bar", ".result-sheet-items tbody tr", ".result-sheet-note"])
  const resultPaper = await evaluate(`(() => {
    const cells = Object.fromEntries([...document.querySelectorAll('.result-sheet > .case-sheet-table:not(.result-sheet-items) th')].map((th) => [th.textContent, th.nextElementSibling.textContent]))
    return { cells, rows: ${SHOWN}('.result-sheet-items tbody tr:not(.doc-end-row)').length, signs: ${SHOWN}('.doc-signs').length, crisisRows: ${SHOWN}('.result-sheet-items tr[data-alert="crisis"]').length,
      alertLines: [...document.querySelectorAll('.result-sheet-alert')].map((line) => line.textContent).filter((text) => text.includes('미확인') || text.includes(' 확인 ')).length,
      screenParts: ${SHOWN}('.result-head, .result-summary, .result-items-block, .result-foot').length }
  })()`)
  const resultControls = await evaluate(CONTROLS)
  marks.result = await browserMarks()
  await printing(false)
  check("결과 화면: 문항은 그대로 보이고 인쇄용 서류는 보이지 않음", resultScreen.sheet === 0 && resultScreen.items === run.items.length, resultScreen)
  check("결과 인쇄: 화면 대신 서류가 찍히고 문항이 전부 실림, 제목과 표와 안내 글이 남고 버튼은 빠짐", Object.values(resultShown).every((n) => n > 0) && resultPaper.rows === run.items.length
    && resultPaper.screenParts === 0 && resultControls.length === 0, { resultShown, rows: resultPaper.rows, screenParts: resultPaper.screenParts, resultControls })
  // 검사 결과는 검사 쪽 서류라 서명 줄을 두지 않는다(요구 사항 2026-11-15: 제출하는 행정 서류와 상담 서류에만)
  check("결과 인쇄: 표에 성명, 검사, 연도까지 적은 검사일시, 총점이 적히고 알림마다 확인했는지가 글자로 적힘, 위기 응답 문항의 줄 표시, 서명 줄은 없음", resultPaper.cells["성명"] === haru.name && resultPaper.cells["검사"] === run.assessment.name
    && resultPaper.cells["검사일시"].startsWith(`${run.started_at.slice(0, 4)}년`) && resultPaper.cells["총점"].startsWith(`${run.total_score} / ${run.max_score}`)
    && resultPaper.alertLines === run.alerts.length && run.alerts.length > 0 && resultPaper.crisisRows > 0 && resultPaper.signs === 0, resultPaper)

  // 실적 내보내기의 서류 다섯 (F22-j): 어느 서류나 같은 모양으로 찍힌다. 제목은 가운데에 같은 크기(18pt는 24px), 이름 칸과 표 머리는 회색 바탕에 가운데다(배경 설정과 상관없이 찍힌다).
  // 상담관리대장, 검사 결과, 실적 집계, 학생별 상담기록의 맨 아래에는 맺음 부분(인쇄한 날짜, 상담사의 서명 줄, 학교장과 직인)이 있다.
  // 상담 사실 확인서도 같은 부품이고 맨 위에 확인 문구가 더 있다(확인자 서명, 학교장 직인은 공식 예시의 자리다).
  // 제목은 상자 안에 있고 학교 서류에는 상자 안에 학교 이름이 적힌다(확인서는 맨 아래에 학교장 이름으로 내므로 적지 않는다). 자료를 만들지 않는다(기간에 줄이 없어도 서류는 그려진다)
  const docs = {}
  for (const tab of ["ledger", "results", "summary", "record", "certificate"]) {
    await go(`${BASE}/exports?tab=${tab}${tab === "record" || tab === "certificate" ? `&student=${haru.id}` : ""}`)
    await waitFor("!!document.querySelector('.ledger-sheet .form-table, .doc-sheet .form-table')")
    const printButton = await evaluate(PRINT_BUTTONS(".export-actions"))
    await printing(true)
    docs[tab] = await evaluate(`(() => {
      const title = ${SHOWN}('.sheet-title')[0], label = ${SHOWN}('.form-table th')[0], signs = ${SHOWN}('.doc-signs')[0]
      const t = title ? getComputedStyle(title) : null, l = label ? getComputedStyle(label) : null
      return { title: t ? t.fontSize + ' ' + t.textAlign : '', label: l ? l.backgroundColor + ' ' + l.textAlign + ' ' + l.getPropertyValue('print-color-adjust') : '',
        signs: ${SIGNS}(signs), endRow: ${END_ROW}('.ledger-sheet, .doc-sheet'), look: ${CLOSING_LOOK},
        closing: [...document.querySelectorAll('.certificate-sheet .doc-end-row .doc-closing > *')].map((line) => line.className).join(),
        marks: ${SHOWN}('.doc-sign-mark').map((mark) => mark.textContent), controls: ${CONTROLS}.length,
        boxed: !!title && title.parentElement.classList.contains('doc-title') && getComputedStyle(title.parentElement).borderTopWidth !== '0px', school: ${SHOWN}('.doc-title-school').map((name) => name.textContent).join() }
    })()`)
    docs[tab].printButton = printButton
    marks[tab] = await browserMarks()
    if (tab === "certificate") { // 대조: 여백의 상자를 끄면 브라우저의 머리글과 바닥글이 찍힌다. 이 검사가 그것을 잡아낸다는 뜻이다
      await evaluate("document.head.insertAdjacentHTML('beforeend', '<style id=no-page-boxes>@page { @top-right { content: none; } @bottom-center { content: none; } } @page :first { @top-right { content: none; } }</style>')")
      marks.control = await browserMarks()
      await evaluate("document.getElementById('no-page-boxes').remove()")
    }
    await printing(false)
  }
  const looks = Object.values(docs)
  check("내보내기 서류 인쇄: 다섯 서류의 제목이 상자 안 가운데에 같은 크기이고 이름 칸은 회색 바탕에 가운데(배경 설정과 상관없이 찍힘), 버튼은 빠짐",
    looks.every((doc) => doc.title === "24px center" && doc.boxed && doc.label === "rgb(236, 236, 236) center exact" && doc.controls === 0)
    && ["ledger", "results", "summary", "record"].every((tab) => docs[tab].school !== "") && docs.certificate.school === "", docs)
  const signed = ["ledger", "results", "summary", "record"].every((tab) => docs[tab].signs?.date === todayWords && docs[tab].signs.lines === signLines && docs[tab].signs.head === headLine)
  check("내보내기 서류 인쇄: 대장, 검사 결과, 실적 집계, 학생별 상담기록의 맨 아래에 맺음 부분(날짜, 상담사 이름과 '(서명)', 학교장과 '(직인)'), 확인서에도 공식 예시의 자리대로 '(서명)'과 '(직인)'",
    signed && docs.certificate.signs === null && looks.every((doc) => doc.marks.join() === "(서명),(직인)"), { me: me.name, todayWords, headLine, docs })
  // 서명란이 있는 서류의 맺음 부분은 확인서의 것과 같은 모양이다 (F22-j, 요구 사항 2026-11-15: 확인서의 서명란처럼 통일).
  // 같은 부품(DocClosing)이라 줄의 종류와 차례(날짜, 서명 줄, 학교장의 줄), 줄마다의 정렬과 글자 크기와 굵기와 여백이 같다. 확인서만 맨 위에 확인 문구가 있다
  const base = docs.certificate.look
  const sameLook = ["ledger", "results", "summary", "record"].every((tab) => { const look = docs[tab].look
    return look && look.kids === "doc-date,doc-sign-lines,doc-head" && look.date === base.date && look.lines === base.lines && look.mark === base.mark && look.head === base.head && look.headText === base.headText })
  check("서명란이 있는 서류의 맺음 부분이 확인서와 같은 모양: 날짜(가운데), 서명 줄(오른쪽), 학교장의 줄(가운데 굵은 글자와 직인). 확인서만 확인 문구가 더 있음",
    base !== null && base.kids === "doc-confirm,doc-date,doc-sign-lines,doc-head" && base.headText === headLine && sameLook,
    { certificate: base, others: Object.fromEntries(["ledger", "results", "summary", "record"].map((tab) => [tab, docs[tab].look])) })
  // 맺음 부분은 서류의 마지막 표의 마지막 줄이다 (F22-j): 표 뒤에 따로 두면 표가 페이지 끝에서 끝날 때 맺음 부분만 다음 장에 홀로 남는다
  // (여러 장에 걸친 표 뒤의 상자를 브라우저가 표의 마지막 줄과 같이 넘기지 못한다. 줄과 줄은 같이 넘긴다)
  // 상담 사실 확인서는 맺음 부분(확인 문구, 날짜, 확인자, 학교장)이 한 덩어리로 표의 마지막 줄에 있다
  check("맺음 부분은 마지막 표의 마지막 줄: 케이스의 검사 이력, 대장, 검사 결과 목록, 실적 집계, 학생별 상담기록. 확인서도 맺음 부분이 한 덩어리로 표의 마지막 줄에",
    onPaper.endRow && ["ledger", "results", "summary", "record"].every((tab) => docs[tab].endRow) && docs.certificate.closing === "doc-confirm,doc-date,doc-sign-lines,doc-head",
    { case: onPaper.endRow, docs: Object.fromEntries(Object.entries(docs).map(([tab, doc]) => [tab, doc.endRow])), closing: docs.certificate.closing })

  // 학생별 상담기록의 기간 (F22-j): 기간을 고르면 그 기간의 일지만 받아 싣고, 서류에 기간이 적힌다. 전체가 처음 값이다
  await go(`${BASE}/exports?tab=record&student=${haru.id}`)
  await waitFor("!!document.querySelector('.record-sheet .session-table, .record-sheet .muted')")
  const wholeRecord = await evaluate("({ sessions: document.querySelectorAll('.record-sheet .session-table').length, period: [...document.querySelectorAll('.record-sheet th')].some((th) => th.textContent === '기간'), seat: [...document.querySelectorAll('.record-sheet th')].find((th) => th.textContent === '학년/반')?.nextElementSibling.textContent ?? '' })")
  // '사례개념화 포함' (F22-j, 결정 2026-11-15): 사례개념화가 실린 기록에서만 체크가 보인다(처음 값은 실음). 끄면 사례개념화의 표가 빠진다.
  // 다른 상담 도구의 비전자문서(내담자별 상담기록)가 같은 체크로 고르게 한다. seed에는 사례개념화가 없어 체크가 보이지 않는 것만 본다
  const recordWritten = record.cases.some((one) => one.formulation)
  const caseTables = "document.querySelectorAll('.record-case .doc-table').length", recordBox = "document.querySelector('.exports .export-options input[type=checkbox]')"
  const recordOption = { box: await evaluate(`!!${recordBox}`), checked: await evaluate(`${recordBox}?.checked ?? null`), before: await evaluate(caseTables) }
  if (recordOption.box) {
    await evaluate(`${recordBox}.click()`); await sleep(200); recordOption.after = await evaluate(caseTables)
    await evaluate(`${recordBox}.click()`); await sleep(200)
  }
  check("학생별 상담기록: 사례개념화가 실린 기록에서만 '사례개념화 포함'이 보이고(처음 값은 실음), 끄면 사례개념화의 표가 빠짐",
    recordOption.box === recordWritten && (!recordWritten || (recordOption.checked === true && recordOption.after < recordOption.before)), { recordWritten, recordOption })
  // 기간은 버튼 셋(전체, 이번 학년도, 지난 학년도)과 그 옆에 늘 보이는 날짜 칸 둘이다 (F24-a, 결정 138: '직접' 버튼만 없앴다). 처음에는 전체가 눌려 있고 날짜 칸에는 첫 일지의 날짜와 오늘이 적혀 있다
  const periodReady = await waitFor("!!document.querySelector('.export-period input[aria-label=시작]')", 4000)
  const periodBox = await evaluate("({ chips: [...document.querySelectorAll('.export-period .chip')].map((chip) => chip.innerText.trim() + (chip.getAttribute('aria-pressed') === 'true' ? '(고름)' : '')).join(), dates: [...document.querySelectorAll('.export-period input[type=date]')].map((input) => input.value) })")
  if (periodReady) {   // 날짜 칸이 처음부터 보이지 않는 화면이면 고르지 않고 내려가, 아래 판정이 실패로 찍힌다
    await fill(".export-period input[aria-label=시작]", spanFrom); await fill(".export-period input[aria-label=끝]", spanTo)
    await waitFor("[...document.querySelectorAll('.record-sheet th')].some((th) => th.textContent === '기간')")
  }
  const partRecord = await evaluate("({ sessions: document.querySelectorAll('.record-sheet .session-table').length, period: [...document.querySelectorAll('.record-sheet th')].find((th) => th.textContent === '기간')?.nextElementSibling.textContent ?? '' })")
  check("학생별 상담기록: 기간은 버튼 셋(전체가 처음 값, '직접' 없음)과 늘 보이는 날짜 칸 둘(첫 일지의 날짜부터), 날짜를 고치면 그 기간의 일지만 실리고 서류에 기간이 적힘, 학년/반은 케이스 서류와 같은 꼴",
    periodReady && periodBox.chips === "전체(고름),이번 학년도,지난 학년도" && periodBox.dates.length === 2 && periodBox.dates.every((value) => value !== "") && periodBox.dates[0] <= periodBox.dates[1]
      && !wholeRecord.period && wholeRecord.sessions >= partRecord.sessions && partRecord.sessions > 0 && partRecord.period === `${spanFrom}~${spanTo}` && wholeRecord.seat === "2-1 (7번)", { periodBox, wholeRecord, partRecord })

  // 나이스 업로드 파일의 고르기 (F24-a, 결정 138): 상태 필터 '미업로드'(처음에 켜짐)와 기간 버튼 둘(지난 달, 이번 달), 늘 보이는 날짜 칸 둘이다. '직접' 버튼은 없다.
  // 버튼은 날짜 칸을 그 달의 첫날과 끝날로 채우고 '미업로드'는 켜진 그대로다(이미 올린 내역이 파일에 다시 들어가지 않게). 조회만 하고 기록은 고치지 않는다
  await go(`${BASE}/exports?tab=neis`)
  const neisReady = await waitFor("!!document.querySelector('.export-period input[aria-label=시작]')", 6000)
  const neisLook = "({ names: [...document.querySelectorAll('.export-period .chip')].map((chip) => chip.innerText.trim()).join(), on: [...document.querySelectorAll('.export-period .chip[aria-pressed=true]')].map((chip) => chip.innerText.trim()).join(), dates: [...document.querySelectorAll('.export-period input[type=date]')].map((input) => input.value) })"
  const neisFirst = await evaluate(neisLook)
  const lastMonth = await evaluate("(() => { const now = new Date(), iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; return [iso(new Date(now.getFullYear(), now.getMonth() - 1, 1)), iso(new Date(now.getFullYear(), now.getMonth(), 0))] })()")
  if (neisReady) {   // 날짜 칸이 처음부터 보이지 않는 화면이면 누르지 않고 내려가, 아래 판정이 실패로 찍힌다
    await evaluate("[...document.querySelectorAll('.export-period .chip')].find((chip) => chip.innerText.trim() === '지난 달')?.click()")
    await waitFor(`document.querySelector('.export-period input[aria-label=시작]')?.value === '${lastMonth[0]}'`, 4000); await sleep(300)
  }
  const neisLast = await evaluate(neisLook)
  check("나이스 업로드 파일: 고르는 것은 '미업로드'(처음에 켜짐)와 기간 버튼 둘(지난 달, 이번 달, '직접' 없음), 늘 보이는 날짜 칸 둘. '지난 달'을 누르면 날짜 칸이 그 달의 첫날과 끝날이 되고 '미업로드'는 켜진 그대로",
    neisReady && neisFirst.names === "미업로드,지난 달,이번 달" && neisFirst.on.split(",")[0] === "미업로드" && neisFirst.dates.length === 2 && neisFirst.dates.every((value) => value !== "")
      && neisLast.on === "미업로드,지난 달" && neisLast.dates.join() === lastMonth.join(), { neisFirst, neisLast, lastMonth })

  // 그림검사 기록지 (F22-j): 다른 서류와 같은 모양이고(가운데 제목, 이름 칸이 있는 표의 줄) A4 한 장의 높이(여백 15mm를 뺀 267mm) 안이다.
  // 검사 기록지라 서명 줄은 두지 않는다(요구 사항 2026-11-15)
  const drawings = {}
  for (const kind of ["htp", "kfd"]) {
    await go(`${BASE}/forms/drawing/${kind}`); await waitFor("!!document.querySelector('.drawing-boxes')")
    const printButton = await evaluate(PRINT_BUTTONS(".drawing-form"))
    await printing(true)
    drawings[kind] = await evaluate(`(() => {
      const form = document.querySelector('.drawing-form'), t = getComputedStyle(form.querySelector('h2'))
      const probe = document.createElement('div'); probe.style.height = '267mm'; document.body.append(probe); const page = probe.getBoundingClientRect().height; probe.remove()
      return { title: t.fontSize + ' ' + t.textAlign, rows: ${SHOWN}('.drawing-boxes tr').length, signs: ${SHOWN}('.drawing-form .doc-signs').length,
        height: Math.round(form.getBoundingClientRect().height), page: Math.round(page), fits: form.getBoundingClientRect().height <= page, controls: ${CONTROLS}.length }
    })()`)
    drawings[kind].printButton = printButton
    await printing(false)
  }
  check("그림검사 기록지 인쇄: 가운데 제목, 적는 칸은 표의 줄(HTP 다섯, KFD 셋), 서명 줄 없음, A4 한 장 안, 버튼은 빠짐",
    drawings.htp.title === "24px center" && drawings.htp.rows === 5 && drawings.kfd.rows === 3 && drawings.htp.signs === 0 && drawings.kfd.signs === 0
    && drawings.htp.fits && drawings.kfd.fits && drawings.htp.controls + drawings.kfd.controls === 0, drawings)

  // 면담 검사지 (F23-b, F23-e): 검사 시작 화면에서 P4 Screener와 종이 실시를 고르면 '검사지 인쇄' 버튼이 보이고, 인쇄에는 그 검사지만 찍힌다.
  // 학생이 직접 답하는 검사지의 모양이다: 먼저 묻는 질문과 응답 칸 둘, 문항 네 줄과 덧붙여 적는 줄 둘(2-1, 4-1), 3번의 응답 칸 셋, 칸마다 표시하는 네모.
  // 음영과 위험 구분 표는 없다(회색 바탕은 이름 칸뿐이고 배경 설정과 상관없이 찍힌다). 표는 셋(학생과 실시일, 먼저 묻는 질문, 문항). 서명 줄은 없고 A4 한 장 안이다.
  // 문항 글은 모두 두 줄 안에서 끝나고 손으로 적는 줄은 높이 30mm가 넘는다(요구 사항 2026-11-16). 줄 수는 종이에 찍히는 폭으로 놓고 잰다.
  // 한 문항의 응답 칸들은 네모의 높이와 보기 이름이 끝나는 높이가 같다(사용자 리뷰 2026-11-16: 3번의 가운데 보기만 두 줄로 꺾여 높이가 어긋났다)
  await go(`${BASE}/assess`); await waitFor("document.querySelectorAll('.choice').length > 3")
  await evaluate("[...document.querySelectorAll('.choice')].find((el) => el.innerText.includes('P4 Screener'))?.querySelector('input').click()")
  await evaluate("[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('종이 실시'))?.querySelector('input').click()") // 화면 실시도 되는 검사다. 검사지 인쇄는 종이 실시를 골랐을 때 보인다
  const interviewReady = await waitFor("!!document.querySelector('.assess-sheet-print .interview-sheet')")
  const interviewScreen = await evaluate(`({ buttons: [...document.querySelectorAll('.assess-start button.assess-sheet')].filter((one) => !one.disabled && one.getBoundingClientRect().height > 0).map((one) => one.innerText.trim()),
    sheet: ${SHOWN}('.interview-sheet').length })`)
  await printing(true)
  await send("Emulation.setDeviceMetricsOverride", { width: 680, height: 1009, deviceScaleFactor: 1, mobile: false }) // A4에서 양쪽 여백 15mm를 뺀 180mm
  const interview = interviewReady ? await evaluate(`(() => {
    const sheet = document.querySelector('.interview-sheet')
    const probe = document.createElement('div'); probe.style.height = '267mm'; document.body.append(probe); const page = probe.getBoundingClientRect().height; probe.remove()
    const answers = (row) => [...row.querySelectorAll('.interview-sheet-answer')].map((cell) => cell.innerText.replace(/\\s+/g, ' ').trim())  // 두 줄로 적은 보기 이름은 한 줄로 이어서 견준다
    const spread = (list) => list.length === 0 ? 0 : Math.max(...list) - Math.min(...list)
    const bottom = (cell) => { const range = document.createRange(); range.selectNodeContents(cell); return range.getBoundingClientRect().bottom }
    return {
      title: sheet.querySelector('h2').innerText.trim(),
      gate: answers(sheet.querySelector('.interview-sheet-gate tr')).join(', '),
      rows: [...sheet.querySelectorAll('.interview-sheet-items tr')].map((row) => row.querySelector('th').innerText.trim() + ': ' + (answers(row).join(', ') || '적는 줄')).join(' / '),
      boxes: sheet.querySelectorAll('.interview-sheet-answer .form-box').length,
      level: [...sheet.querySelectorAll('.interview-sheet-gate tr, .interview-sheet-items tr')].every((row) =>
        spread([...row.querySelectorAll('.interview-sheet-answer .form-box')].map((box) => box.getBoundingClientRect().top)) < 1
        && spread([...row.querySelectorAll('.interview-sheet-answer')].map(bottom)) < 1),
      lines: Math.max(...[...sheet.querySelectorAll('.interview-sheet-text')].map((cell) => { const range = document.createRange(); range.selectNodeContents(cell)
        return new Set([...range.getClientRects()].filter((box) => box.width > 1).map((box) => Math.round(box.top))).size })),
      write: Math.round(Math.min(...[...sheet.querySelectorAll('.interview-sheet-write')].map((cell) => cell.getBoundingClientRect().height)) / page * 267),
      width: Math.round(sheet.getBoundingClientRect().width / page * 267),
      cells: [...new Set([...sheet.querySelectorAll('td, td *')].map((cell) => getComputedStyle(cell).backgroundColor))].join(' '),
      names: [...new Set([...sheet.querySelectorAll('th')].map((cell) => getComputedStyle(cell).backgroundColor + ' ' + getComputedStyle(cell).getPropertyValue('print-color-adjust')))].join(' '),
      tables: sheet.querySelectorAll('table').length,
      source: sheet.querySelector('.interview-sheet-source').innerText.includes('©Copyright 2010 Kurt Kroenke, MD.'),
      signs: sheet.querySelectorAll('.doc-closing').length, fits: sheet.getBoundingClientRect().height <= page,
      others: [...document.querySelectorAll('.assess-start > :not(.assess-sheet-print)')].filter((el) => el.getBoundingClientRect().height > 0).length
        + ${SHOWN}('.app-main :is(button, input, select, textarea)').length + ${SHOWN}('.app-header > :not(.server-status[data-status=demo])').length,
    }
  })()`) : null
  marks.interview = await browserMarks()
  await printing(false)
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false }) // 화면의 폭으로 되돌린다
  check("면담 검사지 인쇄: 검사 시작 화면의 'P4 Screener 검사지 인쇄' 버튼, 인쇄에는 검사지만, 먼저 묻는 질문과 문항 네 줄과 적는 줄 둘, 칸마다 네모, 한 줄의 네모와 보기 이름은 같은 높이, 문항 글은 두 줄 안, 적는 줄은 30mm 이상, 음영과 위험 구분 표 없음, 출처와 저작권 줄, 서명 줄 없이 A4 한 장",
    interview !== null && interviewScreen.buttons.join() === "P4 Screener 검사지 인쇄" && interviewScreen.sheet === 0
    && interview.title === "P4 Screener 검사지" && interview.gate === "아니요, 예"
    && interview.rows === "1: 아니요, 예 / 2: 아니요, 예 / 2-1: 적는 줄 / 3: 전혀 없다, 어느 정도 있다, 매우 높다 / 4: 아니요, 예 / 4-1: 적는 줄"
    && interview.width === 180 && interview.lines <= 2 && interview.write >= 30 && interview.level
    && interview.boxes === 11 && interview.cells === "rgba(0, 0, 0, 0)" && interview.names === "rgb(236, 236, 236) exact" && interview.tables === 3
    && interview.source && interview.signs === 0 && interview.fits && interview.others === 0,
    { screen: interviewScreen, interview })

  // 브라우저의 머리글과 바닥글 (F23-d): 인쇄 창의 '머리글과 바닥글'은 처음부터 켜져 있다. 켠 채로 찍어도 서류에 날짜, 제목, 주소, 쪽 번호가 붙지 않아야 한다
  check("인쇄 창의 '머리글과 바닥글'을 켜도 브라우저의 날짜, 제목, 주소, 쪽 번호가 찍히지 않음: 케이스, 검사 결과, 내보내기 서류 다섯, P4 Screener의 검사지(여백의 상자를 끄면 찍힘)",
    ["case", "result", "ledger", "record", "certificate", "results", "summary", "interview"].every((name) => marks[name]?.clean === true) && marks.control?.clean === false, marks)

  // '인쇄' 버튼 (F22-j, 요구 사항 2026-11-15): 인쇄되는 화면마다 늘 보이는 버튼이 있다. Ctrl+P를 모르는 사람도 인쇄할 수 있게.
  // 케이스와 학생 화면은 범위를 고르는 창을 여는 버튼, 검사 결과와 내보내기 서류와 기록지는 바로 인쇄 창을 여는 버튼이다
  const buttons = { case: onScreen.printButton, student: looseScreen.printButton, result: resultScreen.printButton,
    ...Object.fromEntries(Object.entries(docs).map(([tab, doc]) => [tab, doc.printButton])), htp: drawings.htp.printButton, kfd: drawings.kfd.printButton }
  check("인쇄되는 화면마다 보이는 '인쇄' 버튼: 케이스, 학생, 검사 결과(누르면 인쇄 창), 내보내기 서류 다섯, 그림검사 기록지",
    Object.values(buttons).every((n) => n === 1) && resultPrintCalls === 1, { buttons, resultPrintCalls })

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
