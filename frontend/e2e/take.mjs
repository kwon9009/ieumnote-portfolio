// 화면 실시 흐름 (F23-g): 학생이 보는 검사 화면을 처음부터 끝까지 사람처럼 눌러 본다. 기준에 못 미치면 종료 코드 1.
// 길 다섯을 차례로 간다. 모두 seed의 한 학생(류한결 3-3-21)에게 검사 시작 화면에서 '화면 실시'로 시작한다.
//  1. GAD-7: 안내, 문항 일곱, 검사 모드의 잠금과 이어서 하기(도중에 주소로 다른 화면에 가 본다), 마친 화면, 선생님 확인(틀린 비밀번호와 맞는 비밀번호), 결과의 총점
//  2. P4 Screener, 첫 질문에 '아니요': 문항을 묻지 않고 마치고, 그 실시가 기록으로 남는다(요구 사항 2026-11-16)
//  3. P4 Screener, 첫 질문에 '예': 문항 넷과 덧붙여 적는 말, 결과의 위험 구분
//  4. P4 Screener, '예'로 답하다가 첫 질문으로 돌아가 '아니요'로 바꿈: 앞서 한 답과 바꾼 기록이 남는다
//  5. GAD-7, '이 문항은 넘어갈게요'(F23-k): 건너뛴 문항으로 돌아가 답하기, 건너뛴 채로 이어서 하기, 마지막 문항을 건너뛰고 마치기, 결과의 '무응답'과 총점 없음
// 실시 다섯을 남긴다(위기 응답은 고르지 않아 알림은 생기지 않는다). seed 직후의 DB가 기준이고, 이 PC의 개발 서버에서만 돌린다.
import { spawn } from "node:child_process"
import { rmSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9370, BASE = process.env.BASE || "http://localhost:5173"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/take") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const STUDENT = "류한결 3-3-21" // 다른 자동 검사가 쓰지 않는 학생
const NOTE = "화면 실시 흐름 점검" // 덧붙여 적는 칸에 넣는 글
const STOPPED = "자해 생각 없다고 답함" // 첫 질문에 '아니요'라고 답한 실시의 이름(data/assessments/p4_screener.json의 gate.stop.label)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") { console.log("이 PC의 개발 서버에서만 돌립니다(실시 다섯을 남깁니다). BASE:", BASE); process.exit(1) } // heavy.mjs와 같은 규칙
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0; const pending = new Map(), errors = []
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`) }
const authed = (path) => `fetch(${JSON.stringify(path)}, { headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }).then((r) => r.json())`
const byText = (selector, text) => `[...document.querySelectorAll(${JSON.stringify(selector)})].find((el) => el.innerText.trim() === ${JSON.stringify(text)})`
const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
const lines = (selector) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); return el ? el.innerText.split(String.fromCharCode(10)).map((s) => s.trim()).filter(Boolean).join(' / ') : null })()`)

// 학생 검사 화면에서 쓰는 동작들
const pick = (label) => press(`${byText(".take-option", label)}?.querySelector('input')`, `보기 ${label}`) // 보기 하나를 고른다
const next = () => press("document.querySelector('.take-nav .take-primary')", "다음") // '시작할게요', '다음', '다 마쳤어요'
const previous = () => press(byText(".take-nav .link-button", "← 이전 문항"), "이전 문항")
const skip = () => press("document.querySelector('.take-skip')", "이 문항은 넘어갈게요")
const counted = (text) => waitFor(`document.querySelector('.take-count')?.innerText === ${JSON.stringify(text)}`) // 그 문항이 뜰 때까지
const look = () => evaluate(`({ count: document.querySelector('.take-count')?.innerText ?? null, question: document.querySelector('.take-question')?.innerText ?? null,
  options: [...document.querySelectorAll('.take-option')].map((o) => o.innerText.trim() + (o.querySelector('input').checked ? ' (고름)' : '')), skip: !!document.querySelector('.take-skip'),
  locked: document.querySelector('.take-nav .take-primary')?.disabled ?? null, button: document.querySelector('.take-nav .take-primary')?.innerText.trim() ?? null,
  followup: document.querySelector('.take-followup')?.innerText ?? null, menu: document.querySelectorAll('.app-nav, .app-header').length })`)

// 검사 시작 화면에서 학생과 검사를 고르고 '화면 실시'로 시작한다. 학생 검사 화면의 안내가 뜨면 돌아온다
async function start(assessment) {
  await go("/assess"); await waitFor("!!document.querySelector('.assess-start .student-search')")
  await fill(".assess-start .student-search", STUDENT.split(" ")[0])
  await waitFor(`!!${byText(".student-pick-list .choice-name", STUDENT)}`)
  await press(byText(".student-pick-list .choice-name", STUDENT), "학생 고르기"); await waitFor("!!document.querySelector('.picked-student')")
  await press(`${byText(".assess-start-columns .choice-name", assessment)}?.closest('.choice').querySelector('input')`, assessment)
  await press("[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('화면 실시'))?.querySelector('input')", "화면 실시")
  await press("document.querySelector('.assess-start button[type=submit]')", "검사 시작")
  if (!(await waitFor("location.pathname.endsWith('/take') && !!document.querySelector('.take-nav .take-primary')"))) throw new Error(`${assessment}: 학생 검사 화면이 열리지 않음`)
  await sleep(500) // 개발 서버에서는 화면이 문항을 두 번 불러와, 뜨자마자 누른 것이 두 번째 불러오기에 덮인다
}
// '종료는 선생님만'을 눌러 비밀번호를 넣는다. 맞으면 '검사 모드를 마쳤습니다'가 뜬다
async function unlock(password) {
  if (!(await evaluate("!!document.querySelector('.take-password')"))) { await press("document.querySelector('.take-exit')", "종료는 선생님만"); await waitFor("!!document.querySelector('.take-password')") }
  await fill(".take-password", password)
  await press("document.querySelector('.take-nav .take-primary')", "확인")
  await waitFor("!!document.querySelector('.take-ended') || !!document.querySelector('.take-body .form-error')")
}
// '결과 보기'로 결과 화면을 열어 구분, 총점, 문항 줄을 읽는다
async function result() {
  await press(byText(".take-ended .take-primary", "결과 보기"), "결과 보기")
  if (!(await waitFor("!location.pathname.endsWith('/take') && !!document.querySelector('.result-items .result-answer')"))) throw new Error("결과 화면이 열리지 않음")
  return evaluate(`({ category: document.querySelector('.result-category')?.innerText ?? null, total: document.querySelector('.result-total-number')?.innerText ?? null, small: document.querySelector('.result-small')?.innerText ?? null,
    rows: [...document.querySelectorAll('.result-items > li')].map((li) => ({ answer: li.querySelector('.result-answer').innerText.trim(), note: li.querySelector('.result-note-text')?.innerText ?? null, history: li.querySelector('.result-history')?.innerText ?? null })) })`)
}

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true }) // 검사 중에 화면을 떠나면 브라우저가 한 번 묻는다
    if (m.method === "Runtime.exceptionThrown") errors.push(JSON.stringify(m.params.exceptionDetails).slice(0, 200))
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
  await go("/login"); await waitFor("!!document.querySelector('input[type=email]')")
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await press("document.querySelector('button[type=submit]')", "로그인")
  if (!(await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')"))) throw new Error("로그인 뒤 홈이 안 열림")
  const student = (await evaluate(authed("/api/students"))).find((one) => `${one.name} ${one.display_code}` === STUDENT)
  if (!student) throw new Error(`seed의 학생이 없음: ${STUDENT}`)
  const history = async () => (await evaluate(authed(`/api/students/${student.id}/runs`))).runs
  const before = (await history()).length

  // 1. GAD-7: 처음부터 끝까지
  await start("GAD-7")
  const intro = { ...(await look()), text: await lines(".take-body") }
  check("화면 실시로 시작하면 학생 검사 화면이 안내부터 열린다(상담사 메뉴가 없고 문항 수를 알린다)", intro.menu === 0 && intro.text.includes("모두 7문항") && intro.button === "시작할게요", intro)
  await next(); await counted("1 / 7")
  const first = await look(), buttons = []
  for (const [index, option] of [1, 2, 0, 3, 1, 0, 2].entries()) { // 보기의 자리(0부터 3까지가 그대로 점수다): 더하면 9
    await counted(`${index + 1} / 7`)
    if (index === 3) { // 학생이 주소를 쳐서 상담사 화면으로 가 보려는 경우. 화면을 새로 불러오므로 저장한 문항 다음부터 이어져야 한다
      await go("/students")
      const returned = await waitFor("location.pathname.endsWith('/take') && !!document.querySelector('.take-nav .take-primary')")
      await sleep(500); const away = { returned, path: await evaluate("location.pathname"), ...(await look()) }
      check("검사 모드에서는 주소로 다른 화면에 가도 그 검사 화면으로 돌아온다", away.returned && away.menu === 0, away.path)
      check("돌아온 화면은 안내부터 다시 하지 않고 저장한 문항 다음부터 잇는다", away.count === "4 / 7" && away.locked === true, away)
      if (away.count !== "4 / 7") throw new Error("검사 화면이 4번 문항으로 이어지지 않아 여기서 멈춥니다")
    }
    await press(`document.querySelectorAll('.take-option input')[${option}]`, `GAD-7 ${index + 1}번`)
    buttons.push((await look()).button); await next()
  }
  check("문항은 하나씩 나오고, 고르기 전에는 '다음'이 잠겨 있고, 마지막 문항의 버튼은 '다 마쳤어요'", first.count === "1 / 7" && first.options.length === 4 && first.locked === true && buttons.join() === "다음,다음,다음,다음,다음,다음,다 마쳤어요", { first, buttons })
  await waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
  const done = await lines(".take-body")
  check("마친 화면에는 점수와 결과가 없다", done === "다 마쳤어요. 끝까지 해 줘서 고마워요. / 선생님께 다 했다고 알려 주세요.", done)
  await unlock("wrong-" + PASSWORD)
  const refused = { error: await lines(".take-body .form-error"), ended: await evaluate("!!document.querySelector('.take-ended')") }
  await unlock(PASSWORD)
  const ended = { text: await lines(".take-ended"), path: await evaluate("location.pathname"), shown: await evaluate("document.querySelectorAll('.result-summary, .result-items').length") }
  check("틀린 비밀번호로는 검사 모드가 끝나지 않고, 맞는 비밀번호로 끝내도 결과는 바로 뜨지 않는다", refused.error === "비밀번호가 맞지 않습니다." && refused.ended === false && ended.text.startsWith("검사 모드를 마쳤습니다") && ended.path.endsWith("/take") && ended.shown === 0, { refused, ended })
  const gad = await result()
  check("'결과 보기'로 연 결과의 총점이 고른 보기의 합이다", gad.total === "9" && gad.rows.length === 7, gad)

  // 2. P4 Screener, 첫 질문에 '아니요'
  await start("P4 Screener")
  const p4intro = await lines(".take-body")
  await next(); await waitFor("!!document.querySelector('.take-option')")
  const gate = await look()
  check("P4 Screener는 번호 없는 첫 질문부터 묻고 그 질문은 건너뛸 수 없다", p4intro.includes("한 문항씩 나와요.") && !p4intro.includes("모두") && gate.count === null && gate.question === "자신을 실제로 해치려는 생각을 한 적이 있습니까?" && gate.options.join() === "아니요,예" && gate.skip === false && gate.locked === true, { p4intro, gate })
  await pick("아니요"); await next()
  await waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
  const stoppedDone = await lines(".take-body")
  check("첫 질문에 '아니요'라고 답하면 문항을 묻지 않고 마치고, 학생이 보는 마친 화면은 다른 검사와 같다", stoppedDone === done, stoppedDone)
  await unlock(PASSWORD)
  const no = await result(), afterNo = await history()
  check("'아니요'라고 답한 실시도 기록으로 남는다(결과에 그 이름, 첫 질문의 응답, 네 문항은 '묻지 않음', 검사 이력에 한 줄)",
    no.category === STOPPED && no.rows.map((row) => row.answer).join() === "아니요,묻지 않음,묻지 않음,묻지 않음,묻지 않음" && afterNo.length === before + 2 && afterNo[0].band_label === STOPPED && afterNo[0].finished_at !== null, { no, runs: afterNo.length - before })

  // 3. P4 Screener, 첫 질문에 '예': 1번 아니요, 2번 예(적는 말), 3번 전혀 없다, 4번 예(적는 말). 원판의 Lower(낮은 위험)
  await start("P4 Screener")
  await next(); await waitFor("!!document.querySelector('.take-option')"); await pick("예"); await next()
  await counted("1 / 4"); const item1 = await look(); await pick("아니요"); await next()
  await counted("2 / 4"); const before2 = (await look()).followup; await pick("예"); await waitFor("!!document.querySelector('.take-followup')"); const item2 = await look(); await fill(".take-note", NOTE); await next()
  await counted("3 / 4"); const item3 = await look(); await pick("전혀 없다"); await next()
  await counted("4 / 4"); await pick("예"); await waitFor("!!document.querySelector('.take-followup')"); const item4 = await look(); await fill(".take-note", NOTE); await next()
  await waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
  check("첫 질문에 '예'라고 답하면 네 문항이 차례로 나오고, 2번과 4번에서 '예'를 고르면 덧붙여 적는 물음이 보인다",
    item1.options.join() === "아니요,예" && item3.options.join() === "전혀 없다,어느 정도 있다,매우 높다" && before2 === null && item2.followup === "어떤 방법을 생각했습니까?" && item4.followup === "무엇입니까?" && item4.button === "다 마쳤어요", { item1, before2, item2, item3, item4 })
  await unlock(PASSWORD)
  const yes = await result()
  check("결과의 위험 구분이 원판의 표대로 나오고, 적은 말이 그 문항의 줄에 보인다", yes.category === "낮은 위험" && yes.rows.map((row) => row.answer).join() === "예,아니요,예,전혀 없다,예" && yes.rows[2].note.includes(NOTE) && yes.rows[4].note.includes(NOTE) && yes.rows[1].note === null, yes)

  // 4. P4 Screener, '예'로 1번에 답한 뒤 첫 질문으로 돌아가 '아니요'로 바꾼다
  await start("P4 Screener")
  await next(); await waitFor("!!document.querySelector('.take-option')"); await pick("예"); await next()
  await counted("1 / 4"); await pick("예"); await next(); await counted("2 / 4")
  await previous(); await counted("1 / 4"); const again1 = await look()
  await previous(); await waitFor("!document.querySelector('.take-count') && !!document.querySelector('.take-option')"); const againGate = await look()
  await pick("아니요"); await next()
  await waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
  await unlock(PASSWORD)
  const changed = await result(), after = await history()
  check("문항에 답하다가 첫 질문으로 돌아가면 앞서 고른 답이 보이고, '아니요'로 바꾼 실시에는 앞서 한 답과 바꾼 기록이 남는다",
    again1.options.join() === "아니요,예 (고름)" && againGate.options.join() === "아니요,예 (고름)" && changed.category === STOPPED && changed.rows.map((row) => row.answer).join() === "아니요,예,묻지 않음,묻지 않음,묻지 않음"
    && (changed.rows[0].history ?? "").includes("예") && after.length === before + 4, { again1: again1.options, againGate: againGate.options, changed, runs: after.length - before })

  // 5. GAD-7, 건너뛰기 (F23-k): 1번은 보기를 골랐다가 건너뛰고 돌아가서 답한다. 2번과 마지막 7번은 건너뛴 채로 마친다
  await start("GAD-7")
  await next(); await counted("1 / 7")
  await press("document.querySelectorAll('.take-option input')[1]", "GAD-7 1번"); const chosen = await look()
  await skip(); await counted("2 / 7"); await previous(); await counted("1 / 7"); const emptied = await look()
  check("'이 문항은 넘어갈게요'를 누르면 골라 둔 보기를 지우고 다음 문항으로 넘어간다(돌아가 보면 고른 것이 없고 '다음'이 잠겨 있다)",
    chosen.skip === true && chosen.options.filter((option) => option.endsWith("(고름)")).length === 1 && emptied.options.every((option) => !option.endsWith("(고름)")) && emptied.locked === true, { chosen: chosen.options, emptied })
  await press("document.querySelectorAll('.take-option input')[2]", "GAD-7 1번 다시"); await next(); await counted("2 / 7")
  await skip(); await counted("3 / 7")
  await go("/students") // 화면을 새로 불러온다. 건너뛴 2번도 저장한 문항이므로 3번부터 이어져야 한다
  await waitFor("location.pathname.endsWith('/take') && !!document.querySelector('.take-nav .take-primary')"); await sleep(500)
  const reopened = await look()
  if (reopened.count !== "3 / 7") { check("건너뛴 문항도 저장되어, 새로 불러오면 그 다음 문항부터 이어진다", false, reopened); throw new Error("검사 화면이 3번 문항으로 이어지지 않아 여기서 멈춥니다") }
  for (const index of [2, 3, 4, 5]) { await counted(`${index + 1} / 7`); await press("document.querySelectorAll('.take-option input')[0]", `GAD-7 ${index + 1}번`); await next() }
  await counted("7 / 7"); const lastItem = await look(); await skip()
  await waitFor("!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')")
  const skippedDone = await lines(".take-body")
  check("건너뛴 문항도 저장되어 새로 불러오면 그 다음 문항부터 이어지고, 마지막 문항을 건너뛰어도 검사를 마친다", reopened.count === "3 / 7" && lastItem.button === "다 마쳤어요" && lastItem.locked === true && skippedDone === done, { reopened: reopened.count, lastItem, skippedDone })
  await unlock(PASSWORD)
  const skipped = await result(), last = await history()
  check("결과에서 건너뛴 문항은 '무응답', 돌아가서 답한 문항은 그 답과 바꾼 기록으로 보이고, 총점은 내지 않는다(GAD-7은 무응답 규칙이 없어 한 문항만 건너뛰어도 총점이 없다)",
    skipped.total === null && skipped.small === "총점 없음, 무응답 2개" && skipped.rows.map((row) => row.answer).join() === "2주 중 절반 이상 방해 받았다,무응답,전혀 방해 받지 않았다,전혀 방해 받지 않았다,전혀 방해 받지 않았다,전혀 방해 받지 않았다,무응답"
    && (skipped.rows[0].history ?? "").includes("무응답") && last.length === before + 5, { skipped, runs: last.length - before })
  check("이 흐름에서 위기 알림이 생기지 않았고 화면 오류가 없다", last.slice(0, 5).every((run) => run.alert_level === null) && errors.length === 0, { alerts: last.slice(0, 5).map((run) => run.alert_level), errors: errors.slice(0, 3) })
  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally { try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ } process.exit(process.exitCode ?? 0) }
