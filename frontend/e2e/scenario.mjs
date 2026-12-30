// 상담사의 하루 업무를 주소를 입력하지 않고 클릭만으로 끝까지 한다. 단계마다 누른 횟수를 센다
import { PASSWORD, byText, fail, finish, launch, sleep } from "./browser.mjs"

const browser = await launch()
const page = await browser.firstPage()
const { send, evaluate, waitFor, fill, press, shot } = page

async function pressKey(key) {
  const digit = { key, code: `Digit${key}`, windowsVirtualKeyCode: 48 + Number(key) }
  await send("Input.dispatchKeyEvent", { type: "keyDown", text: key, ...digit })
  await send("Input.dispatchKeyEvent", { type: "keyUp", ...digit })
  await sleep(30)
}
let clicks = 0
async function click(finder, label) {
  await press(finder, label)
  clicks += 1
}
function step(name, info) {
  console.log(`${String(clicks).padStart(2)}회  ${name.padEnd(26)} ${JSON.stringify(info)}`)
}

try {
  // 1. 로그인
  await page.go("/login")
  await waitFor("!!document.querySelector('input[type=email]')")
  await fill("input[type=email]", "seoyeon@school.kr")
  await fill("input[type=password]", PASSWORD)
  await click("document.querySelector('button[type=submit]')", "로그인")
  if (!(await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')")))
    throw new Error("로그인 뒤 홈이 안 열림")
  step("로그인", { path: await evaluate("location.pathname") })

  // 2. 위기 알림 확인
  const bandText = await evaluate(
    "document.querySelector('.crisis-band-text')?.innerText.replace(/\\s+/g, ' ')",
  )
  await click("document.querySelector('.crisis-band .ack-button')", "띠 확인")
  await waitFor("!document.querySelector('.crisis-band')", 6000)
  // 확인한 알림은 알림 창에 남는다
  await click("document.querySelector('.alerts-button')", "헤더 알림")
  await waitFor("!!document.querySelector('.alerts-panel .alert-item')", 6000)
  const ackedLine = await evaluate(
    "[...document.querySelectorAll('.alerts-panel .alert-item')].find((li) => li.dataset.acked === 'true')?.querySelector('.alert-when')?.textContent",
  )
  await click("document.querySelector('.alerts-panel .modal-close')", "알림 창 닫기")
  step("띠에서 위기 알림 확인", {
    was: bandText,
    bandGone: await evaluate("!document.querySelector('.crisis-band')"),
    ackedLine,
  })

  // 3. 그 학생의 케이스 열기
  await click(byText(".app-nav a", "학생 목록"), "메뉴 학생 목록")
  await waitFor(
    "location.pathname === '/students' && document.querySelectorAll('.students .student-table tbody tr').length > 0",
  )
  await click(byText(".students td.student-name a", "강하루"), "표의 학생 이름")
  await waitFor(
    "/^\\/cases\\/\\d+$/.test(location.pathname) && !!document.querySelector('.notes-head button')",
  )
  await click(
    "[...document.querySelectorAll('.notes-head button')].find((b) => b.textContent.trim() === '상담일지 추가')",
    "상담일지 추가 창",
  )
  await waitFor("!!document.querySelector('.note-form textarea')")
  step("케이스 열기", {
    path: await evaluate("location.pathname"),
    head: await evaluate("document.querySelector('.case-head h2')?.textContent"),
  })

  // 4. 상담일지 작성
  await fill(".note-form textarea", "하루 시나리오 점검: 오늘 상담 내용.")
  await click("document.querySelector('.note-form button[type=submit]')", "일지 저장")
  await waitFor(
    "[...document.querySelectorAll('.note-content')].some((p) => p.textContent.includes('하루 시나리오 점검'))",
  )
  step("상담일지 작성", {
    count: await evaluate(
      "document.querySelectorAll('.note-list:not(#discarded-notes) > li.note').length",
    ),
  })

  // 5. 다른 학생에게 PHQ-A(종이) 실시
  await click(byText(".app-nav a", "개인 검사"), "메뉴 개인 검사")
  await waitFor(
    "location.pathname === '/assess' && !!document.querySelector('.assess-start .student-search')",
  )
  await fill(".assess-start .student-search", "서도담")
  await waitFor(`!!${byText(".student-pick-list .choice-name", "서도담 3-2-12")}`)
  await click(byText(".student-pick-list .choice-name", "서도담 3-2-12"), "학생 고르기")
  await waitFor("!!document.querySelector('.picked-student')")
  await click(
    "[...document.querySelectorAll('.assess-start-columns fieldset')[0].querySelectorAll('.choice')].find((row) => row.querySelector('.choice-name').textContent === 'PHQ-A')",
    "PHQ-A",
  )
  await click(
    "[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('종이 실시'))",
    "종이 실시",
  )
  await waitFor("!!document.querySelector('.assess-start-date input')")
  await click("document.querySelector('.assess-start button[type=submit]')", "응답 입력 시작")
  await waitFor(
    "/^\\/runs\\/\\d+\\/paper$/.test(location.pathname) && !!document.querySelector('.paper-row[role=radiogroup]')",
  )
  await sleep(300)
  // 9번 문항에 답해 위기 알림이 생기게 한다
  for (const key of ["1", "1", "0", "2", "1", "0", "1", "1", "1"]) await pressKey(key)
  await click("document.querySelector('.paper-submit')", "채점")
  await waitFor(
    "/^\\/runs\\/\\d+$/.test(location.pathname) && !!document.querySelector('.result-summary')",
  )
  step("다른 학생 PHQ-A 종이 실시와 채점", {
    path: await evaluate("location.pathname"),
    total: await evaluate(
      "document.querySelector('.result-total')?.innerText.replace(/\\s+/g, ' ')",
    ),
  })

  await waitFor("!!document.querySelector('.result-alerts li')")
  const alertRow = await evaluate(
    "(() => { const li = document.querySelector('.result-alerts li'); return { buttons: [...li.querySelectorAll('button, a')].map((el) => el.innerText.trim()).join(), last: li.lastElementChild.className, text: li.querySelector('.result-alert-level')?.textContent ?? '' } })()",
  )
  if (
    alertRow.buttons !== "확인" ||
    !alertRow.last.includes("ack-button") ||
    !alertRow.text.endsWith(", 미확인")
  )
    throw new Error(
      `결과 화면의 알림 줄이 '단계, 미확인'과 줄 끝의 '확인' 버튼 하나가 아님: ${JSON.stringify(alertRow)}`,
    )

  // 6. 결과 확인
  const resultHead = await evaluate("document.querySelector('.result-when')?.textContent")
  await click("document.querySelector('.result-student')", "결과 머리의 학생 코드")
  await waitFor(
    "/^\\/cases\\/\\d+$/.test(location.pathname) && !!document.querySelector('.history-row:not(.history-head)')",
  )
  step("결과에서 케이스로", {
    when: resultHead,
    path: await evaluate("location.pathname"),
    latestRow: await evaluate(
      "[...document.querySelector('.history-row:not(.history-head)').querySelectorAll(':scope > span')].map((s) => s.textContent.trim())",
    ),
  })
  await shot("scenario-case.png")

  // 7. 로그아웃
  await click(byText(".account button", "로그아웃"), "로그아웃")
  if (!(await waitFor("location.pathname === '/login'")))
    throw new Error("로그아웃 뒤 로그인 화면으로 가지 않음")
  step("로그아웃", { path: await evaluate("location.pathname") })
  console.log(
    `\n합계 ${clicks}회 클릭, 키 입력 9회(종이 응답), 글 입력 4칸(이메일, 비밀번호, 일지, 학생 찾기)`,
  )
} catch (err) {
  fail(err)
} finally {
  await finish(browser)
}
