// 4-2-d: walk every counselor screen + the student test screens, dump the visible text and take screenshots.
import { spawn } from "node:child_process"
import { writeFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9356, BASE = process.env.BASE || "http://localhost:5173", PROFILE = resolve(process.env.PROFILE || "e2e/profiles/" + (process.env.PROFILE_NAME || "default")), OUT = process.env.OUT || "e2e/out" // 절대 경로로 — 상대 경로를 주면 Edge가 뜨자마자 꺼진다
const WIDTH = Number(process.env.WIDTH || 1280) // 화면 폭 — PC 1280, 태블릿 820 · 1024 (결정 63)
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호 — 시연 서버는 DEMO_PASSWORD=… 로
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((resolve) => { const n = ++id; pending.set(n, resolve); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })); })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(url) { await send("Page.navigate", { url }); await sleep(250); await waitFor("document.readyState === 'complete'") }
async function shot(name, width = WIDTH, height = 900) { await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false }); await sleep(450); const s = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(`${OUT}/${name}`, Buffer.from(s.result.data, "base64")) }
const text = () => evaluate("document.querySelector('main')?.innerText.replace(/\\n{2,}/g, '\\n').trim() || document.body.innerText.trim()")
const authed = (path, init = "{}") => `fetch(${JSON.stringify(path)}, Object.assign(${init}, { headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }))`
const api = (path, init = "{}") => `${authed(path, init)}.then((r) => r.json())`
const dump = (label, t) => { console.log(`\n##### ${label}\n${t}`) }
try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다 — EDGE(${EDGE}) · PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") { console.log("  [dialog]", m.params.type, "|", m.params.message); send("Page.handleJavaScriptDialog", { accept: false }) }
    if (m.method === "Runtime.exceptionThrown") console.log("  [page exception]", JSON.stringify(m.params.exceptionDetails).slice(0, 300))
    if (m.method === "Runtime.consoleAPICalled" && (m.params.type === "error" || m.params.type === "warning")) console.log("  [console]", JSON.stringify(m.params.args).slice(0, 300))
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: 900, deviceScaleFactor: 1, mobile: false })
  await go(`${BASE}/login`); await waitFor("!!document.querySelector('input[type=email]')"); await sleep(400)
  dump("login", await evaluate("document.body.innerText.trim()"))
  await shot("42d-login.png", WIDTH, 700)
  for (let attempt = 1; attempt <= 2; attempt++) {
    await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
    await evaluate("document.querySelector('button[type=submit]').click()")
    if (await waitFor("location.pathname === '/' || location.pathname === '/students'", 6000)) break
    if (attempt === 2) throw new Error("login failed twice")
    await go(`${BASE}/login`); await waitFor("!!document.querySelector('input[type=email]')"); await sleep(400)
  }
  await waitFor("!!document.querySelector('.dash-columns')")
  dump("home (header + dashboard)", await evaluate("document.body.innerText.replace(/\\n{2,}/g, '\\n').trim()"))
  await shot("42d-home.png", WIDTH, 1000)
  await evaluate("document.querySelector('.alerts-button')?.click()"); await waitFor("!!document.querySelector('.alerts-panel .alert-item, .alerts-panel .muted')"); await shot("42d-home-alerts.png", WIDTH, 1000); await evaluate("document.querySelector('.alerts-panel .modal-close')?.click()")

  await go(`${BASE}/students`); await waitFor("!!document.querySelector('.student-table')")
  dump("students", await text()); await shot("42d-students.png", WIDTH, 600)

  await go(`${BASE}/schedule`); await waitFor("!!document.querySelector('.calendar-grid')")
  dump("schedule (4-11)", await text()); await shot("411-schedule.png", WIDTH, 900)

  await go(`${BASE}/students/new`); await waitFor("!!document.querySelector('form.register-one')")
  dump("student register (4-9-c)", await text()); await shot("49c-register.png", WIDTH, 760)

  const a07 = await evaluate(`${api("/api/students")}.then((rows) => rows.find((r) => r.display_code === '2-1-07'))`)
  const c11 = await evaluate(`${api("/api/students")}.then((rows) => rows.find((r) => r.latest_case === null))`)
  await go(`${BASE}/students`); await waitFor("!!document.querySelector('.student-table')") // 등록 화면(위)에서 학생 목록으로 돌아와서 — 등록 화면엔 학생 표가 없다 (F4-3에서 고침)
  await evaluate("[...document.querySelectorAll('.student-table tbody tr')].find((row) => row.querySelector('.code')?.textContent === '2-1-07').querySelector('.student-name a').click()") // 이름 칸의 링크. 자리(2-1-07)는 따로 있는 칸이다 (F18-g, F22-c에서 맞춤)
  await waitFor("/^\\/cases\\/\\d+$/.test(location.pathname) && !!document.querySelector('.note-list, .note-form')")
  await waitFor("!!document.querySelector('.history') && !!document.querySelector('.case-next')") // 다음 일정 · 검사 이력은 케이스를 받은 뒤 따로 받는다 — 둘 다 온 뒤에 글을 받는다 (F4-3 검토)
  dump("case", await text()); await shot("42d-case.png", WIDTH, 1100)
  await evaluate("[...document.querySelectorAll('.notes-head button')].find((b) => b.textContent.trim() === '상담일지 추가')?.click()"); await waitFor("!!document.querySelector('.modal form.log-form')"); await shot("42d-case-log.png", WIDTH, 1000)
  await evaluate("document.querySelector('.nav-toggle').click()"); await sleep(200); await shot("42d-case-nav-closed.png", WIDTH, 1000); await evaluate("document.querySelector('.nav-toggle').click()")
  if (c11) { await go(`${BASE}/students/${c11.id}`); await waitFor("!!document.querySelector('.history')"); dump("student (no case)", await text()); await shot("42d-student.png", WIDTH, 500) }

  await go(`${BASE}/assess?student=${a07.id}`); await waitFor("!!document.querySelector('.picked-student')")
  await evaluate("[...document.querySelectorAll('.assess-start-columns fieldset')[0].querySelectorAll('.choice')].find((row) => row.querySelector('.choice-name').textContent === 'PHQ-A').click()")
  dump("start (B default)", await text()); await shot("42d-start-b.png", WIDTH, 760)
  await evaluate("[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('종이 실시')).click()")
  await waitFor("!!document.querySelector('.assess-start-date input')")
  dump("start (A)", await text()); await shot("42d-start-a.png", WIDTH, 760)
  await evaluate("document.querySelector('.assess-start button[type=submit]').click()")
  await waitFor("/^\\/runs\\/\\d+\\/paper$/.test(location.pathname) && !!document.querySelector('.paper-row[role=radiogroup]')")
  const paperRun = Number((await evaluate("location.pathname")).split("/")[2])
  dump("paper entry", await text()); await shot("42d-paper.png", WIDTH, 800)
  // delete it (dialog is dismissed by the handler → nothing happens); then really delete via API to keep the demo DB clean
  await evaluate(`${authed(`/api/runs/${paperRun}`, "{ method: 'DELETE' }")}.then((r) => r.status)`)

  // finished paper run from seed (2-2-05 GAD-7) and a crisis run (2-1-07 today's PHQ-A)
  const runs = await evaluate(`${api(`/api/students/${a07.id}/runs`)}.then((b) => b.runs.map((r) => ({ id: r.id, done: r.finished_at !== null, mode: r.mode, level: r.alert_level })))`)
  const crisis = runs.find((r) => r.done && r.level === "crisis")
  await go(`${BASE}/runs/${crisis.id}`); await waitFor("!!document.querySelector('.result-items')")
  dump("result (crisis, onscreen)", await text()); await shot("42d-result.png", WIDTH, 900)
  const b05 = await evaluate(`${api("/api/students")}.then((rows) => rows.find((r) => r.display_code === '2-2-05'))`)
  const paperDone = await evaluate(`${api(`/api/students/${b05.id}/runs`)}.then((b) => b.runs.find((r) => r.mode === 'paper' && r.finished_at !== null))`)
  await go(`${BASE}/runs/${paperDone.id}`); await waitFor("!!document.querySelector('.result-items')")
  dump("result (paper, head only)", await evaluate("document.querySelector('.result-head').innerText.replace(/\\n+/g, ' | ')"))

  // student test screens: start an onscreen run via API, open the take page (test mode), intro → item → exit → ended
  const take = await evaluate(`${api("/api/runs", `{ method: 'POST', body: JSON.stringify({ student_id: ${a07.id}, assessment_id: 'gad_7', mode: 'onscreen' }) }`)}.then((b) => b.id)`)
  await go(`${BASE}/runs/${take}/take`); await waitFor("!!document.querySelector('.take-card')")
  dump("take: intro", await evaluate("document.body.innerText.replace(/\\n{2,}/g, '\\n').trim()")); await shot("42d-take-intro.png", WIDTH, 760)
  await evaluate("[...document.querySelectorAll('button')].find((b) => b.textContent.trim() === '시작할게요').click()")
  await waitFor("!!document.querySelector('.take-options')")
  dump("take: item", await evaluate("document.body.innerText.replace(/\\n{2,}/g, '\\n').trim()")); await shot("42d-take-item.png", WIDTH, 760)
  await evaluate("document.querySelector('.take-exit').click()")
  await waitFor("!!document.querySelector('.take-password')")
  dump("take: counselor exit", await evaluate("document.body.innerText.replace(/\\n{2,}/g, '\\n').trim()")); await shot("42d-take-exit.png", WIDTH, 700)
  await fill(".take-password", PASSWORD)
  await evaluate("document.querySelector('.take-password').closest('form').requestSubmit()")
  await waitFor("!!document.querySelector('.take-ended')")
  dump("take: ended", await evaluate("document.body.innerText.replace(/\\n{2,}/g, '\\n').trim()")); await shot("42d-take-ended.png", WIDTH, 500)
  await evaluate(`${authed(`/api/runs/${take}`, "{ method: 'DELETE' }")}.then((r) => r.status)`)
} catch (err) {
  console.error(err)
  process.exitCode = 1 // 실패하면 종료 코드 1 — CI · 사람이 알아채게
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? 0) }
