// 1단계 완료 기준 — 하루치 업무 시나리오를 상담사처럼 클릭만으로 끝까지:
// 로그인 → 홈 띠의 미확인 위기 알림 확인 → 띠의 학생 코드로 케이스 → 상담일지 작성 → 다른 학생에게 PHQ-A(종이) 실시 · 채점 → 결과 확인 → 로그아웃.
// 단계마다 누른 횟수를 센다. 모든 이동은 화면의 링크 · 단추로만(주소 직접 입력 없음).
import { spawn } from "node:child_process"
import { writeFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9360, BASE = process.env.BASE || "http://localhost:5173", PROFILE = resolve(process.env.PROFILE || "e2e/profiles/" + (process.env.PROFILE_NAME || "default")), OUT = process.env.OUT || "e2e/out" // 절대 경로로 — 상대 경로를 주면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호 — 시연 서버는 DEMO_PASSWORD=… 로
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((resolve) => { const n = ++id; pending.set(n, resolve); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype; const set = Object.getOwnPropertyDescriptor(proto, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })); })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(url) { await send("Page.navigate", { url }); await sleep(250); await waitFor("document.readyState === 'complete'") }
async function shot(name) { await sleep(400); const s = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(`${OUT}/${name}`, Buffer.from(s.result.data, "base64")) }
async function press(key) { const [code, vk] = [`Digit${key}`, 48 + Number(key)]; await send("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: vk, text: key }); await send("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: vk }); await sleep(30) }
let clicks = 0
const steps = []
async function click(selectorOrFinder, label) {
  const ok = await evaluate(`(() => { const el = ${selectorOrFinder}; if (!el) return false; el.click(); return true })()`)
  if (!ok) throw new Error(`클릭할 것을 못 찾음: ${label}`)
  clicks += 1
}
const step = (name, info) => { steps.push({ name, clicks, info }); console.log(`${String(clicks).padStart(2)}회  ${name.padEnd(26)} ${typeof info === "string" ? info : JSON.stringify(info)}`) }
const byText = (selector, text) => `[...document.querySelectorAll(${JSON.stringify(selector)})].find((el) => el.textContent.trim() === ${JSON.stringify(text)})`
try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다 — EDGE(${EDGE}) · PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true })
    if (m.method === "Runtime.exceptionThrown") console.log("  [page exception]", JSON.stringify(m.params.exceptionDetails).slice(0, 300))
    if (m.method === "Runtime.consoleAPICalled" && (m.params.type === "error" || m.params.type === "warning")) console.log("  [console]", JSON.stringify(m.params.args).slice(0, 300))
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })

  // 1. 로그인
  await go(`${BASE}/login`); await waitFor("!!document.querySelector('input[type=email]')"); await sleep(400)
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await click("document.querySelector('button[type=submit]')", "로그인")
  if (!await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')", 8000)) throw new Error("로그인 뒤 홈이 안 열림")
  step("로그인 → 홈", { path: await evaluate("location.pathname") })

  // 2. 띠의 미확인 위기 알림 확인
  const bandText = await evaluate("document.querySelector('.crisis-band-text')?.innerText.replace(/\\s+/g, ' ')")
  await click("document.querySelector('.crisis-band .ack-button')", "띠 확인")
  await waitFor("!document.querySelector('.crisis-band')", 6000)
  // 확인한 알림은 헤더 '알림' 창에 남는다(홈엔 알림 내역이 없다 — 결정 60): 창을 열어 그 줄을 읽고 닫는다
  await click("document.querySelector('.alerts-button')", "헤더 알림")
  await waitFor("!!document.querySelector('.alerts-panel .alert-item')", 6000)
  const ackedLine = await evaluate("[...document.querySelectorAll('.alerts-panel .alert-item')].find((li) => li.dataset.acked === 'true')?.querySelector('.alert-when')?.textContent")
  await click("document.querySelector('.alerts-panel .modal-close')", "알림 창 닫기")
  step("띠에서 위기 알림 확인", { was: bandText, bandGone: await evaluate("!document.querySelector('.crisis-band')"), ackedLine })

  // 3. 그 학생 케이스 열기 — 홈엔 표가 없으니(결정 60) 메뉴 '학생 목록'의 표에서, 학생 코드는 케이스로
  await click(byText(".app-nav a", "학생 목록"), "메뉴 학생 목록")
  await waitFor("location.pathname === '/students' && document.querySelectorAll('.students .student-table tbody tr').length > 0")
  await click(byText(".students td.student-name a", "강하루"), "표의 학생 이름")  // F18-g: 이름 칸이 링크
  await waitFor("/^\\/cases\\/\\d+$/.test(location.pathname) && !!document.querySelector('.notes-head button')")
  await click("[...document.querySelectorAll('.notes-head button')].find((b) => b.textContent.trim() === '상담일지 추가')", "상담일지 추가 창") // 결정 69: 양식은 창으로
  await waitFor("!!document.querySelector('.note-form textarea')")
  step("케이스 열기", { path: await evaluate("location.pathname"), head: await evaluate("document.querySelector('.case-head h2')?.textContent") })

  // 4. 상담일지 작성 (일시는 기본값)
  await fill(".note-form textarea", "하루 시나리오 점검 — 오늘 상담 내용.")
  await click("document.querySelector('.note-form button[type=submit]')", "일지 저장")
  await waitFor("[...document.querySelectorAll('.note-content')].some((p) => p.textContent.includes('하루 시나리오 점검'))")
  step("상담일지 작성", { count: await evaluate("document.querySelectorAll('.note-list:not(#discarded-notes) > li.note').length") })

  // 5. 다른 학생에게 PHQ-A (종이) — 케이스 화면의 '검사 시작'은 이 학생용이라, 메뉴 '검사 시작'에서 다른 학생을 고른다
  await click(byText(".app-nav a", "개인 검사"), "메뉴 개인 검사")
  await waitFor("location.pathname === '/assess' && !!document.querySelector('.assess-start .student-search')")
  await fill(".assess-start .student-search", "서도담") // 이름을 쳐야 목록이 나온다 (F22-e): 학생이 옆에서 보는 화면에 명단을 늘어놓지 않는다
  await waitFor(`!!${byText(".student-pick-list .choice-name", "서도담 3-2-12")}`)
  await click(byText(".student-pick-list .choice-name", "서도담 3-2-12"), "학생 고르기")
  await waitFor("!!document.querySelector('.picked-student')")
  await click("[...document.querySelectorAll('.assess-start-columns fieldset')[0].querySelectorAll('.choice')].find((row) => row.querySelector('.choice-name').textContent === 'PHQ-A')", "PHQ-A")
  await click("[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('종이 실시'))", "종이 실시")
  await waitFor("!!document.querySelector('.assess-start-date input')")
  await click("document.querySelector('.assess-start button[type=submit]')", "응답 입력 시작")
  await waitFor("/^\\/runs\\/\\d+\\/paper$/.test(location.pathname) && !!document.querySelector('.paper-row[role=radiogroup]')")
  await sleep(300)
  for (const key of ["1", "1", "0", "2", "1", "0", "1", "1", "1"]) await press(key) // 9번(자해 생각)에 '며칠 동안': 위기 응답이라 결과의 알림 줄에 '확인' 버튼이 생긴다 (F24-a)
  await click("document.querySelector('.paper-submit')", "채점")
  await waitFor("/^\\/runs\\/\\d+$/.test(location.pathname) && !!document.querySelector('.result-summary')")
  step("다른 학생 PHQ-A 종이 실시 · 채점", { path: await evaluate("location.pathname"), total: await evaluate("document.querySelector('.result-total')?.innerText.replace(/\\s+/g, ' ')") })

  // 5-b. 같은 학생에게 P4 Screener (면담형 검사, F23-a). 결과 화면의 알림 줄에는 '단계, 미확인'과 줄 끝의 '확인' 버튼 하나만 있다(F24-a, 결정 136: 면담으로 가는 버튼을 뺐다).
  // 그래서 메뉴 '검사 시작'에서 같은 학생과 P4 Screener를 고른다.
  // 응답 입력 화면에서 먼저 묻는 질문에 '예'를 고르면 네 문항이 열린다(F23-e). 문항마다 보기를 눌러 고르고 채점한 뒤 결과의 위험 구분을 본다
  await waitFor("!!document.querySelector('.result-alerts li')")
  const alertRow = await evaluate("(() => { const li = document.querySelector('.result-alerts li'); return { buttons: [...li.querySelectorAll('button, a')].map((el) => el.innerText.trim()).join(), last: li.lastElementChild.className, text: li.querySelector('.result-alert-level')?.textContent ?? '' } })()")
  if (alertRow.buttons !== "확인" || !alertRow.last.includes("ack-button") || !alertRow.text.endsWith(", 미확인")) throw new Error(`결과 화면의 알림 줄이 '단계, 미확인'과 줄 끝의 '확인' 버튼 하나가 아님: ${JSON.stringify(alertRow)}`)
  await click(byText(".app-nav a", "개인 검사"), "메뉴 개인 검사")
  await waitFor("location.pathname === '/assess' && !!document.querySelector('.assess-start .student-search')")
  await fill(".assess-start .student-search", "서도담")
  await waitFor(`!!${byText(".student-pick-list .choice-name", "서도담 3-2-12")}`)
  await click(byText(".student-pick-list .choice-name", "서도담 3-2-12"), "학생 고르기")
  await waitFor("!!document.querySelector('.picked-student')")
  await click("[...document.querySelectorAll('.assess-start-columns fieldset')[0].querySelectorAll('.choice')].find((row) => row.querySelector('.choice-name').textContent === 'P4 Screener')", "P4 Screener")
  await click("[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('종이 실시'))", "종이 실시") // 화면 실시도 되는 검사다(F23-e). 이 시나리오는 상담사가 묻고 입력하는 길로 간다
  await waitFor("!!document.querySelector('.assess-start-date input')")
  const preset = await evaluate("({ student: document.querySelector('.picked-student')?.innerText.trim(), assessment: [...document.querySelectorAll('.assess-start-columns fieldset')[0].querySelectorAll('.choice')].find((row) => row.querySelector('input').checked)?.querySelector('.choice-name').textContent })")
  if (preset.assessment !== "P4 Screener" || !preset.student.includes("서도담")) throw new Error(`검사 시작 화면에 학생과 검사가 골라져 있지 않음: ${JSON.stringify(preset)}`)
  await click("document.querySelector('.assess-start button[type=submit]')", "응답 입력 시작")
  await waitFor("location.pathname.endsWith('/paper') && document.querySelectorAll('.interview-item').length === 1") // 처음에는 먼저 묻는 질문만 보인다
  await sleep(300) // 위의 종이 응답 단계와 같다: 개발 서버에서는 화면이 문항을 두 번 불러와, 뜨자마자 누른 것이 두 번째 불러오기에 덮인다
  await click("document.querySelector('.interview-item').querySelectorAll('.interview-option input')[1]", "P4 첫 질문에 예")
  if (!(await waitFor("document.querySelectorAll('.interview-item').length === 5"))) throw new Error("먼저 묻는 질문에 '예'를 골라도 네 문항이 열리지 않음")
  for (const [item, option] of [[1, 1], [2, 0], [3, 0], [4, 1]]) { // 1번 예, 2번 아니요, 3번 전혀 없다, 4번 예: 원판의 Lower(낮은 위험)
    await click(`document.querySelectorAll('.interview-item')[${item}].querySelectorAll('.interview-option input')[${option}]`, `P4 ${item}번`)
  }
  await click("document.querySelector('.paper-submit')", "채점")
  await waitFor("!!document.querySelector('.result-category')")
  const category = await evaluate("document.querySelector('.result-category').innerText")
  if (category !== "낮은 위험") throw new Error(`P4 Screener의 위험 구분이 다름: ${category}`)
  step("같은 학생 P4 Screener 응답 입력과 채점", { path: await evaluate("location.pathname"), category })

  // 6. 결과를 확인하고 머리의 학생 코드로 케이스에 간다. 검사 이력의 맨 위 줄이 방금 한 면담이다
  const resultHead = await evaluate("document.querySelector('.result-when')?.textContent")
  await click("document.querySelector('.result-student')", "결과 머리의 학생 코드")
  await waitFor("/^\\/cases\\/\\d+$/.test(location.pathname) && !!document.querySelector('.history-row:not(.history-head)')")
  step("결과에서 케이스로", { when: resultHead, path: await evaluate("location.pathname"), latestRow: await evaluate("[...document.querySelector('.history-row:not(.history-head)').querySelectorAll(':scope > span')].map((s) => s.textContent.trim())") })
  await shot("scenario-case.png")

  // 7. 로그아웃
  await click(byText(".account button", "로그아웃"), "로그아웃") // 머리말 첫 단추는 '알림'(F2) — 글자로 찾는다
  if (!(await waitFor("location.pathname === '/login'"))) throw new Error("로그아웃 뒤 로그인 화면으로 가지 않음") // F2 뒤 '알림'을 눌러도 통과하던 단계
  step("로그아웃", { path: await evaluate("location.pathname") })
  console.log(`\n합계 ${clicks}회 클릭, 키 입력 9회(종이 응답), 글 입력 5칸(이메일, 비밀번호, 일지, 학생 찾기 두 번)`)
} catch (err) {
  console.error(err)
  process.exitCode = 1 // 실패하면 종료 코드 1 — CI · 사람이 알아채게
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? 0) }
