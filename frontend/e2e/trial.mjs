// 체험판 (src/trial.ts, backend/vercel_app.py): 포트폴리오를 보는 사람이 비밀번호 없이 들어와 써 보는 길을 사람처럼 눌러 본다. 기준에 못 미치면 종료 코드 1.
//  1. 첫 화면: 주소를 열면 이메일과 비밀번호 칸 대신 '체험하기' 버튼이 있고, 누르면 홈이 열린다
//  2. 모두가 같은 계정으로 들어오므로 비밀번호와 PIN을 바꾸는 칸이 없고, 주소로 직접 보내도 서버가 받지 않는다
//  3. 잠금: 버튼으로 풀고, 쓰던 글이 그대로 남아 있다
//  4. 검사 모드: 화면으로 실시하는 검사를 비밀번호 없이 끝낼 수 있다(방문자는 비밀번호를 모른다)
// 체험판으로 빌드한 화면과 체험판 서버가 있어야 한다. 켜는 법:
//   frontend에서 npm run build:trial, backend에서 FRONTEND_DIST=../frontend/dist uvicorn vercel_app:app --port 8100 (JWT_SECRET은 .env의 것을 쓴다)
// 환경변수: BASE(기본 http://localhost:8100), EDGE, PROFILE
import { spawn } from "node:child_process"
import { rmSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9382, BASE = process.env.BASE || "http://localhost:8100"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/trial") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const STUDENT = "류한결 3-3-21"
const DRAFT = "체험판 점검: 잠가도 남아 있어야 하는 글"
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0; const pending = new Map(), errors = []
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${JSON.stringify(detail)}`}`) }
const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
const byText = (selector, text) => `[...document.querySelectorAll(${JSON.stringify(selector)})].find((el) => el.innerText.trim() === ${JSON.stringify(text)})`

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true })
    if (m.method === "Runtime.exceptionThrown") errors.push(JSON.stringify(m.params.exceptionDetails).slice(0, 200))
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })

  // 1. 첫 화면
  await go("/"); await waitFor("!!document.querySelector('.trial-door button')")
  const door = await evaluate(`({ path: location.pathname, title: document.querySelector('.trial-intro h2')?.innerText ?? null, button: document.querySelector('.trial-door button')?.innerText.trim() ?? null, inputs: document.querySelectorAll('input').length })`)
  check("주소를 열면 체험판의 첫 화면이 뜬다: '체험하기' 버튼이 있고 이메일과 비밀번호 칸은 없다", door.path === "/login" && door.title === "체험판" && door.button === "체험하기" && door.inputs === 0, door)
  await press("document.querySelector('.trial-door button')", "체험하기")
  const home = await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')", 40000) // 꺼져 있던 서버가 켜질 때까지
  const inside = await evaluate(`({ sign: document.querySelector('.server-status')?.innerText.trim() ?? null, path: location.pathname })`)
  check("버튼을 누르면 홈이 열리고, 헤더에 '체험판' 표시가 있다", home && inside.sign === "체험판", inside)
  if (!home) throw new Error("홈이 열리지 않아 여기서 멈춥니다")

  // 2. 모두가 함께 쓰는 계정
  await go("/me"); await waitFor("!!document.querySelector('.settings-block')")
  const mine = await evaluate(`({ blocks: [...document.querySelectorAll('.settings-block h3')].map((el) => el.innerText.trim()), passwords: document.querySelectorAll('input[type=password]').length })`)
  check("'내 정보'에 비밀번호와 잠금 PIN 칸이 없다", mine.blocks.length > 0 && mine.passwords === 0 && !mine.blocks.some((name) => /비밀번호|PIN/.test(name)), mine)
  const refused = await evaluate(`fetch('/api/counselors/me/password', { method: 'PUT', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }, body: JSON.stringify({ current: 'x', password: 'another-pass-1' }) }).then(async (r) => ({ status: r.status, detail: (await r.json()).detail }))`)
  check("주소로 직접 비밀번호를 바꾸려 해도 서버가 받지 않는다", refused.status === 403 && refused.detail === "체험판에서는 할 수 없는 작업입니다.", refused)

  // 3. 잠금
  await go("/"); await waitFor("!!document.querySelector('.memo-form input')")
  await fill(".memo-form input", DRAFT)
  await press("document.querySelector('[data-nav=lock]')", "잠금"); await waitFor("!!document.querySelector('.relogin .trial-door button')")
  const locked = await evaluate(`({ title: document.querySelector('#relogin-title')?.innerText ?? null, button: document.querySelector('.relogin .trial-door button')?.innerText.trim() ?? null, passwords: document.querySelectorAll('.relogin input').length, token: localStorage.getItem('ieumnote.token') })`)
  await press("document.querySelector('.relogin .trial-door button')", "잠금 해제"); await waitFor("!document.querySelector('.relogin')")
  const reopened = await evaluate(`({ open: !document.querySelector('.relogin'), draft: document.querySelector('.memo-form input')?.value ?? null, token: localStorage.getItem('ieumnote.token') !== null })`)
  check("잠그면 토큰이 지워지고, 비밀번호 없이 '잠금 해제' 버튼으로 풀면 쓰던 글이 그대로 있다", locked.title === "잠겼습니다" && locked.button === "잠금 해제" && locked.passwords === 0 && locked.token === null && reopened.open && reopened.draft === DRAFT && reopened.token, { locked, reopened })

  // 4. 검사 모드
  await go("/assess"); await waitFor("!!document.querySelector('.assess-start .student-search')")
  await fill(".assess-start .student-search", STUDENT.split(" ")[0]); await waitFor(`!!${byText(".student-pick-list .choice-name", STUDENT)}`)
  await press(byText(".student-pick-list .choice-name", STUDENT), "학생 고르기"); await waitFor("!!document.querySelector('.picked-student')")
  await press(`${byText(".assess-start-columns .choice-name", "GAD-7")}?.closest('.choice').querySelector('input')`, "GAD-7")
  await press("[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('화면 실시'))?.querySelector('input')", "화면 실시")
  await press("document.querySelector('.assess-start button[type=submit]')", "검사 시작")
  if (!(await waitFor("location.pathname.endsWith('/take') && !!document.querySelector('.take-nav .take-primary')"))) throw new Error("학생 검사 화면이 열리지 않음")
  await press("document.querySelector('.take-exit')", "종료는 선생님만"); await waitFor("!document.querySelector('.take-exit') && !!document.querySelector('.take-nav .take-primary')")
  const confirm = await evaluate(`({ passwords: document.querySelectorAll('.take-password').length, button: document.querySelector('.take-nav .take-primary')?.innerText.trim() ?? null })`)
  await press("document.querySelector('.take-nav .take-primary')", "확인")
  const ended = await waitFor("!!document.querySelector('.take-ended')")
  check("화면으로 실시하는 검사를 비밀번호 없이 '확인'만 눌러 끝낼 수 있다", confirm.passwords === 0 && confirm.button === "확인" && ended, { confirm, ended })
  await press(byText(".take-ended .link-button", "학생 목록으로"), "학생 목록으로")
  check("검사 모드를 끝내면 상담사 화면으로 돌아가고, 화면 오류가 없다", (await waitFor("location.pathname === '/students' && document.querySelectorAll('.student-table tbody tr').length > 10")) && errors.length === 0, errors.slice(0, 3))
  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally { try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ } process.exit(process.exitCode ?? 0) }
