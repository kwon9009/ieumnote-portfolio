// 전출, 졸업한 학생이 평소 목록과 반 명단에서 빠지고 '지난 학생'에 남는지 검사한다
import { check, fail, finish, launch, localOnly, sleep } from "./browser.mjs"

const LEAVER = "정우주 2-3-11"
const WITH_CASE = "오라온 2-4-19"
const GONE = "채은결 2-2-25"
// 「학교생활기록 작성 및 관리지침」 별표 7의 순서
const TERMS = ["재학", "전출", "휴학", "면제", "유예", "제적", "자퇴", "퇴학", "졸업"]

localOnly("학생의 학적을 바꿉니다")

const browser = await launch()
const page = await browser.firstPage()
const { evaluate, waitFor, go, fill, choose, press, api, resize, shot } = page

const changed = [] // 끝나면 재학으로 되돌린다
const two = (n) => String(n).padStart(2, "0")
const day = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
const label = (one) => `${one.name} ${one.display_code}`
const mark = async (studentId, body) => {
  const res = await api("PATCH", `/api/students/${studentId}`, body)
  if (res.status !== 200)
    throw new Error(`학적을 적지 못함: ${res.status} ${JSON.stringify(res.body)}`)
  return res.body
}

const LIST = `(() => { const page = document.querySelector('.students'); if (!page) return null
  const tabs = [...page.querySelectorAll('.students-tabs .tab-chip')]
  const box = page.querySelector('.student-search')
  return { tabs: tabs.map((el) => el.innerText.trim()), pressed: tabs.find((el) => el.getAttribute('aria-pressed') === 'true')?.innerText.trim() ?? null,
    rows: [...page.querySelectorAll('.student-table tbody tr')].map((tr) => ({ name: tr.querySelector('.student-name')?.innerText.trim(), year: tr.children[1]?.innerText.trim(), seat: tr.querySelector('td.code')?.innerText.trim() })),
    empty: page.querySelector(':scope > p.muted')?.innerText.trim() ?? null, buttons: [...page.querySelectorAll(':scope > p.muted button')].map((el) => el.innerText.trim()),
    query: box?.value ?? null, focused: document.activeElement === box, risk: !!page.querySelector('.risk-counts') } })()`
const tab = async (name) => {
  await press(
    `[...document.querySelectorAll('.students-tabs .tab-chip')].find((el) => el.innerText.trim().startsWith(${JSON.stringify(name + " (")}))`,
    `탭 ${name}`,
  )
  await sleep(300)
}
const search = async (text) => {
  await fill(".students .student-search", text)
  await sleep(350)
}
const openList = async () => {
  await go("/students")
  await waitFor("!!document.querySelector('.students .students-tabs')")
  await sleep(300)
}
// 화면과 따로 센 탭의 수
const countsOf = (rows) => {
  const past = (s) => s.status !== "enrolled"
  const closed = (s) => s.latest_case !== null && s.latest_case.status === "closed"
  const current = rows.filter((s) => !past(s) || (s.latest_case !== null && !closed(s)))
  return {
    진행중: current.filter((s) => !closed(s)).length,
    종결: current.filter(closed).length,
    전체: current.length,
    "지난 학생": rows.filter(past).length,
  }
}
const tabText = (counts) =>
  Object.entries(counts)
    .filter(([name, n]) => name !== "지난 학생" || n > 0)
    .map(([name, n]) => `${name} (${n}명)`)
// 진행 중인 케이스가 없는 자살위험, 우선관리군 학생이 있으면 표 위에 줄이 나온다
const riskLine = (rows) =>
  rows.some(
    (s) =>
      s.status === "enrolled" &&
      (s.latest_case === null || s.latest_case.status === "closed") &&
      (s.suicide_risk || s.concern_group === "priority"),
  )
const INFO = `(() => { const form = document.querySelector('.modal form.student-info'); if (!form) return null
  const select = form.querySelector('select[name=status]'), date = form.querySelector('input[name=ended_on]'), section = select?.closest('fieldset')
  const boxes = [...(section?.querySelectorAll('.schedule-form-row > label') ?? [])].map((el) => el.getBoundingClientRect()), frame = section?.getBoundingClientRect()
  const outside = boxes.filter((b) => b.left < frame.left - 1 || b.right > frame.right + 1).length
  let overlap = 0; for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) { const a = boxes[i], b = boxes[j]
    if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1) overlap++ }
  const owner = select?.closest('label'), hint = owner?.querySelector('.field-hint')
  const words = (el) => [...el.childNodes].filter((node) => node.nodeType === 3).map((node) => node.textContent).join('').trim() // 이름표의 글자만(칸의 값은 빼고)
  const hintBox = hint?.getBoundingClientRect(), ownerBox = owner?.getBoundingClientRect()
  return { options: [...(select?.options ?? [])].map((o) => o.text), value: select?.value ?? null, date: date ? { value: date.value, label: words(date.closest('label')), max: date.max } : null,
    hint: hint?.innerText.trim() ?? null, hintClipped: hint ? hintBox.left < ownerBox.left - 1 || hintBox.right > ownerBox.right + 1 || hint.scrollWidth > hint.clientWidth + 1 : false,
    hintLines: hint ? Math.round(hintBox.height / parseFloat(getComputedStyle(hint).lineHeight)) : 0, fields: boxes.length, outside, overlap,
    wide: form.scrollWidth > form.clientWidth + 1 } })()`
const HEAD = `(() => { const head = document.querySelector('.case-head'); return head ? { name: head.querySelector('h2')?.innerText.trim(), seat: head.querySelector('.student-seat')?.innerText.trim(), tag: head.querySelector('.status-tag')?.innerText.trim() ?? null } : null })()`
const openInfo = async () => {
  await press("document.querySelector('.case-head .student-info-button')", "학생 정보")
  await waitFor("!!document.querySelector('.modal form.student-info select[name=status]')")
  await sleep(300)
}
const saveInfo = async () => {
  await press("document.querySelector('.modal form.student-info button[type=submit]')", "저장")
  const closed = await waitFor("!document.querySelector('.modal')")
  await sleep(400)
  return closed
}

try {
  await page.login()
  const mine = async () => (await api("GET", "/api/students")).body
  const find = async (name) => {
    const one = (await mine()).find((row) => label(row) === name)
    if (!one) throw new Error(`seed의 학생이 없음: ${name}`)
    return one
  }
  const leaver = await find(LEAVER)
  const withCase = await find(WITH_CASE)
  // 이전 실행이 도중에 멈췄을 수 있다
  for (const one of [leaver, withCase]) {
    changed.push(one.id)
    if (one.status !== "enrolled") await mark(one.id, { status: "enrolled" })
  }
  if (
    leaver.latest_case !== null ||
    withCase.latest_case === null ||
    withCase.latest_case.status === "closed"
  )
    throw new Error("seed가 달라짐: 정우주는 케이스가 없고 오라온은 진행 중 케이스가 있어야 한다")
  const gone = await find(GONE)
  if (gone.status !== "transferred")
    throw new Error("seed의 지난 학생이 없음(python -m app.seed를 다시 돌린다)")

  // 1. 학생 목록의 탭과 검색
  const rowsBefore = await mine()
  const before = countsOf(rowsBefore)
  await openList()
  const first = await evaluate(LIST)
  check(
    "학생 목록: 탭은 진행중, 종결, 전체, 지난 학생이고 수가 서버의 줄로 센 값과 같다(관심군 수의 줄은 재학 중인 학생만 센 대로)",
    JSON.stringify(first.tabs) === JSON.stringify(tabText(before)) &&
      first.pressed === `진행중 (${before["진행중"]}명)` &&
      before["지난 학생"] >= 2 &&
      first.risk === riskLine(rowsBefore),
    {
      tabs: first.tabs,
      expect: tabText(before),
      risk: first.risk,
      riskExpect: riskLine(rowsBefore),
    },
  )
  await tab("전체")
  await search(gone.name)
  const missing = await evaluate(LIST)
  check(
    "전체 탭에서 지난 학생을 찾으면 줄이 없고 '지난 학생에서 검색' 버튼이 나온다",
    missing.rows.length === 0 &&
      missing.empty?.startsWith("찾는 학생이 없습니다.") &&
      JSON.stringify(missing.buttons) === JSON.stringify(["지난 학생에서 검색"]),
    missing,
  )
  await press(
    "[...document.querySelectorAll('.students > p.muted button')].find((el) => el.innerText.trim() === '지난 학생에서 검색')",
    "지난 학생에서 검색",
  )
  await sleep(400)
  const found = await evaluate(LIST)
  check(
    "버튼을 누르면 '지난 학생' 탭으로 옮기고, 찾던 글과 초점이 찾기 칸에 남고, 그 줄의 학반번호 뒤에 학적이 붙어 있다",
    found.pressed === `지난 학생 (${before["지난 학생"]}명)` &&
      found.query === gone.name &&
      found.focused &&
      found.rows.length === 1 &&
      found.rows[0].seat === `${gone.display_code} 전출`,
    found,
  )
  await search("")
  const pastTab = await evaluate(LIST)
  const graduate = pastTab.rows.find((row) => row.seat.endsWith("졸업"))
  check(
    "'지난 학생' 탭: 지난 학생만 있고(줄마다 학적), 지난해에 졸업한 학생은 그해의 학년도로 보이고, 관심군 수의 줄은 없다",
    pastTab.rows.length === before["지난 학생"] &&
      pastTab.rows.every((row) => TERMS.slice(1).some((term) => row.seat.endsWith(" " + term))) &&
      graduate !== undefined &&
      Number(graduate.year) < Number(leaver.school_year) &&
      !pastTab.risk,
    pastTab,
  )
  await shot("past-list.png")

  // 2. 학생 정보 창의 학적
  const weekAgo = new Date()
  weekAgo.setDate(weekAgo.getDate() - 7)
  await go(`/students/${leaver.id}`)
  await waitFor("!!document.querySelector('.case-head .student-info-button')")
  const headBefore = await evaluate(HEAD)
  await openInfo()
  const infoBefore = await evaluate(INFO)
  check(
    "학생 정보 창: 학적 고르기의 값은 공식 용어 아홉이 그 순서대로이고, 재학인 학생에게는 날짜 칸과 안내가 없다",
    headBefore.tag === null &&
      JSON.stringify(infoBefore.options) === JSON.stringify(TERMS) &&
      infoBefore.value === "enrolled" &&
      infoBefore.date === null &&
      infoBefore.hint === null,
    { headBefore, infoBefore },
  )
  await choose(".modal form.student-info select[name=status]", "transferred")
  await sleep(300)
  const infoChosen = await evaluate(INFO)
  check(
    "전출을 고르면 '전출일 (선택)' 칸이 빈 채로 나오고(오늘까지만), 안내 한 줄이 '지난 학생'으로 옮겨진다고 알린다",
    infoChosen.date?.label === "전출일 (선택)" &&
      infoChosen.date.value === "" &&
      infoChosen.date.max === day(new Date()) &&
      (infoChosen.hint ?? "").includes("'지난 학생'") &&
      (infoChosen.hint ?? "").includes("기록은 그대로"),
    infoChosen,
  )
  check(
    "학적 칸과 날짜 칸이 구역을 벗어나거나 다른 칸과 겹치지 않고, 안내 글이 잘리지 않는다",
    infoChosen.fields === 9 &&
      infoChosen.outside === 0 &&
      infoChosen.overlap === 0 &&
      !infoChosen.hintClipped &&
      !infoChosen.wide,
    infoChosen,
  )
  await shot("past-info-1280.png")
  await resize(820, 1180)
  const infoNarrow = await evaluate(INFO)
  check(
    "태블릿 폭(820)에서도 칸이 구역을 벗어나거나 겹치지 않는다",
    infoNarrow.fields === 9 &&
      infoNarrow.outside === 0 &&
      infoNarrow.overlap === 0 &&
      !infoNarrow.hintClipped &&
      !infoNarrow.wide,
    infoNarrow,
  )
  await shot("past-info-820.png")
  await resize(1280, 900)
  await fill(".modal form.student-info input[name=ended_on]", day(weekAgo))
  const savedClosed = await saveInfo()
  const headAfter = await evaluate(HEAD)
  const kept = (await api("GET", `/api/students/${leaver.id}`)).body
  check(
    "저장하면 창이 닫히고 헤더의 자리 옆에 '전출'이 붙으며, 서버에 학적과 날짜가 남는다",
    savedClosed &&
      headAfter.tag === "전출" &&
      headAfter.seat === leaver.display_code &&
      kept.status === "transferred" &&
      kept.ended_on === day(weekAgo),
    { savedClosed, headAfter, kept: { status: kept.status, ended_on: kept.ended_on } },
  )

  // 3. 목록에서 빠지는지
  const after = countsOf(await mine())
  await openList()
  await search(leaver.name)
  const listed = await evaluate(LIST)
  await press(
    "[...document.querySelectorAll('.students > p.muted button')].find((el) => el.innerText.trim() === '지난 학생에서 검색')",
    "지난 학생에서 검색",
  )
  await sleep(400)
  const moved = await evaluate(LIST)
  check(
    "학생 목록: 그 학생은 '진행중'에서 빠지고(수가 하나 줄고) '지난 학생'에 '전출'과 함께 남는다(수가 하나 는다)",
    after["진행중"] === before["진행중"] - 1 &&
      after["지난 학생"] === before["지난 학생"] + 1 &&
      JSON.stringify(listed.tabs) === JSON.stringify(tabText(after)) &&
      listed.rows.length === 0 &&
      moved.rows.length === 1 &&
      moved.rows[0].seat === `${leaver.display_code} 전출`,
    { before, after, listed, moved },
  )
  const roster = (await api("GET", "/api/students/roster")).body
  const withPast = (await api("GET", "/api/students/roster?past=true")).body
  await go("/students/new")
  await waitFor("!!document.querySelector('input[name=grade]')")
  const [grade, classNo, number] = leaver.display_code.split("-").map(Number)
  await fill("input[name=grade]", String(grade))
  await fill("input[name=class_no]", String(classNo))
  await fill("input[name=number]", String(number))
  await waitFor("!!document.querySelector('.seat-note')", 4000)
  const seatNote = await evaluate("document.querySelector('.seat-note')?.innerText.trim() ?? null")
  check(
    "전교생 명단에는 없고(지난 학생까지 받으면 학적과 함께 온다), 등록 화면은 그 자리의 주인으로 알려 준다",
    !roster.some((row) => row.id === leaver.id) &&
      withPast.find((row) => row.id === leaver.id)?.status === "transferred" &&
      seatNote === `이미 등록한 학생입니다: ${LEAVER} 전출`,
    { seatNote },
  )
  await go("/assess")
  await waitFor("!!document.querySelector('.assess-start-student .student-search')")
  await fill(".assess-start-student .student-search", leaver.name)
  await sleep(400)
  const choices = await evaluate(
    "[...document.querySelectorAll('.student-pick-list .choice-name')].map((el) => el.innerText.trim())",
  )
  await go("/assess/class")
  await waitFor("!!document.querySelector('.class-pick select')")
  await choose(".class-pick select", String(grade))
  await sleep(300)
  await choose(".class-pick label:nth-child(2) select", classNo)
  await waitFor("document.querySelectorAll('.class-members-list .class-member').length > 0", 4000)
  const members = await evaluate(
    "[...document.querySelectorAll('.class-members-list .class-member')].map((el) => el.innerText.trim())",
  )
  check(
    "검사 시작의 학생 목록에는 '전출'과 함께 남고(시작을 막지 않는다), 학급 실시의 반 명단에는 없다",
    JSON.stringify(choices) === JSON.stringify([`${LEAVER} 전출`]) &&
      members.length > 0 &&
      !members.some((text) => text.includes(leaver.name)),
    { choices, members: members.length },
  )

  // 4. 케이스를 종결하지 않았으면 '진행중'에도 남는다
  await mark(withCase.id, { status: "deferred" })
  await openList()
  await search(withCase.name)
  const open = await evaluate(LIST)
  await tab("지난 학생")
  const openPast = await evaluate(LIST)
  check(
    "진행 중 케이스가 있는 학생은 유예로 적어도 '진행중'에 남고(학반번호 뒤에 '유예'), '지난 학생'에도 있다",
    open.pressed.startsWith("진행중") &&
      open.rows.length === 1 &&
      open.rows[0].seat === `${withCase.display_code} 유예` &&
      openPast.rows.length === 1 &&
      openPast.rows[0].seat === `${withCase.display_code} 유예`,
    { open, openPast },
  )
  await mark(withCase.id, { status: "enrolled" })

  // 5. 재학으로 되돌리기
  await go(`/students/${leaver.id}`)
  await waitFor("!!document.querySelector('.case-head .student-info-button')")
  await openInfo()
  const infoPast = await evaluate(INFO)
  await choose(".modal form.student-info select[name=status]", "enrolled")
  await sleep(300)
  const infoBack = await evaluate(INFO)
  const backClosed = await saveInfo()
  const headBack = await evaluate(HEAD)
  const restored = (await api("GET", `/api/students/${leaver.id}`)).body
  const end = countsOf(await mine())
  check(
    "창을 다시 열면 적어 둔 학적과 날짜가 있고, 재학을 고르면 날짜 칸이 사라지며, 저장하면 헤더의 글자와 서버의 날짜가 없어지고 탭의 수가 처음으로 돌아온다",
    infoPast.value === "transferred" &&
      infoPast.date?.value === day(weekAgo) &&
      infoBack.date === null &&
      infoBack.hint === null &&
      backClosed &&
      headBack.tag === null &&
      restored.status === "enrolled" &&
      restored.ended_on === null &&
      JSON.stringify(end) === JSON.stringify(before),
    {
      infoPast,
      infoBack,
      headBack,
      restored: { status: restored.status, ended_on: restored.ended_on },
      end,
      before,
    },
  )
} catch (err) {
  fail(err)
} finally {
  for (const studentId of changed) {
    try {
      await api("PATCH", `/api/students/${studentId}`, { status: "enrolled" })
    } catch {}
  }
  await finish(browser)
}
