// 체험판 (src/trial.ts, backend/vercel_app.py): 포트폴리오를 보는 사람이 비밀번호 없이 들어와 써 보는 길을 사람처럼 눌러 본다. 기준에 못 미치면 종료 코드 1.
//  1. 첫 화면: 주소를 열면 이메일과 비밀번호 칸 대신 '체험하기' 버튼이 있고, 누르면 홈이 열린다
//  2. 비밀번호로 들어오지 않으므로 비밀번호와 PIN을 바꾸는 칸이 없고, 주소로 직접 보내도 서버가 받지 않는다
//  3. 잠금: 버튼으로 풀고, 쓰던 글이 그대로 남아 있다
//  4. 검사 모드: 화면으로 실시하는 검사를 비밀번호 없이 끝낼 수 있고, 시작하는 화면의 안내도 그렇게 말한다(방문자는 비밀번호를 모른다)
//  5. 적은 것이 남는다(src/visitor.ts, backend/app/core/visitors.py): 메모와 새로 등록한 학생이 화면을 옮겨 다녀도 있고, 검사를 끝까지 마치면 총점이 나온다
//  6. 같은 브라우저의 다른 탭에서 코드로 여는 검사: 답이 상담사 탭에 보인다
//  7. 다른 방문자(다른 브라우저)에게는 앞사람이 적은 것이 보이지 않는다
//  8. 휴대폰처럼 다른 브라우저에서 코드로 여는 검사: 끝내면 상담사 화면이 결과로 넘어간다
//  9. 학급 검사에 휴대폰 두 대가 함께 답한다: 둘의 답이 모두 상담사 화면에 남는다(backend/app/core/merging.py)
// 체험판으로 빌드한 화면과 체험판 서버가 있어야 한다. 켜는 법:
//   frontend에서 npm run build:trial, backend에서 FRONTEND_DIST=../frontend/dist uvicorn vercel_app:app --port 8100 (JWT_SECRET은 .env의 것을 쓴다)
// 서버리스처럼 서버가 여러 대일 때를 보려면, 포트만 바꿔 서버를 셋 켜고 BASES에 쉼표로 적는다. API 요청을 하나씩 번갈아 다른 서버로 보내는 가장 나쁜 경우를 만든다:
//   BASES=http://localhost:8100,http://localhost:8101,http://localhost:8102 node e2e/trial.mjs
//   (둘이면 다시 보낸 요청이 앞의 서버로 되돌아가, 8번이 끊기는 고장이 드러나지 않았다)
// 환경변수: BASE(기본 http://localhost:8100), BASES, EDGE, PROFILE
import { spawn } from "node:child_process"
import { rmSync } from "node:fs"
import { createServer, request as onward } from "node:http"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9390, SERVERS = (process.env.BASES || "").split(",").filter(Boolean)
let BASE = process.env.BASE || "http://localhost:8100"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/trial") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const STUDENT = "류한결 3-3-21", NEWCOMER = { name: "체험학생", grade: 1, class_no: 9, number: 9 } // 1학년 9반은 가상 자료에 없는 반이다
const DRAFT = "체험판 점검: 잠가도 남아 있어야 하는 글", MEMO = "체험판 점검: 화면을 옮겨 다녀도 남아 있어야 하는 메모"
const PRIMARY = "document.querySelector('.take-nav .take-primary')" // 학생 화면의 '시작할게요', '다음', '다 마쳤어요', 검사를 끝낼 때의 '확인'
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let total = 0, passed = 0
const lost = [] // 브라우저가 받지 못한 파일과 답. 검사가 멈췄을 때 까닭을 찾는 데 쓴다
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${JSON.stringify(detail)}`}`) }
const byText = (selector, text) => `[...document.querySelectorAll(${JSON.stringify(selector)})].find((el) => el.innerText.trim() === ${JSON.stringify(text)})`

// 요청을 번갈아 나눠 주는 중계 서버. 화면 파일은 첫 서버가, API는 요청마다 다음 서버가 답한다
const sent = SERVERS.map(() => 0)
if (SERVERS.length > 1) {
  let turn = 0
  const relay = createServer((req, res) => {
    const pick = req.url.startsWith("/api/") ? turn++ % SERVERS.length : 0
    if (req.url.startsWith("/api/")) sent[pick]++
    const next = onward(SERVERS[pick] + req.url, { method: req.method, headers: { ...req.headers, connection: "close" } }, (back) => { res.writeHead(back.statusCode, back.headers); back.pipe(res) })
    next.on("error", (err) => { console.log(`중계 오류: ${err.code} ${err.syscall ?? ""} ${req.method} ${req.url}`); res.destroy() })
    req.pipe(next)
  })
  await new Promise((done) => relay.listen(0, "127.0.0.1", done))
  BASE = `http://localhost:${relay.address().port}`
}

try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })

// 창 하나(또는 브라우저 자체)에 붙어 그 창에서 쓰는 동작들을 돌려준다
async function connect(url) {
  const ws = new WebSocket(url); await new Promise((r) => ws.addEventListener("open", r))
  let id = 0; const pending = new Map(), errors = [], asked = new Map()
  const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true })
    if (m.method === "Runtime.exceptionThrown") errors.push(JSON.stringify(m.params.exceptionDetails).slice(0, 200))
    if (m.method === "Network.requestWillBeSent") asked.set(m.params.requestId, m.params.request.url)
    if (m.method === "Network.loadingFailed" && !m.params.canceled) lost.push(`${m.params.errorText} ${asked.get(m.params.requestId)}`)
  })
  const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
  const waitFor = async (expr, ms = 8000) => { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
  const go = async (path) => { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
  const fill = (selector, value) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(String(value))}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
  const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
  await send("Page.enable"); await send("Runtime.enable"); await send("Network.enable")
  return { send, evaluate, waitFor, go, fill, press, errors }
}

// 첫 화면에서 '체험하기'를 눌러 홈까지 간다. 꺼져 있던 서버가 켜질 때까지 기다린다
async function enter(tab) {
  await tab.go("/"); await tab.waitFor("!!document.querySelector('.trial-door button')")
  await tab.press("document.querySelector('.trial-door button')", "체험하기")
  return tab.waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')", 40000)
}

// 검사 시작 화면에서 학생과 GAD-7과 실시 방법을 고르고 시작한다. 고른 실시 방법에 붙은 안내를 돌려준다
async function start(tab, mode) {
  await tab.go("/assess"); await tab.waitFor("!!document.querySelector('.assess-start .student-search')")
  await tab.fill(".assess-start .student-search", STUDENT.split(" ")[0]); await tab.waitFor(`!!${byText(".student-pick-list .choice-name", STUDENT)}`)
  await tab.press(byText(".student-pick-list .choice-name", STUDENT), "학생 고르기"); await tab.waitFor("!!document.querySelector('.picked-student')")
  await tab.press(`${byText(".assess-start-columns .choice-name", "GAD-7")}?.closest('.choice').querySelector('input')`, "GAD-7")
  await tab.press(`[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('${mode}'))?.querySelector('input')`, mode)
  const note = await tab.evaluate("document.querySelector('.choice-mode[data-selected=true] .choice-description')?.innerText ?? ''")
  await tab.press("document.querySelector('.assess-start button[type=submit]')", "검사 시작")
  return note
}

// 상담사 화면에 뜬 6자리 코드를 읽어, 학생 기기의 /go에 넣고 검사 화면이 열리기를 기다린다
async function openByCode(counselor, device) {
  await start(counselor, "다른 기기에서 실시"); await counselor.waitFor("location.pathname.endsWith('/code') && !!document.querySelector('.code-big')")
  const code = await counselor.evaluate("document.querySelector('.code-big').innerText")
  await device.go("/go"); await device.waitFor("!!document.querySelector('.go-code')"); await device.fill(".go-code", code); await device.press(PRIMARY, "시작할게요")
  return device.waitFor(`location.pathname === '/take' && ${PRIMARY}?.disabled === false`, 20000) // 주소가 먼저 바뀌고 화면은 조금 뒤에 바뀐다. 그 틈에는 앞 화면의 '여는 중…' 버튼이 눌리지 않는 채로 남아 있다
}

// 학생 화면에서 문항마다 보기를 고르고 끝까지 간다(보기의 자리가 그대로 점수다)
async function answer(tab, options) {
  await tab.press(PRIMARY, "시작할게요")
  for (const [index, option] of options.entries()) {
    if (!(await tab.waitFor(`document.querySelector('.take-count')?.innerText === '${index + 1} / ${options.length}'`))) throw new Error(`${index + 1}번 문항이 열리지 않음`)
    await tab.press(`document.querySelectorAll('.take-option input')[${option}]`, `${index + 1}번 문항의 보기`)
    await tab.waitFor(`${PRIMARY}?.disabled === false`)
    await tab.press(PRIMARY, "다음")
  }
  return tab.waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
}

// 2학년 1반의 GAD-7 학급 검사를 열고 세션 코드를 돌려준다
async function openClass(counselor) {
  await counselor.go("/assess/class"); await counselor.waitFor("document.querySelectorAll('.class-pick select').length === 2")
  for (const [index, value] of ["2", "1"].entries()) {
    await counselor.waitFor(`[...document.querySelectorAll('.class-pick select')[${index}].options].some((one) => one.value === '${value}')`)
    await counselor.evaluate(`(() => { const el = document.querySelectorAll('.class-pick select')[${index}]; Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, '${value}'); el.dispatchEvent(new Event('change', { bubbles: true })) })()`)
  }
  await counselor.press(`${byText(".class-start .choice-name", "GAD-7")}?.closest('.choice').querySelector('input')`, "GAD-7")
  await counselor.waitFor("document.querySelector('.class-start button[type=submit]')?.disabled === false")
  await counselor.press("document.querySelector('.class-start button[type=submit]')", "세션 열기")
  await counselor.waitFor("location.pathname.startsWith('/class/') && !!document.querySelector('.code-big')")
  return counselor.evaluate("document.querySelector('.code-big').innerText")
}

// 학생 기기에서 세션 코드를 넣고, 앞에서 몇째 번호의 자리에 앉는다
async function sit(device, code, place) {
  await device.go("/go"); await device.waitFor("!!document.querySelector('.go-code')"); await device.fill(".go-code", code); await device.press(PRIMARY, "시작할게요")
  await device.waitFor("document.querySelectorAll('.go-number').length > 1", 20000); await device.press(`document.querySelectorAll('.go-number')[${place}]`, `앞에서 ${place + 1}째 번호`)
  return device.waitFor(`location.pathname === '/take' && ${PRIMARY}?.disabled === false`, 20000)
}

const seesMemo = `document.querySelector('.memo-list')?.innerText.includes(${JSON.stringify(MEMO)}) ?? false`

try {
  let version; for (let i = 0; i < 60; i++) { try { version = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); break } catch { await sleep(250) } }
  if (!version) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  const pages = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()
  const desk = await connect(pages.find((t) => t.type === "page").webSocketDebuggerUrl)
  await desk.send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })

  // 1. 첫 화면
  await desk.go("/"); await desk.waitFor("!!document.querySelector('.trial-door button')")
  const door = await desk.evaluate(`({ path: location.pathname, title: document.querySelector('.trial-intro h2')?.innerText ?? null, button: document.querySelector('.trial-door button')?.innerText.trim() ?? null, inputs: document.querySelectorAll('input').length })`)
  check("주소를 열면 체험판의 첫 화면이 뜬다: '체험하기' 버튼이 있고 이메일과 비밀번호 칸은 없다", door.path === "/login" && door.title === "체험판" && door.button === "체험하기" && door.inputs === 0, door)
  const home = await enter(desk)
  const inside = await desk.evaluate(`({ sign: document.querySelector('.server-status')?.innerText.trim() ?? null, path: location.pathname })`)
  check("버튼을 누르면 홈이 열리고, 헤더에 '체험판' 표시가 있다", home && inside.sign === "체험판", inside)
  if (!home) throw new Error("홈이 열리지 않아 여기서 멈춥니다")

  // 2. 비밀번호가 없는 계정
  await desk.go("/me"); await desk.waitFor("!!document.querySelector('.settings-block')")
  const mine = await desk.evaluate(`({ blocks: [...document.querySelectorAll('.settings-block h3')].map((el) => el.innerText.trim()), passwords: document.querySelectorAll('input[type=password]').length })`)
  check("'내 정보'에 비밀번호와 잠금 PIN 칸이 없다", mine.blocks.length > 0 && mine.passwords === 0 && !mine.blocks.some((name) => /비밀번호|PIN/.test(name)), mine)
  const refused = await desk.evaluate(`fetch('/api/counselors/me/password', { method: 'PUT', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }, body: JSON.stringify({ current: 'x', password: 'another-pass-1' }) }).then(async (r) => ({ status: r.status, detail: (await r.json()).detail }))`)
  check("주소로 직접 비밀번호를 바꾸려 해도 서버가 받지 않는다", refused.status === 403 && refused.detail === "체험판에서는 할 수 없는 작업입니다.", refused)

  // 3. 잠금
  await desk.go("/"); await desk.waitFor("!!document.querySelector('.memo-form input')")
  await desk.fill(".memo-form input", DRAFT)
  await desk.press("document.querySelector('[data-nav=lock]')", "잠금"); await desk.waitFor("!!document.querySelector('.relogin .trial-door button')")
  const locked = await desk.evaluate(`({ title: document.querySelector('#relogin-title')?.innerText ?? null, button: document.querySelector('.relogin .trial-door button')?.innerText.trim() ?? null, passwords: document.querySelectorAll('.relogin input').length, token: localStorage.getItem('ieumnote.token') })`)
  await desk.press("document.querySelector('.relogin .trial-door button')", "잠금 해제"); await desk.waitFor("!document.querySelector('.relogin')")
  const reopened = await desk.evaluate(`({ open: !document.querySelector('.relogin'), draft: document.querySelector('.memo-form input')?.value ?? null, token: localStorage.getItem('ieumnote.token') !== null })`)
  check("잠그면 토큰이 지워지고, 비밀번호 없이 '잠금 해제' 버튼으로 풀면 쓰던 글이 그대로 있다", locked.title === "잠겼습니다" && locked.button === "잠금 해제" && locked.passwords === 0 && locked.token === null && reopened.open && reopened.draft === DRAFT && reopened.token, { locked, reopened })

  // 4. 검사 모드
  const note = await start(desk, "화면 실시")
  if (!(await desk.waitFor(`location.pathname.endsWith('/take') && !!${PRIMARY}`))) throw new Error("학생 검사 화면이 열리지 않음")
  await desk.press("document.querySelector('.take-exit')", "종료는 선생님만"); await desk.waitFor(`!document.querySelector('.take-exit') && !!${PRIMARY}`)
  const confirm = await desk.evaluate(`({ passwords: document.querySelectorAll('.take-password').length, button: ${PRIMARY}?.innerText.trim() ?? null })`)
  await desk.press(PRIMARY, "확인")
  const ended = await desk.waitFor("!!document.querySelector('.take-ended')")
  check("화면으로 실시하는 검사를 비밀번호 없이 '확인'만 눌러 끝낼 수 있고, 시작하는 화면의 안내도 그렇게 말한다", confirm.passwords === 0 && confirm.button === "확인" && ended && note.includes("'확인'만"), { confirm, ended, note })
  await desk.press(byText(".take-ended .link-button", "학생 목록으로"), "학생 목록으로")
  check("검사 모드를 끝내면 상담사 화면으로 돌아간다", await desk.waitFor("location.pathname === '/students' && document.querySelectorAll('.student-table tbody tr').length > 10"))

  // 5. 적은 것이 남는다
  await desk.go("/"); await desk.waitFor("!!document.querySelector('.memo-form input')")
  await desk.fill(".memo-form input", MEMO); await desk.press("document.querySelector('.memo-form button')", "메모 추가"); await desk.waitFor(seesMemo)
  const seen = []
  for (const path of ["/students", "/schedule", "/assess", "/exports", "/settings"]) {
    await desk.go(path); await desk.go("/"); await desk.waitFor("!!document.querySelector('.memo-list')"); seen.push(await desk.evaluate(seesMemo))
  }
  check("메모를 적고 다른 화면 다섯 곳에 다녀와도 메모가 그대로 있다", seen.every(Boolean), seen)
  await desk.go("/students/new"); await desk.waitFor("!!document.querySelector('form.register-one')")
  for (const [name, value] of Object.entries(NEWCOMER)) await desk.fill(`form.register-one input[name=${name}]`, value)
  await desk.press("document.querySelector('form.register-one button[type=submit]')", "등록")
  const own = await desk.waitFor(`/^.students.[0-9]+$/.test(location.pathname) && document.body.innerText.includes('${NEWCOMER.name}')`)
  await desk.go("/students"); const listed = await desk.waitFor(`document.querySelector('.student-table')?.innerText.includes('${NEWCOMER.name}')`, 4000)
  check("새로 등록한 학생의 화면이 열리고, 학생 목록에도 있다", own && listed, { own, listed, path: await desk.evaluate("location.pathname") })
  await start(desk, "화면 실시"); await desk.waitFor(`location.pathname.endsWith('/take') && !!${PRIMARY}`)
  const finished = await answer(desk, [1, 2, 0, 3, 1, 0, 2]) // 더하면 9
  await desk.press("document.querySelector('.take-exit') ?? document.querySelector('.take-body button')", "선생님 확인"); await desk.waitFor(`!!${PRIMARY}`)
  await desk.press(PRIMARY, "확인"); await desk.waitFor("!!document.querySelector('.take-ended')")
  const link = await desk.evaluate("[...document.querySelectorAll('.take-ended a, .take-ended button')].map((el) => el.innerText.trim())")
  await desk.press("[...document.querySelectorAll('.take-ended a, .take-ended button')].find((el) => el.innerText.includes('결과'))", "결과 보기")
  const scored = await desk.waitFor("document.querySelector('.result-total')?.innerText.startsWith('9')")
  check("화면으로 문항 일곱에 끝까지 답하면 결과 화면에 총점 9점이 나온다", finished && scored, { finished, link, total: await desk.evaluate("document.querySelector('.result-total')?.innerText ?? document.body.innerText.slice(0, 200)") })

  // 6. 같은 브라우저의 다른 탭
  const beside = await connect((await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: "PUT" })).json()).webSocketDebuggerUrl)
  const opened = await openByCode(desk, beside)
  const done = opened && await answer(beside, [0, 1, 0, 1, 0, 1, 0])
  const followed = await desk.waitFor("!document.querySelector('.code-big') || /마쳤|제출|결과/.test(document.querySelector('.code-status')?.innerText ?? '')", 12000)
  check("다른 탭에서 코드로 연 검사를 끝내면 상담사 탭이 알아차린다", opened && done && followed, { opened, done, followed, status: await desk.evaluate("document.querySelector('.code-status')?.innerText ?? location.pathname") })

  // 7. 다른 방문자
  const browser = await connect(version.webSocketDebuggerUrl)
  const context = (await browser.send("Target.createBrowserContext")).result.browserContextId
  const target = (await browser.send("Target.createTarget", { url: "about:blank", browserContextId: context })).result.targetId
  const stranger = await connect(`ws://127.0.0.1:${PORT}/devtools/page/${target}`)
  const came = await enter(stranger); await stranger.waitFor("!!document.querySelector('.memo-list')")
  const theirs = await stranger.evaluate(seesMemo)
  await stranger.go("/students"); await stranger.waitFor("document.querySelectorAll('.student-table tbody tr').length > 10")
  const leaked = await stranger.evaluate(`document.body.innerText.includes('${NEWCOMER.name}')`)
  await desk.go("/"); await desk.waitFor("!!document.querySelector('.memo-list')")
  check("다른 방문자에게는 앞사람의 메모와 학생이 보이지 않고, 내 것은 그대로 있다", came && !theirs && !leaked && await desk.evaluate(seesMemo), { came, theirs, leaked })

  // 8. 휴대폰처럼 다른 브라우저
  const joined = await openByCode(desk, stranger)
  const handed = joined && await answer(stranger, [1, 1, 1, 1, 1, 1, 1])
  const told = await desk.waitFor("document.querySelector('.result-total')?.innerText.startsWith('7')", 30000)
  check("다른 브라우저에서 코드로 연 검사를 끝내면 상담사 화면이 총점 7점의 결과로 넘어간다", joined && handed && told, { joined, handed, told, phone: await stranger.evaluate("document.body.innerText.slice(0, 120)"), desk: await desk.evaluate("document.querySelector('.code-status')?.innerText ?? location.pathname") })

  // 9. 휴대폰 두 대의 학급 검사
  const other = (await browser.send("Target.createBrowserContext")).result.browserContextId
  const second = await connect(`ws://127.0.0.1:${PORT}/devtools/page/${(await browser.send("Target.createTarget", { url: "about:blank", browserContextId: other })).result.targetId}`)
  const session = await openClass(desk)
  const seated = await Promise.all([sit(stranger, session, 0), sit(second, session, 1)])
  const both = seated.every(Boolean) && await Promise.all([answer(stranger, [1, 1, 1, 1, 1, 1, 1]), answer(second, [2, 2, 2, 2, 2, 2, 2])])
  const scores = "[...document.querySelectorAll('.class-row[data-status=done] .history-score')].map((el) => el.innerText).sort().join()"
  const kept = await desk.waitFor(`${scores} === '14,7'`, 40000)
  check("학급 검사에 휴대폰 두 대가 함께 답하면 상담사 화면에 두 명의 점수(7점과 14점)가 모두 남는다", kept, { seated, both, scores: await desk.evaluate(scores), status: await desk.evaluate("document.querySelector('.code-status')?.innerText ?? location.pathname") })

  const errors = [...desk.errors, ...beside.errors, ...stranger.errors, ...second.errors]
  check("화면 오류가 없다", errors.length === 0, errors.slice(0, 3))
  if (SERVERS.length > 1) check(`API 요청이 서버 ${SERVERS.length}대에 고르게 나뉘었다`, Math.min(...sent) > 20, sent)
  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
  await browser.send("Browser.close")
} catch (err) {
  console.error(String(err?.message ?? err))
  if (lost.length > 0) console.error(`받지 못한 것: ${lost.slice(-5).join(", ")}`)
  process.exitCode = 1
} finally {
  try { const { webSocketDebuggerUrl } = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); const last = new WebSocket(webSocketDebuggerUrl); await new Promise((r) => last.addEventListener("open", r)); last.send(JSON.stringify({ id: 1, method: "Browser.close" })); await sleep(300) } catch { /* 이미 닫혔거나 뜨지 못했다 */ }
  process.exit(process.exitCode ?? 0)
}
