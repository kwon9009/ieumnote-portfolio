// 화면을 그리지 못할 때의 안내 (F23-j): 서버가 뜻밖의 모양으로 답해 화면이 그리다 죽어도, 화면 전체가 비지 않고 그 자리에 안내가 나오는지 본다. 기준에 못 미치면 종료 코드 1.
// 서버는 건드리지 않는다. 브라우저 안에서 주소 하나의 응답만 바꿔치기해(문서가 열릴 때 심는 스크립트로 fetch를 감싼다) F23-h 같은 고장을 흉내 낸다.
//  1. 상담사 화면: 학생 목록의 응답이 목록이 아닐 때. 그 화면의 자리에만 안내가 나오고 사이드바는 그대로다. 다른 메뉴로 옮기면 걷히고, '다시 불러오기'로 다시 열린다
//  2. 상담사 PC의 화면 실시: 문항의 응답에 보기가 없을 때. 학생용 안내가 나오고 '종료는 선생님만'으로 상담사 화면에 돌아올 수 있다
//  3. 학생 기기(다른 기기에서 실시): 같은 안내가 '종료는 선생님만' 없이 나오고, '다시 열기'로 검사가 이어진다
// 실시 둘을 만들었다가 지운다(답을 저장하지 않는다). 이 PC의 개발 서버에서만 돌린다.
import { spawn } from "node:child_process"
import { rmSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9374, BASE = process.env.BASE || "http://localhost:5173"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/trouble") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const STUDENT = "류한결 3-3-21" // take.mjs, remote.mjs와 같은 학생
const TROUBLE = "화면에 문제가 생겼어요. / 선생님께 알려 주세요. 다시 열면 하던 곳부터 이어져요. / 다시 열기" // 학생용 안내의 글
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") { console.log("이 PC의 개발 서버에서만 돌립니다(실시를 만들었다가 지웁니다). BASE:", BASE); process.exit(1) } // heavy.mjs와 같은 규칙
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0; const pending = new Map(), made = [] // made: 만들어 둔 실시. 끝에 지운다
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`) }
const byText = (selector, text) => `[...document.querySelectorAll(${JSON.stringify(selector)})].find((el) => el.innerText.trim() === ${JSON.stringify(text)})`
const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
const lines = (selector) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); return el ? el.innerText.split(String.fromCharCode(10)).map((s) => s.trim()).filter(Boolean).join(' / ') : null })()`)
const api = (method, path, body) => evaluate(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }${body ? `, body: ${JSON.stringify(JSON.stringify(body))}` : ""} }).then((r) => r.status === 204 ? null : r.json())`)
const PRIMARY = "document.querySelector('.take-nav .take-primary')" // 학생 화면의 '시작할게요', '다음', '확인', '다시 열기'
const troubled = "(document.querySelector('.take-body')?.innerText ?? '').includes('문제가 생겼어요')"

// 주소가 pattern에 맞는 조회(GET)의 응답을 body로 바꿔치기한다. 문서가 열릴 때마다 심기므로 새로 불러와도 유지된다. 돌려주는 값을 restore에 주면 걷힌다(그 뒤에 여는 문서부터)
const wrong = async (pattern, body) => (await send("Page.addScriptToEvaluateOnNewDocument", { source: `(() => { const real = window.fetch, pattern = new RegExp(${JSON.stringify(pattern)})
  window.fetch = (input, init) => { const url = typeof input === 'string' ? input : input.url
    return pattern.test(url) && (init?.method ?? 'GET') === 'GET' ? Promise.resolve(new Response(${JSON.stringify(JSON.stringify(body))}, { status: 200, headers: { 'Content-Type': 'application/json' } })) : real(input, init) } })()` })).result.identifier
const restore = (identifier) => send("Page.removeScriptToEvaluateOnNewDocument", { identifier })

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true })
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
  await go("/login"); await waitFor("!!document.querySelector('input[type=email]')")
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await press("document.querySelector('button[type=submit]')", "로그인")
  if (!(await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')"))) throw new Error("로그인 뒤 홈이 안 열림")
  const student = (await api("GET", "/api/students")).find((one) => `${one.name} ${one.display_code}` === STUDENT)
  if (!student) throw new Error(`seed의 학생이 없음: ${STUDENT}`)
  // 화면 실시를 하나 만들고 그 문항의 응답을 받아 둔다. 보기를 뺀 것이 '뜻밖의 응답'이다(문항 화면이 보기를 그리다 죽는다)
  const start = async () => { const run = await api("POST", "/api/runs", { student_id: student.id, assessment_id: "gad_7", mode: "onscreen" }); made.push(run.id); return { id: run.id, broken: { ...(await api("GET", `/api/runs/${run.id}/form`)), options: null } } }

  // 1. 상담사 화면
  const list = await wrong("/api/students([?]|$)", { unexpected: true })
  await go("/students"); await waitFor("!!document.querySelector('.trouble')")
  const screen = { text: await lines(".trouble"), menu: await evaluate("document.querySelectorAll('.app-nav a').length"), table: await evaluate("!!document.querySelector('.student-table')") }
  check("상담사 화면 하나를 그리지 못하면 그 화면의 자리에 안내가 나오고 사이드바는 그대로다", (screen.text ?? "").startsWith("화면을 여는 중에 문제가 생겼습니다") && screen.menu >= 4 && !screen.table, screen)
  await press(byText(".app-nav a", "홈"), "메뉴 홈")
  check("다른 메뉴로 옮기면 안내가 걷히고 그 화면이 열린다", await waitFor("!!document.querySelector('.dash-columns') && !document.querySelector('.trouble')"), await lines(".app-main"))
  await press(byText(".app-nav a", "학생 목록"), "메뉴 학생 목록"); await waitFor("!!document.querySelector('.trouble')")
  await restore(list) // 이제 서버의 진짜 응답이 온다. 지금 문서에는 바꿔치기가 남아 있으니 새로 불러와야 한다
  await press(byText(".trouble .fill-button", "다시 불러오기"), "다시 불러오기")
  check("'다시 불러오기'를 누르면 화면을 새로 불러와 다시 열린다", await waitFor("!!document.querySelector('.student-table') && !document.querySelector('.trouble')", 10000), await lines(".app-main"))

  // 1-b. 서류 화면들은 주소의 앞부분(/exports)이 같고 ?tab= 만 다르다. 한 서류를 그리지 못해도 메뉴의 다른 서류를 누르면 안내가 걷혀야 한다 (F25-w).
  // 전에는 안내를 걷는 기준이 주소의 앞부분뿐이라, 다른 서류를 눌러도 주소와 탭의 글만 바뀌고 안내가 그대로였다
  const ledger = await wrong("/api/exports/ledger[?]", { unexpected: true })
  await go("/exports?tab=ledger"); const ledgerDown = await waitFor("!!document.querySelector('.trouble')")
  await press(byText(".app-nav a", "실적 집계"), "메뉴 실적 집계")
  const moved = await waitFor("!document.querySelector('.trouble') && document.querySelector('.app-main h2')?.innerText.trim() === '실적 집계'")
  check("서류 화면 하나를 그리지 못해도 메뉴의 다른 서류를 누르면 안내가 걷히고 그 서류가 열린다", ledgerDown && moved, { ledgerDown, moved, main: await lines(".app-main") })
  await restore(ledger)

  // 2. 상담사 PC의 화면 실시
  const first = await start()
  const form = await wrong(`/api/runs/${first.id}/form`, first.broken)
  await go(`/runs/${first.id}/take`); await waitFor(`!!${PRIMARY}`); await sleep(500) // 개발 서버에서는 화면이 문항을 두 번 불러온다
  await press(PRIMARY, "시작할게요"); await waitFor(troubled)
  const take = { text: await lines(".take-body"), exit: await evaluate("!!document.querySelector('.take-exit')"), menu: await evaluate("document.querySelectorAll('.app-nav, .app-header').length"), help: await lines(".take-help") }
  check("학생 검사 화면을 그리지 못하면 학생용 안내가 나온다(상담사 메뉴는 없고, 도움 전화와 '종료는 선생님만'은 그대로)", take.text === TROUBLE && take.exit && take.menu === 0 && (take.help ?? "").includes("109"), take)
  await press("document.querySelector('.take-exit')", "종료는 선생님만"); await waitFor("!!document.querySelector('.take-password')")
  await fill(".take-password", PASSWORD); await press(PRIMARY, "확인")
  check("그 안내에서도 '종료는 선생님만'에 비밀번호를 넣으면 상담사 화면으로 돌아온다", await waitFor("location.pathname === '/students' && !!document.querySelector('.student-table')", 10000), await evaluate("location.pathname"))
  await restore(form)

  // 3. 학생 기기: 코드를 넣고 들어간 검사 화면
  const second = await start()
  const code = (await api("POST", `/api/runs/${second.id}/code`)).code
  const device = await wrong("/api/take/form", second.broken) // 학생 기기의 문항 응답은 화면 실시의 것과 같은 모양이다 (F23-h)
  await go("/go"); await waitFor("!!document.querySelector('.go-code')")
  await fill(".go-code", code); await press(PRIMARY, "시작할게요")
  if (!(await waitFor(`location.pathname === '/take' && !!${PRIMARY}`))) throw new Error("코드를 넣어도 검사 화면이 열리지 않음")
  await sleep(500); await press(PRIMARY, "시작할게요"); await waitFor(troubled)
  const phone = { text: await lines(".take-body"), exit: await evaluate("!!document.querySelector('.take-exit')") }
  await restore(device)
  await press(byText(".take-nav .take-primary", "다시 열기"), "다시 열기")
  const reopened = await waitFor(`!!${PRIMARY} && !${troubled}`, 10000); await sleep(500)
  if (reopened) await press(PRIMARY, "시작할게요")
  const resumed = reopened && await waitFor("document.querySelectorAll('.take-option').length === 4")
  check("학생 기기에서는 같은 안내가 '종료는 선생님만' 없이 나오고, '다시 열기'를 누르면 검사가 이어진다", phone.text === TROUBLE && !phone.exit && resumed, { phone, reopened, resumed })
  await evaluate("sessionStorage.clear()"); await go("/") // 학생 기기의 표시를 지우고 상담사 화면으로 돌아온다

  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally {
  try { for (const run of made) await api("DELETE", `/api/runs/${run}`) } catch { /* 도중에 멈췄어도 만든 실시는 지우려 해 본다. 답을 저장하지 않은 실시라 지워진다 */ }
  try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ }
  process.exit(process.exitCode ?? 0)
}
