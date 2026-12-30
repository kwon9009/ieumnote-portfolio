// 서버가 잘못된 모양으로 응답해 렌더링이 실패해도 화면이 비지 않고 안내가 나오는지 검사한다
// 서버는 건드리지 않고 브라우저 안에서 fetch의 응답만 바꾼다
import { PASSWORD, byText, check, fail, finish, launch, localOnly, sleep } from "./browser.mjs"

const STUDENT = "류한결 3-3-21" // 다른 검사 스크립트가 쓰지 않는 학생
const TROUBLE =
  "화면에 문제가 생겼어요. / 선생님께 알려 주세요. 다시 열면 하던 곳부터 이어져요. / 다시 열기"

localOnly("실시를 만들었다가 지웁니다")

const browser = await launch()
const page = await browser.firstPage()
const { send, evaluate, waitFor, go, fill, press, lines, api } = page
const made = [] // 끝나면 지울 실시

const PRIMARY = "document.querySelector('.take-nav .take-primary')"
const troubled =
  "(document.querySelector('.take-body')?.innerText ?? '').includes('문제가 생겼어요')"

// 주소가 pattern에 맞는 GET 응답을 body로 바꾼다. 돌려준 값을 restore에 주면 되돌린다
const wrong = async (pattern, body) =>
  (
    await send("Page.addScriptToEvaluateOnNewDocument", {
      source: `(() => { const real = window.fetch, pattern = new RegExp(${JSON.stringify(pattern)})
  window.fetch = (input, init) => { const url = typeof input === 'string' ? input : input.url
    return pattern.test(url) && (init?.method ?? 'GET') === 'GET' ? Promise.resolve(new Response(${JSON.stringify(JSON.stringify(body))}, { status: 200, headers: { 'Content-Type': 'application/json' } })) : real(input, init) } })()`,
    })
  ).result.identifier
const restore = (identifier) => send("Page.removeScriptToEvaluateOnNewDocument", { identifier })

try {
  await page.login()
  const student = (await api("GET", "/api/students")).body.find(
    (one) => `${one.name} ${one.display_code}` === STUDENT,
  )
  if (!student) throw new Error(`seed의 학생이 없음: ${STUDENT}`)
  // 문항에서 보기를 빼면 렌더링이 실패한다
  const start = async () => {
    const run = (
      await api("POST", "/api/runs", {
        student_id: student.id,
        assessment_id: "gad_7",
        mode: "onscreen",
      })
    ).body
    made.push(run.id)
    return {
      id: run.id,
      broken: { ...(await api("GET", `/api/runs/${run.id}/form`)).body, options: null },
    }
  }

  // 1. 상담사 화면
  const list = await wrong("/api/students([?]|$)", { unexpected: true })
  await go("/students")
  await waitFor("!!document.querySelector('.trouble')")
  const screen = {
    text: await lines(".trouble"),
    menu: await evaluate("document.querySelectorAll('.app-nav a').length"),
    table: await evaluate("!!document.querySelector('.student-table')"),
  }
  check(
    "상담사 화면 하나를 그리지 못하면 그 화면의 자리에 안내가 나오고 사이드바는 그대로다",
    (screen.text ?? "").startsWith("화면을 여는 중에 문제가 생겼습니다") &&
      screen.menu >= 4 &&
      !screen.table,
    screen,
  )
  await press(byText(".app-nav a", "홈"), "메뉴 홈")
  check(
    "다른 메뉴로 옮기면 안내가 걷히고 그 화면이 열린다",
    await waitFor(
      "!!document.querySelector('.dash-columns') && !document.querySelector('.trouble')",
    ),
    await lines(".app-main"),
  )
  await press(byText(".app-nav a", "학생 목록"), "메뉴 학생 목록")
  await waitFor("!!document.querySelector('.trouble')")
  await restore(list)
  await press(byText(".trouble .fill-button", "다시 불러오기"), "다시 불러오기")
  check(
    "'다시 불러오기'를 누르면 화면을 새로 불러와 다시 열린다",
    await waitFor(
      "!!document.querySelector('.student-table') && !document.querySelector('.trouble')",
      10000,
    ),
    await lines(".app-main"),
  )

  // 서류 화면은 ?tab=만 다르다. 다른 서류로 옮기면 안내가 사라져야 한다
  const ledger = await wrong("/api/exports/ledger[?]", { unexpected: true })
  await go("/exports?tab=ledger")
  const ledgerDown = await waitFor("!!document.querySelector('.trouble')")
  await press(byText(".app-nav a", "실적 집계"), "메뉴 실적 집계")
  const moved = await waitFor(
    "!document.querySelector('.trouble') && document.querySelector('.app-main h2')?.innerText.trim() === '실적 집계'",
  )
  check(
    "서류 화면 하나를 그리지 못해도 메뉴의 다른 서류를 누르면 안내가 걷히고 그 서류가 열린다",
    ledgerDown && moved,
    { ledgerDown, moved, main: await lines(".app-main") },
  )
  await restore(ledger)

  // 2. 화면 실시
  const first = await start()
  const form = await wrong(`/api/runs/${first.id}/form`, first.broken)
  await go(`/runs/${first.id}/take`)
  await waitFor(`!!${PRIMARY}`)
  await sleep(500)
  await press(PRIMARY, "시작할게요")
  await waitFor(troubled)
  const take = {
    text: await lines(".take-body"),
    exit: await evaluate("!!document.querySelector('.take-exit')"),
    menu: await evaluate("document.querySelectorAll('.app-nav, .app-header').length"),
    help: await lines(".take-help"),
  }
  check(
    "학생 검사 화면을 그리지 못하면 학생용 안내가 나온다(상담사 메뉴는 없고, 도움 전화와 '종료는 선생님만'은 그대로)",
    take.text === TROUBLE && take.exit && take.menu === 0 && (take.help ?? "").includes("109"),
    take,
  )
  await press("document.querySelector('.take-exit')", "종료는 선생님만")
  await waitFor("!!document.querySelector('.take-password')")
  await fill(".take-password", PASSWORD)
  await press(PRIMARY, "확인")
  check(
    "그 안내에서도 '종료는 선생님만'에 비밀번호를 넣으면 상담사 화면으로 돌아온다",
    await waitFor(
      "location.pathname === '/students' && !!document.querySelector('.student-table')",
      10000,
    ),
    await evaluate("location.pathname"),
  )
  await restore(form)

  // 3. 학생 기기
  const second = await start()
  const code = (await api("POST", `/api/runs/${second.id}/code`)).body.code
  const device = await wrong("/api/take/form", second.broken)
  await go("/go")
  await waitFor("!!document.querySelector('.go-code')")
  await fill(".go-code", code)
  await press(PRIMARY, "시작할게요")
  if (!(await waitFor(`location.pathname === '/take' && !!${PRIMARY}`)))
    throw new Error("코드를 넣어도 검사 화면이 열리지 않음")
  await sleep(500)
  await press(PRIMARY, "시작할게요")
  await waitFor(troubled)
  const phone = {
    text: await lines(".take-body"),
    exit: await evaluate("!!document.querySelector('.take-exit')"),
  }
  await restore(device)
  await press(byText(".take-nav .take-primary", "다시 열기"), "다시 열기")
  const reopened = await waitFor(`!!${PRIMARY} && !${troubled}`, 10000)
  await sleep(500)
  if (reopened) await press(PRIMARY, "시작할게요")
  const resumed =
    reopened && (await waitFor("document.querySelectorAll('.take-option').length === 4"))
  check(
    "학생 기기에서는 같은 안내가 '종료는 선생님만' 없이 나오고, '다시 열기'를 누르면 검사가 이어진다",
    phone.text === TROUBLE && !phone.exit && resumed,
    { phone, reopened, resumed },
  )
  await evaluate("sessionStorage.clear()")
  await go("/")
} catch (err) {
  fail(err)
} finally {
  try {
    for (const run of made) await api("DELETE", `/api/runs/${run}`)
  } catch {}
  await finish(browser)
}
