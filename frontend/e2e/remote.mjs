// 학생 기기로 하는 실시의 흐름 (F23-i): 다른 기기에서 실시와 학급 실시를 상담사 PC와 학생 기기 두 창으로 처음부터 끝까지 눌러 본다. 기준에 못 미치면 종료 코드 1.
// 학생 기기는 상담사 로그인이 없는 따로 떨어진 창이고 휴대폰 크기(390x844, 터치)다. 안내 글의 '태블릿, 휴대폰, 옆 PC' 가운데 가장 좁은 화면이다.
//  1. 다른 기기에서 실시: seed의 한 학생(3-3-21 류한결)에게 GAD-7. 코드 발급, 학생 기기에서 /go에 코드, 문항 일곱, 상담사 화면의 진행 표시, 제출 뒤 결과, 쓴 코드는 다시 안 열림
//     도중에 상담사가 코드를 다시 만든다(F23-k): 학생 기기는 까닭과 함께 코드를 넣는 화면으로 돌아가고, 새 코드를 넣으면 넘긴 답 다음부터 이어진다
//  2. 학급 실시: 그 학생의 반(3학년 3반)에 GAD-7 세션. 세션 코드, 출석번호 고르기, 문항 일곱, 상담사 화면의 그 학생 줄, 제출한 번호는 다시 못 고름, 닫은 세션의 코드
//     도중에 같은 기기에서 /go를 다시 연다(F23-k, 다음 학생이 그 자리에 앉은 경우): 앞의 검사가 이어서 열리지 않는다. 세션 코드와 번호를 다시 넣으면 이어진다
//  3. 답하다 자리를 뜬 학생과 '세션 닫기'(F23-l, 결정 134): 세션을 하나 더 열어 그 학생이 두 문항에 답한 채 멈춘다. 상담사가 세션을 닫는다.
//     닫기 전에 그 번호를 알리며 묻는지, 학생 기기가 아무것도 누르지 않아도 검사 화면을 닫는지, 상담사 화면의 그 줄이 '마치지 못함'이 되어
//     그 실시의 기록으로 이어지는지, 거기서 '이어서 실시'로 끝까지 마칠 수 있는지를 본다
//  끝으로 코드 없이 /take를 연다(F23-k): 코드를 넣는 화면으로 간다
// 학생 기기의 화면마다 가로 넘침과 누르는 곳의 크기(높이 40px, 폭 24px. 결정 99)를 잰다.
// 실시 셋과 닫은 세션 둘을 남긴다(위기 응답은 고르지 않아 알림은 생기지 않는다). seed 직후의 DB가 기준이고, 이 PC의 개발 서버에서만 돌린다.
import { spawn } from "node:child_process"
import { rmSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9372, BASE = process.env.BASE || "http://localhost:5173"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/remote") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const STUDENT = "3-3-21 류한결", GRADE = "3", CLASS = "3", NUMBER = "21" // take.mjs와 같은 학생. 다른 자동 검사가 쓰지 않는다
const PHONE = { width: 390, height: 844 }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") { console.log("이 PC의 개발 서버에서만 돌립니다(실시 셋과 세션 둘을 남깁니다). BASE:", BASE); process.exit(1) } // heavy.mjs와 같은 규칙
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let total = 0, passed = 0
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`) }
const byText = (selector, text) => `[...document.querySelectorAll(${JSON.stringify(selector)})].find((el) => el.innerText.trim() === ${JSON.stringify(text)})`
const authed = (path) => `fetch(${JSON.stringify(path)}, { headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }).then((r) => r.json())`
const PRIMARY = "document.querySelector('.take-nav .take-primary')" // 학생 화면의 '시작할게요', '다음', '다 마쳤어요'
const KEPT = "sessionStorage.getItem('ieumnote.take') !== null" // 학생 기기의 탭에 실시 표시(토큰)가 남아 있는가. 이름은 src/api.ts의 TAKE_KEY
const CODE_SCREEN = "location.pathname === '/go' && !!document.querySelector('.go-code')" // 코드를 넣는 화면인가

// 창 하나(또는 브라우저 자체)에 붙어 그 창에서 쓰는 동작들을 돌려준다. 이 검사는 창 둘을 함께 다룬다
async function connect(url) {
  const ws = new WebSocket(url); await new Promise((r) => ws.addEventListener("open", r))
  let id = 0; const pending = new Map(), errors = [], dialogs = []
  const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") { dialogs.push(m.params.message); send("Page.handleJavaScriptDialog", { accept: true }) } // '세션을 닫을까요?'와 화면을 떠날 때 브라우저가 묻는 창. 물은 글은 적어 둔다
    if (m.method === "Runtime.exceptionThrown") errors.push(JSON.stringify(m.params.exceptionDetails).slice(0, 200))
  })
  const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
  const waitFor = async (expr, ms = 8000) => { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
  const go = async (path) => { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
  const fill = (selector, value) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
  const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
  const lines = (selector) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); return el ? el.innerText.split(String.fromCharCode(10)).map((s) => s.trim()).filter(Boolean).join(' / ') : null })()`)
  return { send, evaluate, waitFor, go, fill, press, lines, errors, dialogs }
}

// 학생 기기의 화면 하나를 잰다: 옆으로 넘친 폭, 누르기에 작은 곳(링크, 버튼, 입력 칸, 보기 한 줄)
const MEASURE = `(() => {
  const seen = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' }
  const name = (el) => (el.innerText || el.placeholder || el.className).toString().trim().split(String.fromCharCode(10)).join(' ').slice(0, 14)
  const small = [...document.querySelectorAll('a[href], button, input:not([type=radio]):not([type=checkbox]), select, textarea, label.take-option')].filter((el) => seen(el) && !el.disabled)
    .map((el) => ({ el, box: el.getBoundingClientRect() })).filter(({ box }) => box.height < 40 || box.width < 24).map(({ el, box }) => name(el) + ' ' + Math.round(box.width) + 'x' + Math.round(box.height))
  return { overflow: document.documentElement.scrollWidth - innerWidth, small }
})()`

try {
  let version; for (let i = 0; i < 60; i++) { try { version = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); break } catch { await sleep(250) } }
  if (!version) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  const browser = await connect(version.webSocketDebuggerUrl)
  const pages = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()
  const desk = await connect(pages.find((t) => t.type === "page").webSocketDebuggerUrl) // 상담사 PC
  await desk.send("Page.enable"); await desk.send("Runtime.enable")
  await desk.send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
  // 학생 기기: 저장소와 쿠키를 상담사 창과 함께 쓰지 않는 따로 떨어진 창. 상담사의 로그인이 여기에는 없다
  const context = (await browser.send("Target.createBrowserContext")).result.browserContextId
  const target = (await browser.send("Target.createTarget", { url: "about:blank", browserContextId: context })).result.targetId
  const phone = await connect(`ws://127.0.0.1:${PORT}/devtools/page/${target}`)
  await phone.send("Page.enable"); await phone.send("Runtime.enable")
  await phone.send("Emulation.setDeviceMetricsOverride", { ...PHONE, deviceScaleFactor: 2, mobile: true })
  await phone.send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 })
  const sizes = []
  const size = async (screen) => sizes.push({ screen, ...(await phone.evaluate(MEASURE)) })

  // 학생 기기의 동작들. 코드를 넣고 '시작할게요', 문항 일곱에 차례로 답하기(보기의 자리가 그대로 점수다)
  const enter = async (code) => {
    await phone.go("/go"); await phone.waitFor("!!document.querySelector('.go-code')")
    await phone.fill(".go-code", `${code.slice(0, 3)} ${code.slice(3)}`); await phone.press(PRIMARY, "시작할게요")
  }
  const answer = async (where, options, afterTwo) => {
    await phone.press(PRIMARY, "시작할게요")
    for (const [index, option] of options.entries()) {
      await phone.waitFor(`document.querySelector('.take-count')?.innerText === '${index + 1} / ${options.length}'`)
      if (index === 0) await size("문항")
      await phone.press(`document.querySelectorAll('.take-option input')[${option}]`, `${index + 1}번 문항의 보기`)
      if (index === 0) { // 보기를 고른 뒤에도 화면이 살아 있는가 (F23-h: 바로 이 자리에서 학생 기기의 화면이 비었다)
        const alive = await phone.evaluate(`!!document.querySelector('.take-option input:checked') && ${PRIMARY}?.disabled === false`)
        check(`${where}: 학생 기기에서 보기를 고르면 그 보기가 골라지고 '다음'이 열린다`, alive, (await phone.lines("body")) || "화면이 비었습니다")
        if (!alive) throw new Error("학생 기기의 화면이 이어지지 않아 여기서 멈춥니다")
      }
      await phone.press(PRIMARY, "다음")
      if (index === 1) await afterTwo()
    }
    await phone.waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
  }

  await desk.go("/login"); await desk.waitFor("!!document.querySelector('input[type=email]')")
  await desk.fill("input[type=email]", "seoyeon@school.kr"); await desk.fill("input[type=password]", PASSWORD)
  await desk.press("document.querySelector('button[type=submit]')", "로그인")
  if (!(await desk.waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')"))) throw new Error("로그인 뒤 홈이 안 열림")
  if (!(await desk.evaluate(authed("/api/students"))).some((one) => `${one.display_code} ${one.name}` === STUDENT)) throw new Error(`seed의 학생이 없음: ${STUDENT}`)

  // 1. 다른 기기에서 실시
  await desk.go("/assess"); await desk.waitFor("!!document.querySelector('.assess-start .student-search')")
  await desk.fill(".assess-start .student-search", STUDENT.split(" ")[1]); await desk.waitFor(`!!${byText(".student-pick-list .choice-name", STUDENT)}`)
  await desk.press(byText(".student-pick-list .choice-name", STUDENT), "학생 고르기"); await desk.waitFor("!!document.querySelector('.picked-student')")
  await desk.press(`${byText(".assess-start-columns .choice-name", "GAD-7")}?.closest('.choice').querySelector('input')`, "GAD-7")
  await desk.press("[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('다른 기기에서 실시'))?.querySelector('input')", "다른 기기에서 실시")
  const button = await desk.lines(".assess-start button[type=submit]")
  await desk.press("document.querySelector('.assess-start button[type=submit]')", "코드 발급")
  await desk.waitFor("location.pathname.endsWith('/code') && !!document.querySelector('.code-big')")
  const issued = { button, address: await desk.lines(".code-address"), code: ((await desk.lines(".code-big")) ?? "").split(" ").join(""), status: await desk.lines(".code-status") }
  check("'다른 기기에서 실시'를 고르면 코드 화면에 학생 기기에서 열 주소와 6자리 코드가 보인다", issued.button === "코드 발급" && issued.address === `${BASE}/go` && /^[0-9]{6}$/.test(issued.code) && issued.status.startsWith("아직 열지 않았습니다"), issued)

  await phone.go("/go"); await phone.waitFor("!!document.querySelector('.go-code')"); await size("코드 입력")
  await phone.fill(".go-code", "123"); await phone.press(PRIMARY, "시작할게요"); await phone.waitFor("!!document.querySelector('.take-body .form-error')", 3000)
  const short = await phone.lines(".take-body .form-error")
  await enter(issued.code)
  const opened = await phone.waitFor(`location.pathname === '/take' && !!${PRIMARY}`); await sleep(500) // 개발 서버에서는 화면이 문항을 두 번 불러온다
  const intro = { text: await phone.lines(".take-body"), exit: await phone.evaluate("!!document.querySelector('.take-exit')"), menu: await phone.evaluate("document.querySelectorAll('.app-nav, .app-header').length") }; await size("안내")
  check("학생 기기: 6자리가 아닌 코드는 그 자리에서 알리고, 맞는 코드를 치면 상담사 메뉴와 '종료는 선생님만'이 없는 검사 화면이 열린다", short === "숫자 6자리를 입력해 주세요." && opened && (intro.text ?? "").includes("모두 7문항") && !intro.exit && intro.menu === 0, { short, opened, intro })
  let current = issued.code // 지금 살아 있는 코드. 도중에 다시 만들면 바뀐다
  await answer("다른 기기에서 실시", [1, 2, 0, 3, 1, 0, 2], async () => { // 더하면 9. 상담사 화면은 3초마다 묻는다
    const following = await desk.waitFor("document.querySelector('.code-status')?.innerText.startsWith('답하는 중, 2 / 7문항')", 9000)
    check("상담사의 코드 화면이 학생의 진행을 따라간다('답하는 중, 2 / 7문항')", following, await desk.lines(".code-status"))
    // 상담사가 코드를 다시 만든다. 학생 기기의 표시는 그 순간부터 통하지 않는다 (F23-k)
    await desk.press(byText(".code-actions .line-button", "코드 재발급"), "코드 재발급")
    await desk.waitFor(`(() => { const now = (document.querySelector('.code-big')?.innerText ?? '').split(' ').join(''); return now.length === 6 && now !== ${JSON.stringify(issued.code)} })()`)
    current = ((await desk.lines(".code-big")) ?? "").split(" ").join("")
    await phone.waitFor("document.querySelector('.take-count')?.innerText === '3 / 7'")
    await phone.press("document.querySelectorAll('.take-option input')[0]", "3번 문항의 보기"); await phone.press(PRIMARY, "다음")
    const back = await phone.waitFor(CODE_SCREEN, 5000)
    const cut = { back, notice: await phone.lines(".take-body .form-error"), kept: await phone.evaluate(KEPT) }; if (back) await size("코드가 끊긴 뒤")
    check("상담사가 코드를 다시 만들면, 답하던 학생 기기는 까닭과 함께 코드를 넣는 화면으로 돌아가고 그 기기에 앞의 표시가 남지 않는다", back && cut.notice === "코드의 시간이 지났어요. 선생님께 새 코드를 받아 주세요." && cut.kept === false, { ...cut, screen: await phone.lines(".take-body") })
    if (!back) throw new Error("학생 기기가 코드를 넣는 화면으로 돌아가지 않아 여기서 멈춥니다")
    await phone.fill(".go-code", current); await phone.press(PRIMARY, "시작할게요") // 돌아온 그 화면에 새 코드를 넣는다
    const again = await phone.waitFor("location.pathname === '/take' && !!document.querySelector('.take-count')"); await sleep(500) // 개발 서버에서는 화면이 문항을 두 번 불러온다
    const resumed = { again, count: await phone.lines(".take-count"), picked: await phone.evaluate("document.querySelectorAll('.take-option input:checked').length") }
    check("그 화면에 새 코드를 넣으면 넘긴 답 다음 문항부터 이어진다(안내부터 다시 하지 않는다)", again && resumed.count === "3 / 7" && resumed.picked === 0, resumed)
    if (resumed.count !== "3 / 7") throw new Error("새 코드로 검사가 3번 문항부터 이어지지 않아 여기서 멈춥니다")
  })
  const done = await phone.lines(".take-body"); await size("마친 화면")
  const moved = await desk.waitFor("!location.pathname.endsWith('/code') && !!document.querySelector('.result-total-number')", 10000)
  const score = await desk.lines(".result-total-number")
  check("학생 기기의 마친 화면에는 점수가 없고, 상담사 화면은 제출과 함께 결과로 넘어가 총점을 보인다", done === "다 마쳤어요. 끝까지 해 줘서 고마워요. / 기기를 선생님께 돌려주세요." && moved && score === "9", { done, moved, score })
  await enter(current); await phone.waitFor("!!document.querySelector('.take-body .form-error')")
  const reused = await phone.lines(".take-body .form-error")
  check("한 번 연 코드는 다시 열리지 않는다", (reused ?? "").startsWith("이미"), reused)

  // 2. 학급 실시
  const choose = (index, value) => desk.evaluate(`(() => { const el = document.querySelectorAll('.class-pick select')[${index}]; Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('change', { bubbles: true })) })()`)
  // 학급 실시를 여는 화면에서 반과 검사를 골라 세션을 연다. 세션 화면이 뜨면 돌아온다
  const openSession = async () => {
    await desk.go("/assess/class"); await desk.waitFor("document.querySelectorAll('.class-pick select').length === 2"); await sleep(300)
    await choose(0, GRADE); await sleep(200); await choose(1, CLASS); await sleep(200)
    await desk.press(`${byText(".class-start .choice-name", "GAD-7")}?.closest('.choice').querySelector('input')`, "GAD-7")
    await desk.press("document.querySelector('.class-start button[type=submit]')", "세션 열기")
    await desk.waitFor("location.pathname.startsWith('/class/') && !!document.querySelector('.code-big')")
  }
  // '세션 닫기'를 누른다. 돌려주는 것은 닫기 전에 브라우저 창으로 물은 글이다
  const closeSession = async () => {
    await desk.press(byText(".code-actions .line-button", "세션 닫기"), "세션 닫기"); await desk.waitFor("document.querySelector('.code-status')?.innerText.startsWith('닫은 세션')")
    return desk.dialogs.at(-1) ?? ""
  }
  await openSession()
  // 상담사 화면에서 그 학생의 줄에 적힌 글. 이 화면은 5초마다 진행을 묻는다
  const ROW = `([...document.querySelectorAll('.class-row:not(.class-row-head)')].find((one) => one.firstElementChild.innerText.trim() === ${JSON.stringify(NUMBER)})?.innerText.split(String.fromCharCode(10)).map((s) => s.trim()).filter(Boolean).join(' / ') ?? null)`
  const row = () => desk.evaluate(ROW)
  const session = { title: await desk.lines(".paper-head"), code: ((await desk.lines(".code-big")) ?? "").split(" ").join(""), status: await desk.lines(".code-status"), row: await row() }
  check("학급 실시: 반과 검사를 골라 세션을 열면 세션 코드와 그 반의 명단이 보인다", session.title === `${GRADE}학년 ${CLASS}반 GAD-7 학급 실시` && /^[0-9]{6}$/.test(session.code) && session.status.startsWith("제출 0 / 참여 0") && session.row === `${NUMBER} / ${STUDENT.split(" ")[1]} / -`, session)

  await enter(session.code); await phone.waitFor("!!document.querySelector('.go-numbers')"); await size("출석번호")
  const seat = () => phone.evaluate(`(() => { const el = ${byText(".go-number", NUMBER)}; return el ? { status: el.dataset.status, disabled: el.disabled, page: document.querySelector('.take-body').innerText } : null })()`)
  const numbers = await seat()
  check("학생 기기: 세션 코드를 치면 출석번호를 고르는 화면이 나오고, 학생의 이름은 보이지 않는다", numbers !== null && numbers.status === "none" && !numbers.disabled && numbers.page.includes(`${GRADE}학년 ${CLASS}반 GAD-7`) && !numbers.page.includes(STUDENT.split(" ")[1]), numbers)
  await phone.press(byText(".go-number", NUMBER), `출석번호 ${NUMBER}`)
  if (!(await phone.waitFor(`location.pathname === '/take' && !!${PRIMARY}`))) throw new Error("출석번호를 골라도 검사 화면이 열리지 않음")
  await sleep(500)
  let joined = null
  await answer("학급 실시", [0, 1, 0, 1, 0, 1, 0], async () => { // 더하면 3
    await desk.waitFor(`(${ROW} ?? '').includes('답하는 중, 2 / 7문항')`, 15000); joined = await row()
    // 같은 기기에서 /go를 다시 연다. 도중에 떠난 학생의 자리에 다음 학생이 앉아 주소를 친 경우와 같다 (F23-k). 전에는 앞 학생의 검사가 이어서 열렸다
    await phone.go("/go"); const fresh = await phone.waitFor(CODE_SCREEN, 5000)
    const restart = { fresh, path: await phone.evaluate("location.pathname"), kept: await phone.evaluate(KEPT), screen: await phone.lines(".take-body") }
    check("검사 도중에 같은 기기에서 /go를 다시 열면 앞의 검사가 이어서 열리지 않고 코드를 넣는 화면이 나온다(그 기기에 앞의 표시가 남지 않는다)", fresh && restart.kept === false && !(restart.screen ?? "").includes("/ 7"), restart)
    if (!fresh) throw new Error("학생 기기에 코드를 넣는 화면이 나오지 않아 여기서 멈춥니다")
    // 그 학생이 돌아온 경우: 세션 코드와 자기 번호를 다시 넣는다
    await phone.fill(".go-code", session.code); await phone.press(PRIMARY, "시작할게요"); await phone.waitFor("!!document.querySelector('.go-numbers')")
    const mine = await seat()
    await phone.press(byText(".go-number", NUMBER), `출석번호 ${NUMBER}`)
    const again = await phone.waitFor("location.pathname === '/take' && !!document.querySelector('.take-count')"); await sleep(500)
    const rejoined = { again, seat: mine?.status ?? null, count: await phone.lines(".take-count") }
    check("그 학생이 세션 코드와 자기 번호를 다시 넣으면 넘긴 답 다음 문항부터 이어진다", again && rejoined.seat === "joined" && rejoined.count === "3 / 7", rejoined)
    if (rejoined.count !== "3 / 7") throw new Error("번호를 다시 골라도 검사가 3번 문항부터 이어지지 않아 여기서 멈춥니다")
  })
  const submitted = await desk.waitFor("!!document.querySelector('.class-row[data-status=done] a')", 15000)
  const finished = { row: await row(), status: await desk.lines(".code-status") }
  check("번호를 고르면 검사 화면이 열리고, 상담사 화면의 그 학생 줄이 '답하는 중'에서 '제출'과 점수로 바뀐다", (joined ?? "").includes("답하는 중, 2 / 7문항") && submitted && (finished.row ?? "").includes("제출") && (finished.row ?? "").includes("3 정상 수준") && finished.status.startsWith("제출 1 / 참여 1"), { joined, finished })
  await enter(session.code); await phone.waitFor("!!document.querySelector('.go-numbers')")
  const again = await seat()
  check("제출한 번호는 흐리게 보이고 다시 고를 수 없다", again !== null && again.status === "done" && again.disabled, again)
  const plain = await closeSession() // 답하는 학생이 없을 때의 물음
  const closed = await desk.lines(".code-status")
  await enter(session.code); await phone.waitFor("!!document.querySelector('.take-body .form-error')")
  const refused = await phone.lines(".take-body .form-error")
  check("세션을 닫으면 그 코드로는 새로 들어올 수 없다", closed.startsWith("닫은 세션입니다") && (refused ?? "").startsWith("코드가 맞지 않거나 시간이 지났어요"), { closed, refused })

  // 3. 답하다 자리를 뜬 학생과 '세션 닫기' (F23-l, 결정 134). 세션을 하나 더 열어 같은 학생이 두 문항에 답한 채 멈춘다(보기의 자리 3은 3점)
  await openSession()
  const second = ((await desk.lines(".code-big")) ?? "").split(" ").join("")
  await enter(second); await phone.waitFor("!!document.querySelector('.go-numbers')")
  await phone.press(byText(".go-number", NUMBER), `출석번호 ${NUMBER}`)
  if (!(await phone.waitFor(`location.pathname === '/take' && !!${PRIMARY}`))) throw new Error("둘째 세션에서 검사 화면이 열리지 않음")
  await sleep(500); await phone.press(PRIMARY, "시작할게요")
  for (const index of [0, 1]) {
    await phone.waitFor(`document.querySelector('.take-count')?.innerText === '${index + 1} / 7'`)
    await phone.press("document.querySelectorAll('.take-option input')[3]", `${index + 1}번 문항의 보기`); await phone.press(PRIMARY, "다음")
  }
  await phone.waitFor("document.querySelector('.take-count')?.innerText === '3 / 7'")
  await desk.waitFor(`(${ROW} ?? '').includes('답하는 중, 2 / 7문항')`, 15000)
  const named = await closeSession() // 답하는 학생이 있을 때의 물음
  check("'세션 닫기'는 아직 답하는 학생이 있으면 그 번호를 알리며 묻는다(없으면 번호 없이 묻는다)", !plain.includes("답하는 학생") && plain.startsWith("세션을 닫을까요?") && named.includes(`(${NUMBER}번)`) && named.includes("검사 화면도 닫힙니다"), { plain, named })
  const gone = await phone.waitFor(CODE_SCREEN, 25000) // 학생 기기에서는 아무것도 누르지 않는다. 검사 화면이 15초마다 서버에 묻는다
  const left = { gone, notice: await phone.lines(".take-body .form-error"), kept: await phone.evaluate(KEPT) }; if (gone) await size("세션이 닫힌 뒤")
  check("세션을 닫으면, 답하다 자리를 뜬 학생의 기기는 아무것도 누르지 않아도 검사 화면이 닫히고 그 기기에 표시가 남지 않는다", gone && (left.notice ?? "").startsWith("검사 시간이 끝났어요") && left.kept === false, { ...left, screen: await phone.lines(".take-body") })
  const LINK = "document.querySelector('.class-row[data-status=joined] a')"
  await desk.waitFor(`!!${LINK}`, 8000)
  const unfinished = { row: await row(), href: await desk.evaluate(`${LINK}?.getAttribute('href') ?? null`) }
  check("상담사 화면의 그 학생 줄은 '마치지 못함'이 되고 그 실시의 기록으로 이어진다", unfinished.row === `${NUMBER} / ${STUDENT.split(" ")[1]} / 마치지 못함, 2 / 7문항` && /^[/]runs[/][0-9]+$/.test(unfinished.href ?? ""), unfinished)
  if (unfinished.href === null) throw new Error("마치지 못한 학생의 줄에 기록으로 가는 링크가 없어 여기서 멈춥니다")
  // 상담사가 그 기록에서 '이어서 실시'로 마저 한다(상담사 PC의 화면 실시). 남은 다섯 문항은 0점짜리 보기로 답한다
  await desk.press(LINK, "마치지 못한 학생의 줄"); await desk.waitFor("location.pathname.startsWith('/runs/') && !!document.querySelector('.result-open')")
  const open = await desk.lines(".result-open")
  if (!(open ?? "").includes("이어서 실시")) { check("그 기록의 '이어서 실시'를 누르면 넘긴 답 다음 문항부터 이어지고, 끝까지 하면 결과가 나온다", false, { open }); throw new Error("마치지 못한 학급 실시의 기록에 '이어서 실시'가 없어 여기서 멈춥니다") }
  await desk.press(byText(".result-open .fill-button", "이어서 실시"), "이어서 실시")
  await desk.waitFor("location.pathname.endsWith('/take') && !!document.querySelector('.take-count')"); await sleep(500)
  const continued = await desk.lines(".take-count")
  for (const index of [2, 3, 4, 5, 6]) {
    await desk.waitFor(`document.querySelector('.take-count')?.innerText === '${index + 1} / 7'`)
    await desk.press("document.querySelectorAll('.take-option input')[0]", `${index + 1}번 문항의 보기`); await desk.press(PRIMARY, "다음")
  }
  await desk.waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
  await desk.press("document.querySelector('.take-exit')", "종료는 선생님만"); await desk.waitFor("!!document.querySelector('.take-password')")
  await desk.fill(".take-password", PASSWORD); await desk.press(PRIMARY, "확인"); await desk.waitFor("!!document.querySelector('.take-ended')")
  await desk.press(byText(".take-ended .take-primary", "결과 보기"), "결과 보기")
  const scored = await desk.waitFor("!location.pathname.endsWith('/take') && !!document.querySelector('.result-total-number')", 10000)
  const sum = await desk.lines(".result-total-number")
  check("그 기록의 '이어서 실시'를 누르면 넘긴 답 다음 문항부터 이어지고, 끝까지 하면 결과가 나온다", open === "실시 중, 2 / 7문항 / 이어서 실시" && continued === "3 / 7" && scored && sum === "6", { open, continued, scored, sum })

  // 코드를 넣지 않은 기기가 검사 화면의 주소를 바로 연 경우 (F23-k). 전에는 서버의 영어 문구만 보였다
  await phone.go("/take"); const direct = await phone.waitFor(CODE_SCREEN, 5000)
  const bare = await phone.lines(".take-body")
  check("코드 없이 검사 화면의 주소(/take)를 열면 코드를 넣는 화면으로 간다", direct && (bare ?? "").startsWith("선생님이 알려 준 코드를 넣어 주세요."), { path: await phone.evaluate("location.pathname"), screen: bare })

  const bad = sizes.filter((one) => one.overflow > 0 || one.small.length > 0)
  check(`학생 기기의 화면 ${sizes.length}곳(휴대폰 ${PHONE.width}x${PHONE.height}, 터치)이 옆으로 넘치지 않고, 누르는 곳은 높이 40px에 폭 24px 이상이다`, bad.length === 0, bad.map((one) => `${one.screen}: 넘침 ${one.overflow}px ${one.small.join(", ")}`).join(" | "))
  check("두 창 모두 화면 오류가 없다", desk.errors.length === 0 && phone.errors.length === 0, [...desk.errors, ...phone.errors].slice(0, 3))
  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
  await browser.send("Browser.close")
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally { await sleep(300); process.exit(process.exitCode ?? 0) }
