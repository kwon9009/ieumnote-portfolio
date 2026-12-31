// 일정의 '상담일지 작성'이 화면을 옮기지 않고 그 자리의 창으로 열리는지 검사한다
import { check, fail, finish, launch, localOnly, sleep } from "./browser.mjs"

const STUDENT = "류한결 3-3-21" // 다른 검사 스크립트가 쓰지 않는 학생

localOnly("일정과 일지를 만듭니다")

const browser = await launch()
const page = await browser.firstPage()
const { send, evaluate, waitFor, go, fill, press, api, dialogs } = page

let yesterdayItem = null
const two = (n) => String(n).padStart(2, "0")
const stamp = (d) =>
  `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`
// 시각과 학생으로 일정 줄을 찾는다
const rowOf = (time, scope = "document") =>
  `[...${scope}.querySelectorAll('.schedule-item')].find((row) => row.querySelector('.schedule-time')?.innerText.trim() === ${JSON.stringify(time)} && (row.querySelector('.schedule-who')?.innerText ?? '').includes(${JSON.stringify(STUDENT)}))`
const logControl = (time, scope) =>
  `[...(${rowOf(time, scope)}?.querySelectorAll('.schedule-actions button, .schedule-actions a') ?? [])].find((el) => el.innerText.trim() === '상담일지 작성')`
const FORM = `(() => { const title = document.querySelector('#schedule-log-title'); const box = title?.closest('.modal'); if (!box) return null
  return { title: title.innerText.trim(), student: box.querySelector('.schedule-form-student')?.innerText.trim() ?? null, startsAt: box.querySelector('input[type="datetime-local"]')?.value ?? null,
    relation: box.querySelector('input[type="radio"]:checked')?.closest('label')?.innerText.trim() ?? null, path: location.pathname, modals: document.querySelectorAll('.modal').length, dayWindow: box.classList.contains('calendar-day') } })()`

try {
  await page.login()
  const student = (await api("GET", "/api/students")).body.find(
    (one) => `${one.name} ${one.display_code}` === STUDENT,
  )
  if (!student) throw new Error(`seed의 학생이 없음: ${STUDENT}`)

  // 10분 전과 어제 10시의 보호자 상담
  const now = new Date()
  const midnight = new Date(now)
  midnight.setHours(0, 0, 0, 0)
  const recent = new Date(Math.max(now.getTime() - 10 * 60_000, midnight.getTime()))
  const past = new Date(midnight)
  past.setDate(past.getDate() - 1)
  past.setHours(10, 0, 0, 0)
  const make = async (when) => {
    const made = await api("POST", "/api/schedule", {
      kind: "student",
      relation: "guardian",
      starts_at: stamp(when),
      minutes: 20,
      student_id: student.id,
    })
    if (made.status !== 201)
      throw new Error(`일정을 만들지 못함: ${made.status} ${JSON.stringify(made.body)}`)
    return made.body
  }
  const todayItem = await make(recent)
  yesterdayItem = await make(past)
  const todayTime = stamp(recent).slice(11)
  const today = stamp(now).slice(0, 10)
  const yesterday = stamp(past).slice(0, 10)
  const itemOf = async (item, day) =>
    (await api("GET", `/api/schedule?from=${day}&to=${day}`)).body.find((one) => one.id === item.id)

  // 1. 홈의 오늘 일정
  await go("/")
  await waitFor(`!!(${rowOf(todayTime)})`)
  const control = await evaluate(
    `(() => { const el = ${logControl(todayTime)}; return el ? { tag: el.tagName, popup: el.getAttribute('aria-haspopup'), href: el.getAttribute('href') } : null })()`,
  )
  check(
    "홈의 오늘 일정: '상담일지 작성'은 창을 여는 버튼이다(다른 화면으로 가는 링크가 아니다)",
    control?.tag === "BUTTON" && control.popup === "dialog" && control.href === null,
    control,
  )
  if (control?.tag === "BUTTON") {
    await press(logControl(todayTime), "홈의 상담일지 작성")
    await waitFor("!!document.querySelector('.modal #schedule-log-title')")
    await sleep(300)
    const form = await evaluate(FORM)
    check(
      "홈: 누르면 주소는 그대로이고 그 학생, 그 일정의 시각과 관계로 양식이 열린다",
      form?.path === "/" &&
        form.title === "상담일지 작성" &&
        form.student === `학생 ${STUDENT}` &&
        form.startsAt === stamp(recent) &&
        form.relation === "보호자",
      form,
    )
    await fill(".modal textarea", "inplace.mjs: 보호자와 통화함. 다음 주에 다시 연락하기로 함.")
    await press("document.querySelector('.modal button[type=submit]')", "저장")
    const closed = await waitFor("!document.querySelector('.modal')")
    await waitFor(`${rowOf(todayTime)}?.dataset.status === 'done'`)
    const row = await evaluate(
      `(() => { const row = ${rowOf(todayTime)}; return row ? { status: row.dataset.status, control: !!(${logControl(todayTime)}), path: location.pathname } : null })()`,
    )
    const saved = await itemOf(todayItem, today)
    check(
      "홈: 저장하면 창이 닫히고 주소는 그대로, 그 줄은 완료가 되고 일지가 그 일정에 붙는다",
      closed &&
        row?.path === "/" &&
        row.status === "done" &&
        !row.control &&
        saved?.status === "done" &&
        saved.note_id !== null,
      { closed, row, saved: saved && { status: saved.status, note_id: saved.note_id } },
    )
  }

  // 2. 일정 화면의 지난 일정
  await go(`/schedule?month=${yesterday.slice(0, 7)}`)
  await waitFor(`!!(${rowOf("10:00")})`)
  await press(logControl("10:00"), "지난 일정의 상담일지 작성")
  await waitFor("!!document.querySelector('.modal #schedule-log-title')")
  await sleep(300)
  const overdue = await evaluate(FORM)
  await press(
    "[...document.querySelectorAll('.modal form button')].find((el) => el.innerText.trim() === '취소')",
    "취소",
  )
  const cancelled = await waitFor("!document.querySelector('.modal')")
  const kept = await itemOf(yesterdayItem, yesterday)
  check(
    "일정 화면의 지난 일정: 같은 양식이 일정 화면에서 새 창으로 열리고, 취소하면 닫히며 일정은 예정 그대로다",
    overdue?.path === "/schedule" &&
      overdue.title === "상담일지 작성" &&
      overdue.student === `학생 ${STUDENT}` &&
      overdue.startsAt === stamp(past) &&
      !overdue.dayWindow &&
      overdue.modals === 1 &&
      cancelled &&
      kept?.status === "planned" &&
      kept.note_id === null,
    { overdue, cancelled, kept: kept && { status: kept.status, note_id: kept.note_id } },
  )

  // 3. 달력의 날짜 창
  await press(`document.querySelector('.calendar-cell[data-day="${yesterday}"]')`, "어제 날짜 칸")
  await waitFor("!!document.querySelector('.modal.calendar-day')")
  await sleep(300)
  await press(
    logControl("10:00", "document.querySelector('.modal.calendar-day')"),
    "날짜 창의 상담일지 작성",
  )
  await waitFor("!!document.querySelector('.modal.calendar-day #schedule-log-title')")
  await sleep(300)
  const inDay = await evaluate(FORM)
  const headButtons = await evaluate(
    "[...document.querySelectorAll('.modal.calendar-day .modal-head button')].map((el) => el.innerText.trim())",
  )
  await send("Input.dispatchKeyEvent", {
    type: "keyDown",
    key: "Escape",
    code: "Escape",
    windowsVirtualKeyCode: 27,
  })
  await send("Input.dispatchKeyEvent", {
    type: "keyUp",
    key: "Escape",
    code: "Escape",
    windowsVirtualKeyCode: 27,
  })
  await sleep(500)
  const afterEsc = await evaluate(
    "({ dayWindow: !!document.querySelector('.modal.calendar-day'), form: !!document.querySelector('#schedule-log-title') })",
  )
  check(
    "날짜 창: 창을 하나 더 띄우지 않고 그 창 안에 양식이 열리며('상담일지 추가' 버튼은 그동안 숨는다), Esc 한 번은 양식만 닫는다",
    inDay?.dayWindow === true &&
      inDay.modals === 1 &&
      inDay.student === `학생 ${STUDENT}` &&
      inDay.startsAt === stamp(past) &&
      !headButtons.includes("상담일지 추가") &&
      afterEsc.dayWindow &&
      !afterEsc.form,
    { inDay, headButtons, afterEsc },
  )
  check(
    "적던 양식을 닫을 때는 먼저 묻는다(취소와 Esc에서 한 번씩)",
    dialogs.length === 2 && dialogs.every((text) => text.includes("나갈까요")),
    dialogs,
  )

  // 4. 외부 검사 결과. 저장하면 다음 학생의 양식에 검사명, 실시일, 기관이 채워져 있어야 한다
  const EXT = `(() => { const page = document.querySelector('.external-page'), form = page?.querySelector('.external-entry form'), value = (sel) => form?.querySelector(sel)?.value ?? null
    return { path: location.pathname, modal: !!document.querySelector('.modal'), query: page?.querySelector('.pick-search')?.value ?? null, searchFocused: document.activeElement === page?.querySelector('.pick-search'),
      chosen: page?.querySelector('.pick-chosen .pick-name')?.textContent ?? null,
      form: form ? { test: value('input[list=external-tests]'), date: value('input[type=date]'), agency: value('input[list=external-agencies]'), focus: form.contains(document.activeElement) ? document.activeElement.tagName : null } : null,
      rows: [...(page?.querySelectorAll('.external-saved .history-row:not(.history-head)') ?? [])].map((row) => [...row.children].map((cell) => cell.innerText.trim())),
      toast: [...document.querySelectorAll('.toast')].map((el) => el.innerText) } })()`
  const pickStudent = async (text, name) => {
    await fill(".external-page .pick-search", text)
    await sleep(250)
    await press(
      `[...document.querySelectorAll('.external-page .pick-list button')].find((el) => el.innerText.trim() === ${JSON.stringify(name)})`,
      `학생 ${name}`,
    )
    await sleep(350)
  }
  const extIds = []
  const OTHER = "서도담 3-2-12"
  const TEST = "화면검사용 외부 검사"
  const AGENCY = "화면검사 기관"
  const keptOf = async (name) => {
    const one = (await api("GET", "/api/students/roster")).body.find(
      (row) => `${row.name} ${row.display_code}` === name,
    )
    const mine = (await api("GET", `/api/students/${one.id}/runs`)).body.external_results.filter(
      (ext) => ext.test_name === TEST,
    )
    for (const ext of mine) if (!extIds.includes(ext.id)) extIds.push(ext.id)
    return mine.map(
      (ext) => `${ext.agency} ${ext.scores.map((s) => `${s.scale} ${s.value}`).join()}`,
    )
  }
  try {
    await press(
      "[...document.querySelectorAll('.app-nav a')].find((el) => el.textContent.trim() === '외부 검사 결과')",
      "메뉴의 외부 검사 결과",
    )
    await waitFor("!!document.querySelector('.external-page .pick-search')")
    await sleep(300)
    const opened = await evaluate(EXT)
    await pickStudent(STUDENT.split(" ")[0], STUDENT)
    const first = await evaluate(EXT)
    check(
      "외부 검사 결과 화면: 메뉴에서 열면 학생 찾기 칸에 초점이 있고, 학생을 고르면 그 화면에 양식이 열린다(창도 화면 이동도 없다)",
      opened.path === "/external" &&
        opened.searchFocused &&
        !opened.modal &&
        opened.rows.length === 0 &&
        first.path === "/external" &&
        !first.modal &&
        first.chosen === STUDENT &&
        first.form?.focus === "INPUT" &&
        first.form.test === "",
      { opened, first },
    )
    await fill(".external-entry input[list=external-tests]", TEST)
    await fill(".external-entry input[list=external-agencies]", AGENCY)
    await fill(".external-entry textarea", "T 61")
    await press("document.querySelector('.external-entry button[type=submit]')", "저장")
    await waitFor(
      "document.querySelectorAll('.external-saved .history-row:not(.history-head)').length === 1",
    )
    await sleep(300)
    const afterFirst = await evaluate(EXT)
    const keptFirst = await keptOf(STUDENT)
    check(
      "외부 검사 결과 화면: 저장하면 화면은 그대로이고 목록에 줄이 생기며, 찾기 칸이 비워져 초점을 받는다. 서버에도 그 학생의 기록으로 남는다",
      afterFirst.path === "/external" &&
        afterFirst.form === null &&
        afterFirst.query === "" &&
        afterFirst.searchFocused &&
        afterFirst.rows.length === 1 &&
        afterFirst.rows[0][0] === STUDENT &&
        afterFirst.rows[0][1] === TEST &&
        afterFirst.toast.some((text) =>
          text.includes(`${STUDENT} 외부 검사 결과를 저장했습니다.`),
        ) &&
        keptFirst.length === 1 &&
        keptFirst[0] === `${AGENCY} T 61`,
      { afterFirst, keptFirst },
    )
    if (afterFirst.form !== null || afterFirst.query !== "")
      throw new Error("저장한 뒤 학생 찾기 칸으로 돌아오지 않아 다음 학생을 고를 수 없음")
    await pickStudent(OTHER.split(" ")[0], OTHER)
    const second = await evaluate(EXT)
    await fill(".external-entry textarea", "T 48")
    await press("document.querySelector('.external-entry button[type=submit]')", "저장")
    await waitFor(
      "document.querySelectorAll('.external-saved .history-row:not(.history-head)').length === 2",
    )
    await sleep(300)
    const afterSecond = await evaluate(EXT)
    const keptSecond = await keptOf(OTHER)
    check(
      "외부 검사 결과 화면: 다음 학생의 양식에는 앞에 적은 검사명, 실시일, 기관이 채워져 있고 초점은 척도 점수에 있다. 저장하면 최근 것이 목록의 위에 온다",
      second.chosen === OTHER &&
        second.form?.test === TEST &&
        second.form.agency === AGENCY &&
        second.form.date === first.form.date &&
        second.form.focus === "TEXTAREA" &&
        afterSecond.rows.length === 2 &&
        afterSecond.rows[0][0] === OTHER &&
        afterSecond.rows[1][0] === STUDENT &&
        keptSecond.length === 1 &&
        keptSecond[0] === `${AGENCY} T 48`,
      { second, afterSecond, keptSecond },
    )
    await press(
      "document.querySelector('.external-saved .history-row:not(.history-head) .line-button')",
      "첫 줄의 수정",
    )
    await waitFor("!!document.querySelector('.modal #external-result-title')")
    await sleep(300)
    const editOpen = await evaluate(
      "({ title: document.querySelector('.modal #external-result-title')?.innerText.trim(), test: document.querySelector('.modal input[list=external-tests]')?.value, scores: document.querySelector('.modal textarea')?.value })",
    )
    await fill(".modal textarea", "T 50")
    await press("document.querySelector('.modal button[type=submit]')", "수정 창의 저장")
    await waitFor("!document.querySelector('.modal')")
    await sleep(300)
    const afterEdit = await evaluate(EXT)
    check(
      "외부 검사 결과 화면: 줄 끝의 '수정'이 그 결과를 고치는 창을 열고, 저장하면 목록의 그 줄이 바뀐다",
      editOpen.title === "외부 검사 결과 수정" &&
        editOpen.test === TEST &&
        editOpen.scores === "T 48" &&
        afterEdit.path === "/external" &&
        !afterEdit.modal &&
        afterEdit.rows[0][2] === "T 50" &&
        afterEdit.rows[1][2] === "T 61",
      { editOpen, afterEdit },
    )
  } finally {
    for (const name of [STUDENT, OTHER]) {
      try {
        await keptOf(name)
      } catch {}
    }
    for (const extId of extIds) await api("DELETE", `/api/external-results/${extId}`)
  }
} catch (err) {
  fail(err)
} finally {
  try {
    if (yesterdayItem)
      await api("PATCH", `/api/schedule/${yesterdayItem.id}`, { status: "cancelled" })
  } catch {}
  await finish(browser)
}
