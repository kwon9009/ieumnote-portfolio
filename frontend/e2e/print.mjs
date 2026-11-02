// F4-4-b: 인쇄 자동 검사 — 인쇄 규칙이 index.css 끝의 @media print 한 곳에만 있는지(visibility 없음 · 그 밖의 @media는 모두 screen),
// 인쇄 모드(CDP Emulation.setEmulatedMedia — 종이에 찍지 않고 인쇄용 CSS만 켠다)로 케이스 · 결과 화면은 보이는 기록만 1단으로, 홈 · 학생 목록 · 월간 일정은 빈 종이로,
// 잠금 중엔 잠금 창만 나오는지 본다. 시연 데이터(seed)가 든 서버에서 — seed 바로 뒤(확인 안 한 위기 응답 알림이 있을 때). 2-1-07의 지운 일지 하나를 잠깐 되살려
// (일지 6건이어야 '이전 일지 N건 보기'가 생긴다) 보고 다시 지운다(접속기록엔 되살림 · 지움 두 줄이 남는다). 환경변수: BASE · EDGE · PROFILE · DEMO_PASSWORD (scenario.mjs와 같음)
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
// 인쇄에 남으면 안 되는 것: 버튼과 링크 버튼(버튼 종류 클래스 — 남기는 것은 '이전 일지 N건 보기'뿐) · 입력 양식 · 입력창 · 페이지 번호 · 선택 버튼 · 준비 중 · 지운 일지 · 헤더(시연 표시만 남는다)
const CONTROLS = `[...${SHOWN}('.app-main :is(button:not(.notes-more), .fill-button, .line-button, .link-button:not(.notes-more), form, input, textarea, .pager, .chip, .soon-item, .discarded-notes, li.note-discarded)'),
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
  check("로그인 → 홈", await waitFor("location.pathname === '/' && !!document.querySelector('.schedule-ahead')", 15000))  // 홈엔 표가 없다(결정 60) — 일정 칸의 '내일 N건' 줄이 뜨면 다 그려진 것

  const haru = (await api("GET", "/api/students")).body.find((row) => row.display_code === "2-1-07")
  const caseUrl = `${BASE}/cases/${haru.latest_case.id}`
  const caseReady = "!!document.querySelector('.case-side .history-title') && !!document.querySelector('.trend-chart') && !!document.querySelector('.note-list')"

  // 케이스 ①: 일지 6건 — 인쇄에 남는 일지 수 + '이전 일지 N건 보기'의 N = '상담일지 · N건'(빠진 일지가 있다는 표시가 남는다)
  const before = (await api("GET", `/api/cases/${haru.latest_case.id}`)).body
  const revived = before.notes.length <= 5 ? before.discarded_notes[0]?.id ?? null : null
  if (revived !== null) await api("POST", `/api/notes/${revived}/restore`)
  await go(caseUrl); await waitFor(caseReady)
  await printing(true)
  const more = await evaluate(`(() => { const h3 = [...document.querySelectorAll('.case-main h3, .case h3')].find((h) => h.textContent.startsWith('상담일지')); const btn = document.querySelector('.notes-more')
    return { total: Number(h3?.textContent.match(/(\\d+)건/)?.[1] ?? -1), printed: ${SHOWN}('.note-list:not(#discarded-notes) > li.note').length, rest: Number(btn?.textContent.match(/(\\d+)건/)?.[1] ?? -1), shown: ${SHOWN}('.notes-more').length } })()`)
  await printing(false)
  if (revived !== null) await api("DELETE", `/api/notes/${revived}`) // 되살린 일지를 다시 지운다 — seed 그대로
  check("케이스 인쇄(일지 6건): '이전 일지 N건 보기'가 남고 인쇄된 일지 + N = '상담일지 · N건'", more.total > 5 && more.shown === 1 && more.printed + more.rest === more.total, { revived, ...more })

  // 케이스 ②: 화면은 2단 → 인쇄는 1단. 지운 일지를 펼친 채로 — 기록(이름 줄 · 위험도 · 상태 표시줄 · 다음 일정 · 일지 · 검사 이력 · 그래프)은 남고 버튼 · 지운 일지는 빠진다
  await go(caseUrl); await waitFor(caseReady)
  await evaluate("document.querySelector('.discarded-notes > button')?.click()")
  const opened = await waitFor("!!document.getElementById('discarded-notes')", 5000)
  const screenGrid = await evaluate("getComputedStyle(document.querySelector('.case-columns')).display")
  await printing(true)
  const caseShown = await count([".case-head h2", ".risk-select", ".status-select", ".case-meta", ".case-next", ".note-list > li.note", "a.history-row", ".trend-chart svg"])
  const caseState = await evaluate(`({ grid: getComputedStyle(document.querySelector('.case-columns')).display, meta: document.querySelector('.case-meta').innerText.trim(),
    selects: [...document.querySelectorAll('.risk-select, .status-select')].map((s) => getComputedStyle(s).appearance) })`)
  const caseControls = await evaluate(CONTROLS)
  check(`케이스 인쇄: 1단(화면은 ${screenGrid === "grid" ? "2단" : screenGrid})`, screenGrid === "grid" && caseState.grid !== "grid", caseState.grid)
  check("케이스 인쇄: 이름 줄 · 위험도 · 상태 표시줄 · 다음 일정 · 일지 · 검사 이력 · 그래프가 남음", Object.values(caseShown).every((n) => n > 0), caseShown)
  check("케이스 인쇄(지운 일지 펼친 채): 버튼 · 링크 버튼 · 입력 양식 · 선택 버튼 · 준비 중 · 지운 일지 · 헤더가 빠짐", opened && caseControls.length === 0, { opened, caseControls })
  check("케이스 인쇄: 선택 상자는 고른 글자만 · 상태 표시줄 끝에 ' · '가 남지 않음", caseState.selects.length > 0 && caseState.selects.every((a) => a === "none") && !caseState.meta.endsWith("·"), caseState)
  await printing(false)

  // 헤더 '관리' 창(F5-2b)을 연 채 인쇄해도 창이 종이에 남지 않는다 — 헤더 묶음 안에 있어 헤더와 함께 빠진다
  await evaluate("document.querySelector('.manage-button')?.click()")
  const manageOpen = await waitFor("!!document.querySelector('.manage-panel')", 5000)
  await printing(true)
  const manageShown = await evaluate(`${SHOWN}('.manage-panel, .manage-panel button').length`)
  check("관리 창을 연 채 케이스 인쇄: 창 · 그 안 버튼이 남지 않음", manageOpen && manageShown === 0, { manageOpen, manageShown })
  await printing(false)
  await evaluate("document.querySelector('.manage-button')?.click()")

  // 결과 화면(위기 응답 실시): '위기 응답' 표시 · 알림 카드 · 문항 · '진단이 아닙니다'가 남고 '확인하기' · '← 돌아가기'는 빠진다 — 미확인 카드는 '미확인' 글자가 말한다
  const runs = (await api("GET", `/api/students/${haru.id}/runs`)).body.runs
  const crisisRun = runs.find((run) => run.alert_level === "crisis")
  await go(`${BASE}/runs/${crisisRun.id}`); await waitFor("!!document.querySelector('.result-flag') && !!document.querySelector('.result-items')")
  await printing(true)
  const resultShown = await count([".result-flag", ".result-alerts li", ".result-item", ".result-foot"])
  const acks = await evaluate("[...document.querySelectorAll('.result-alert-ack')].map((ack) => ack.innerText.trim())")
  const resultControls = await evaluate(CONTROLS)
  check("결과 인쇄: '위기 응답' 표시 · 알림 카드 · 문항 · 맨 아래 안내 글이 남고 버튼은 빠짐, 미확인 카드엔 '미확인' 글자", Object.values(resultShown).every((n) => n > 0) && resultControls.length === 0
    && acks.some((ack) => ack === "미확인") && acks.every((ack) => ack === "미확인" || ack.includes("확인 ·")), { resultShown, acks, resultControls })
  await printing(false)

  // 홈 · 학생 목록 · 월간 일정: 빈 종이 — 학생 이름 · 위험도 명단이 종이로 남지 않게(화면이 다 뜬 뒤, 본문이 하나도 보이지 않는다)
  const blank = {}
  for (const [path, ready] of [["/", ".schedule-ahead"], ["/students", ".student-table"], ["/schedule", ".calendar-cell"]]) {
    await go(`${BASE}${path}`)
    if (!(await waitFor(`!!document.querySelector(${JSON.stringify(ready)})`))) { blank[path] = "안 뜸"; continue }
    await printing(true)
    blank[path] = await evaluate(`${SHOWN}('.app-main *').length`)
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
