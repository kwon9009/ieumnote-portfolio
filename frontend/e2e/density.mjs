// F4 화면 밀도 측정 — 전교생 규모(seed --bulk 600)에서 홈 · 학생 목록이 한 화면에 얼마나 들어오나를 숫자로 (F4-1).
// 빌드본에서만 잰다(npm run build → npx vite preview, 4173): 개발 서버는 StrictMode라 요청 · 그리기가 두 번 돌고 압축 전 코드라 숫자가 흔들린다.
// 화면 크기 셋마다 홈과 학생 목록을 열어 한 줄씩 JSON으로 찍는다. 손질 전후를 각각 그날 seed --bulk 600으로 채운 DB로 재서 DEV_FLOW의 F4 기록에 표로 남긴다(seed의 일정 · 검사 날짜는 그날 기준).
import { spawn } from "node:child_process"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9362, BASE = process.env.BASE || "http://localhost:4173", PROFILE = resolve(process.env.PROFILE || "e2e/profiles/" + (process.env.PROFILE_NAME || "density")) // 절대 경로로 — 상대 경로를 주면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const LABEL = process.env.LABEL || "" // 결과 줄에 붙일 이름 — 예: LABEL=before
const SIZES = [[1280, 900], [1366, 650], [1920, 960]] // 노트북 · 작은 노트북의 브라우저 안 높이 · 모니터
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((resolve) => { const n = ++id; pending.set(n, resolve); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })); })()`) }
async function waitFor(expr, ms = 15000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(url) { await send("Page.navigate", { url }); await sleep(250); await waitFor("document.readyState === 'complete'") }
const byText = (selector, text) => `[...document.querySelectorAll(${JSON.stringify(selector)})].find((el) => el.textContent.trim() === ${JSON.stringify(text)})`

// 홈: 담당 학생 쪽 수(측정용 DB인지) · 페이지 높이 · 표 줄 수와 첫 화면(학생 상자가 생기면 그 안)에 다 보이는 줄 · 줄 높이 · '오늘' · '내일 N건' · 메모 칸 · 알림 내역의 위치 ·
// 표 위 띠의 아래 끝 · 줄 수(F4-3) · 대시보드 응답
const HOME = `(() => {
  const vh = innerHeight, at = (el) => el ? Math.round(el.getBoundingClientRect().top + scrollY) : -1
  const rows = [...document.querySelectorAll('.dash-main .student-table tbody tr')]
  const box = document.querySelector('.dash-scroll') // 안쪽 스크롤 학생 상자가 생기면 그 안 — 지금은 없다(F4-2는 상자 대신 쪽 나누기, 결정 33)
  const lo = box ? Math.max(0, box.getBoundingClientRect().top) : 0, hi = box ? Math.min(vh, box.getBoundingClientRect().bottom) : vh
  const api = performance.getEntriesByType('resource').find((e) => new URL(e.name).pathname === '/api/dashboard')
  const pager = [...document.querySelectorAll('nav[aria-label="담당 학생 쪽"] button')] // 마지막 쪽 번호 = 끝에서 둘째 단추('다음' 앞)
  return { pages: Number(pager.at(-2)?.textContent ?? -1), page: document.documentElement.scrollHeight, vh, rows: rows.length,
    inView: rows.filter((r) => { const b = r.getBoundingClientRect(); return b.height > 0 && b.top >= lo && b.bottom <= hi }).length, // 접어 숨긴 줄(크기 0)은 빼고
    rowH: Math.round(rows[0]?.getBoundingClientRect().height ?? 0),
    todayTop: at(${byText(".schedule-day", "오늘")}), aheadTop: at(document.querySelector('.schedule-ahead')),
    memoTop: at(document.querySelector('.memo-form')), alertsTop: at(document.getElementById('alert-list-heading')),
    bandBottom: (() => { const band = document.querySelector('.risk-counts'); return band ? Math.round(band.getBoundingClientRect().bottom + scrollY) : -1 })(),
    bandLines: new Set([...document.querySelectorAll('.risk-counts > span')].map((span) => span.offsetTop)).size,
    apiMs: Math.round(api?.duration ?? -1), apiKB: Math.round((api?.decodedBodySize ?? 0) / 1024) }
})()`

// 학생 목록: 페이지 높이 · 담당 표 줄 수와 첫 화면에 다 보이는 줄 · 표 아래 명단 줄(F4-2-b부터 찾을 때만 — 기본 화면은 0) · 세 응답(담당 · 전교생 · 담당 없는 학생 수)
const STUDENTS = `(() => {
  const vh = innerHeight
  const rows = [...document.querySelectorAll('.students .student-table tbody tr')]
  const api = (path) => performance.getEntriesByType('resource').find((e) => new URL(e.name).pathname === path)
  const mine = api('/api/students'), roster = api('/api/students/roster'), counts = api('/api/students/unassigned/counts')
  return { page: document.documentElement.scrollHeight, vh, rows: rows.length,
    inView: rows.filter((r) => { const b = r.getBoundingClientRect(); return b.height > 0 && b.top >= 0 && b.bottom <= vh }).length, rowH: Math.round(rows[0]?.getBoundingClientRect().height ?? 0),
    others: document.querySelectorAll('.roster-list li').length,
    apiMs: Math.round(mine?.duration ?? -1), apiKB: Math.round((mine?.decodedBodySize ?? 0) / 1024),
    rosterMs: Math.round(roster?.duration ?? -1), rosterKB: Math.round((roster?.decodedBodySize ?? 0) / 1024),
    countsMs: Math.round(counts?.duration ?? -1) }
})()`

// 입력 칸에 값을 차례로 넣고, 넣을 때마다 화면이 다시 그려질 때까지(다음 할 일 차례가 올 때까지) 걸린 시간의 평균 ms.
// 학생 수백 명을 다시 그리는 칸(일정의 학생 고르기 · 학생 찾기)이 글자마다 느려지는지 본다
const typing = (selector, values) => `(async () => {
  const el = document.querySelector(${JSON.stringify(selector)})
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
  const next = () => new Promise((r) => { const c = new MessageChannel(); c.port1.onmessage = () => r(); c.port2.postMessage(0) })
  const times = []
  for (const value of ${JSON.stringify(values)}) {
    const t0 = performance.now()
    set.call(el, value)
    el.dispatchEvent(new Event('input', { bubbles: true }))
    await next()
    times.push(performance.now() - t0)
  }
  return Math.round(times.reduce((a, b) => a + b, 0) / times.length * 10) / 10
})()`
const median3 = async (expr) => { const times = []; for (let i = 0; i < 3; i++) times.push(await evaluate(expr)); return times.sort((a, b) => a - b)[1] } // 시간 값은 실행마다 흔들린다 — 세 번 재서 가운데 값
const NOTE_VALUES = ["측", "측정", "측정 ", "측정 메", "측정 메모", "측정 메", "측정 ", "측정", "측", ""] // 홈 '일정 추가'의 메모 칸
const SEARCH_VALUES = ["2", "", "김", "", "1-3", "", "3", "", "이", ""] // 학생 목록의 찾기 칸

// 목표(F4 설계 · 검토, bulk 600 · 손질 뒤) — 맞았는지만 보여 준다(종료 코드와 무관). 손질 전에는 대부분 아니다
const GOALS = [
  ["1280x900", "home", "페이지 ≤ 화면 + 80", (m) => m.page <= m.vh + 80],
  ["1280x900", "home", "메모 칸이 첫 화면", (m) => m.memoTop >= 0 && m.memoTop < m.vh],
  ["1280x900", "home", "'내일 N건'이 첫 화면", (m) => m.aheadTop >= 0 && m.aheadTop < m.vh],
  ["1366x650", "home", "첫 화면 학생 7줄 이상", (m) => m.inView >= 7],
  ["1366x650", "home", "'오늘'이 첫 화면", (m) => m.todayTop >= 0 && m.todayTop < m.vh],
  ["1366x650", "home", "메모 칸까지 한 번 내려 닿음", (m) => m.memoTop >= 0 && m.memoTop < 2 * m.vh],
  ["1280x900", "home", "표 위 띠가 첫 화면 · 한 줄 (F4-3)", (m) => m.bandBottom >= 0 && m.bandBottom < m.vh && m.bandLines === 1],
  ["1366x650", "home", "표 위 띠가 첫 화면 (F4-3)", (m) => m.bandBottom >= 0 && m.bandBottom < m.vh],
]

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
  await go(`${BASE}/login`)
  if (await evaluate(`!!document.querySelector(${JSON.stringify('script[src="/@vite/client"]')})`)) {
    throw new Error("개발 서버(npm run dev)에서는 재지 않습니다 — npm run build 뒤 npx vite preview 를 켜고 BASE=http://localhost:4173")
  }
  await waitFor("!!document.querySelector('input[type=email]')"); await sleep(300)
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await evaluate("document.querySelector('button[type=submit]').click()")
  if (!(await waitFor("location.pathname === '/'"))) throw new Error("로그인 실패")

  const results = []
  for (const [width, height] of SIZES) {
    const size = `${width}x${height}`
    await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false })
    await go(`${BASE}/`)
    if (!(await waitFor("document.querySelectorAll('.dash-main .student-table tbody tr').length > 0"))) throw new Error("홈 학생 표가 뜨지 않음")
    await sleep(400) // 글꼴 · 늦게 오는 줄이 자리를 잡게
    const home = { label: LABEL, size, screen: "home", ...(await evaluate(HOME)) }
    if (home.pages < 10) throw new Error(`담당 학생 ${home.pages}쪽 — seed --bulk 600 DB의 서버가 맞나요? (8000에 개발 서버가 떠 있으면 그 DB를 잰다)`)
    await evaluate(`${byText("button", "일정 추가")}?.click()`)
    if (!(await waitFor("!!document.querySelector('.schedule-note-input')"))) throw new Error("'일정 추가' 칸이 열리지 않음")
    home.noteTypingMs = await median3(typing(".schedule-note-input", NOTE_VALUES))
    results.push(home); console.log(JSON.stringify(home))

    await go(`${BASE}/students`)
    if (!(await waitFor("document.querySelectorAll('.students .student-table tbody tr').length > 0"))) throw new Error("학생 목록 표가 뜨지 않음")
    await sleep(400)
    const students = { label: LABEL, size, screen: "students", ...(await evaluate(STUDENTS)) }
    students.searchMs = await median3(typing(".student-search", SEARCH_VALUES))
    results.push(students); console.log(JSON.stringify(students))
  }
  console.log("\n목표 (손질 뒤 기준 — 지금 값)")
  for (const [size, screen, goal, ok] of GOALS) {
    const m = results.find((r) => r.size === size && r.screen === screen)
    console.log(`  ${ok(m) ? "○" : "×"} ${size} ${screen} · ${goal}`)
  }
} catch (err) {
  console.error(err)
  process.exitCode = 1
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? 0) }
