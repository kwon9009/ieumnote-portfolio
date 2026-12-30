// 상담실 PC에서 학생이 보는 검사 화면을 처음부터 끝까지 검사한다
import { PASSWORD, byText, check, fail, finish, launch, localOnly, sleep } from "./browser.mjs"

const STUDENT = "류한결 3-3-21" // 다른 검사 스크립트가 쓰지 않는 학생

localOnly("실시 둘을 남깁니다")

const browser = await launch()
const page = await browser.firstPage()
const { evaluate, waitFor, go, fill, press, lines, api, errors } = page

const next = () => press("document.querySelector('.take-nav .take-primary')", "다음")
const previous = () => press(byText(".take-nav .link-button", "← 이전 문항"), "이전 문항")
const skip = () => press("document.querySelector('.take-skip')", "이 문항은 넘어갈게요")
const counted = (text) =>
  waitFor(`document.querySelector('.take-count')?.innerText === ${JSON.stringify(text)}`)
const look = () =>
  evaluate(`({ count: document.querySelector('.take-count')?.innerText ?? null, question: document.querySelector('.take-question')?.innerText ?? null,
  options: [...document.querySelectorAll('.take-option')].map((o) => o.innerText.trim() + (o.querySelector('input').checked ? ' (고름)' : '')), skip: !!document.querySelector('.take-skip'),
  locked: document.querySelector('.take-nav .take-primary')?.disabled ?? null, button: document.querySelector('.take-nav .take-primary')?.innerText.trim() ?? null,
  menu: document.querySelectorAll('.app-nav, .app-header').length })`)

async function start(assessment) {
  await go("/assess")
  await waitFor("!!document.querySelector('.assess-start .student-search')")
  await fill(".assess-start .student-search", STUDENT.split(" ")[0])
  await waitFor(`!!${byText(".student-pick-list .choice-name", STUDENT)}`)
  await press(byText(".student-pick-list .choice-name", STUDENT), "학생 고르기")
  await waitFor("!!document.querySelector('.picked-student')")
  await press(
    `${byText(".assess-start-columns .choice-name", assessment)}?.closest('.choice').querySelector('input')`,
    assessment,
  )
  await press(
    "[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('화면 실시'))?.querySelector('input')",
    "화면 실시",
  )
  await press("document.querySelector('.assess-start button[type=submit]')", "검사 시작")
  if (
    !(await waitFor(
      "location.pathname.endsWith('/take') && !!document.querySelector('.take-nav .take-primary')",
    ))
  )
    throw new Error(`${assessment}: 학생 검사 화면이 열리지 않음`)
  await sleep(500) // 개발 서버는 StrictMode라 문항을 두 번 불러온다
}
async function unlock(password) {
  if (!(await evaluate("!!document.querySelector('.take-password')"))) {
    await press("document.querySelector('.take-exit')", "종료는 선생님만")
    await waitFor("!!document.querySelector('.take-password')")
  }
  await fill(".take-password", password)
  await press("document.querySelector('.take-nav .take-primary')", "확인")
  await waitFor(
    "!!document.querySelector('.take-ended') || !!document.querySelector('.take-body .form-error')",
  )
}
async function result() {
  await press(byText(".take-ended .take-primary", "결과 보기"), "결과 보기")
  if (
    !(await waitFor(
      "!location.pathname.endsWith('/take') && !!document.querySelector('.result-items .result-answer')",
    ))
  )
    throw new Error("결과 화면이 열리지 않음")
  return evaluate(`({ category: document.querySelector('.result-category')?.innerText ?? null, total: document.querySelector('.result-total-number')?.innerText ?? null, small: document.querySelector('.result-small')?.innerText ?? null,
    rows: [...document.querySelectorAll('.result-items > li')].map((li) => ({ answer: li.querySelector('.result-answer').innerText.trim(), note: li.querySelector('.result-note-text')?.innerText ?? null, history: li.querySelector('.result-history')?.innerText ?? null })) })`)
}

try {
  await page.login()
  const student = (await api("GET", "/api/students")).body.find(
    (one) => `${one.name} ${one.display_code}` === STUDENT,
  )
  if (!student) throw new Error(`seed의 학생이 없음: ${STUDENT}`)
  const history = async () => (await api("GET", `/api/students/${student.id}/runs`)).body.runs
  const before = (await history()).length

  // 1. 끝까지 답하기
  await start("GAD-7")
  const intro = { ...(await look()), text: await lines(".take-body") }
  check(
    "화면 실시로 시작하면 학생 검사 화면이 안내부터 열린다(상담사 메뉴가 없고 문항 수를 알린다)",
    intro.menu === 0 && intro.text.includes("모두 7문항") && intro.button === "시작할게요",
    intro,
  )
  await next()
  await counted("1 / 7")
  const first = await look()
  const buttons = []
  for (const [index, option] of [1, 2, 0, 3, 1, 0, 2].entries()) {
    // 보기의 순서가 그대로 점수다
    await counted(`${index + 1} / 7`)
    if (index === 3) {
      // 학생이 주소로 상담사 화면에 가려는 경우. 돌아와서 이어져야 한다
      await go("/students")
      const returned = await waitFor(
        "location.pathname.endsWith('/take') && !!document.querySelector('.take-nav .take-primary')",
      )
      await sleep(500)
      const away = { returned, path: await evaluate("location.pathname"), ...(await look()) }
      check(
        "검사 모드에서는 주소로 다른 화면에 가도 그 검사 화면으로 돌아온다",
        away.returned && away.menu === 0,
        away.path,
      )
      check(
        "돌아온 화면은 안내부터 다시 하지 않고 저장한 문항 다음부터 잇는다",
        away.count === "4 / 7" && away.locked === true,
        away,
      )
      if (away.count !== "4 / 7")
        throw new Error("검사 화면이 4번 문항으로 이어지지 않아 여기서 멈춥니다")
    }
    await press(
      `document.querySelectorAll('.take-option input')[${option}]`,
      `GAD-7 ${index + 1}번`,
    )
    buttons.push((await look()).button)
    await next()
  }
  check(
    "문항은 하나씩 나오고, 고르기 전에는 '다음'이 잠겨 있고, 마지막 문항의 버튼은 '다 마쳤어요'",
    first.count === "1 / 7" &&
      first.options.length === 4 &&
      first.locked === true &&
      buttons.join() === "다음,다음,다음,다음,다음,다음,다 마쳤어요",
    { first, buttons },
  )
  await waitFor(
    "!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')",
  )
  const done = await lines(".take-body")
  check(
    "마친 화면에는 점수와 결과가 없다",
    done === "다 마쳤어요. 끝까지 해 줘서 고마워요. / 선생님께 다 했다고 알려 주세요.",
    done,
  )
  await unlock("wrong-" + PASSWORD)
  const refused = {
    error: await lines(".take-body .form-error"),
    ended: await evaluate("!!document.querySelector('.take-ended')"),
  }
  await unlock(PASSWORD)
  const ended = {
    text: await lines(".take-ended"),
    path: await evaluate("location.pathname"),
    shown: await evaluate("document.querySelectorAll('.result-summary, .result-items').length"),
  }
  check(
    "틀린 비밀번호로는 검사 모드가 끝나지 않고, 맞는 비밀번호로 끝내도 결과는 바로 뜨지 않는다",
    refused.error === "비밀번호가 맞지 않습니다." &&
      refused.ended === false &&
      ended.text.startsWith("검사 모드를 마쳤습니다") &&
      ended.path.endsWith("/take") &&
      ended.shown === 0,
    { refused, ended },
  )
  const gad = await result()
  check(
    "'결과 보기'로 연 결과의 총점이 고른 보기의 합이다",
    gad.total === "9" && gad.rows.length === 7,
    gad,
  )

  // 2. 건너뛰기
  await start("GAD-7")
  await next()
  await counted("1 / 7")
  await press("document.querySelectorAll('.take-option input')[1]", "GAD-7 1번")
  const chosen = await look()
  await skip()
  await counted("2 / 7")
  await previous()
  await counted("1 / 7")
  const emptied = await look()
  check(
    "'이 문항은 넘어갈게요'를 누르면 골라 둔 보기를 지우고 다음 문항으로 넘어간다(돌아가 보면 고른 것이 없고 '다음'이 잠겨 있다)",
    chosen.skip === true &&
      chosen.options.filter((option) => option.endsWith("(고름)")).length === 1 &&
      emptied.options.every((option) => !option.endsWith("(고름)")) &&
      emptied.locked === true,
    { chosen: chosen.options, emptied },
  )
  await press("document.querySelectorAll('.take-option input')[2]", "GAD-7 1번 다시")
  await next()
  await counted("2 / 7")
  await skip()
  await counted("3 / 7")
  await go("/students")
  await waitFor(
    "location.pathname.endsWith('/take') && !!document.querySelector('.take-nav .take-primary')",
  )
  await sleep(500)
  const reopened = await look()
  if (reopened.count !== "3 / 7") {
    check("건너뛴 문항도 저장되어, 새로 불러오면 그 다음 문항부터 이어진다", false, reopened)
    throw new Error("검사 화면이 3번 문항으로 이어지지 않아 여기서 멈춥니다")
  }
  for (const index of [2, 3, 4, 5]) {
    await counted(`${index + 1} / 7`)
    await press("document.querySelectorAll('.take-option input')[0]", `GAD-7 ${index + 1}번`)
    await next()
  }
  await counted("7 / 7")
  const lastItem = await look()
  await skip()
  await waitFor(
    "!document.querySelector('.take-option') && !!document.querySelector('.take-body .take-text')",
  )
  const skippedDone = await lines(".take-body")
  check(
    "건너뛴 문항도 저장되어 새로 불러오면 그 다음 문항부터 이어지고, 마지막 문항을 건너뛰어도 검사를 마친다",
    reopened.count === "3 / 7" &&
      lastItem.button === "다 마쳤어요" &&
      lastItem.locked === true &&
      skippedDone === done,
    { reopened: reopened.count, lastItem, skippedDone },
  )
  await unlock(PASSWORD)
  const skipped = await result()
  const last = await history()
  check(
    "결과에서 건너뛴 문항은 '무응답', 돌아가서 답한 문항은 그 답과 변경 기록으로 보이고, 총점은 내지 않는다(GAD-7은 무응답 규칙이 없어 한 문항만 건너뛰어도 총점이 없다)",
    skipped.total === null &&
      skipped.small === "총점 없음, 무응답 2개" &&
      skipped.rows.map((row) => row.answer).join() ===
        "2주 중 절반 이상 방해 받았다,무응답,전혀 방해 받지 않았다,전혀 방해 받지 않았다,전혀 방해 받지 않았다,전혀 방해 받지 않았다,무응답" &&
      (skipped.rows[0].history ?? "").includes("무응답") &&
      last.length === before + 2,
    { skipped, runs: last.length - before },
  )
  check(
    "이 흐름에서 위기 알림이 생기지 않았고 화면 오류가 없다",
    last.slice(0, 2).every((run) => run.alert_level === null) && errors.length === 0,
    { alerts: last.slice(0, 2).map((run) => run.alert_level), errors: errors.slice(0, 3) },
  )
} catch (err) {
  fail(err)
} finally {
  await finish(browser)
}
