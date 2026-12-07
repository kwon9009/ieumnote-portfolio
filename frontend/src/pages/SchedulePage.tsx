import { Fragment, useEffect, useState } from "react"
import { useSearchParams } from "react-router"

import { ApiError, getHolidays, getSchedule, getStudents, updateSchedule } from "../api"
import { KindIcon } from "../components/Icon"
import { confirmLeave } from "../draft"
import Modal from "../components/Modal"
import Pager from "../components/Pager"
import LogForm from "../components/LogForm"
import ScheduleLog from "../components/ScheduleLog"
import ScheduleRow, { byDay, scheduleHead, scheduleLinks } from "../components/ScheduleRow"
import { clockText, dayHeading, monthCells, monthText, nowISO, scheduleRange, shiftDate, shiftMonth, studentLabel, todayISO, weekdayText } from "../format"
import { STUDENT_KINDS } from "../labels"
import { pageCount, pageSlice } from "../paging"
import { useToast } from "../toast"
import type { ScheduleItemOut, ScheduleNeisFields, ScheduleStatus, StudentListItem } from "../types"

const CELL_LINES = 4 // 날짜 칸에 보이는 줄 수(결정 69: 달력을 키우며 3에서 4로) — 넘치면 '+n', 전체는 날짜 창에서
const OVERDUE_DAYS = 14 // 지난 일정을 거슬러 보는 날 수 — 홈 대시보드의 '지난 일정'(서버 2주)과 같은 범위
const OVERDUE_PAGE = 5 // 지난 일정 칸 한 페이지 (F4-2)

// 월간 일정 화면 (4-11, 결정 20): 한 달을 한눈에 — 월요일 시작 7칸. 날짜를 누르면 그 날의 일정이 창으로 뜬다(F1, 피드백 ④ — 구글 캘린더처럼; 전엔 격자 아래 패널).
// 창 안에서 완료 · 취소 · 일지 쓰기 · 검사 시작 · 시각 옮기기, 그리고 그 날짜로 채워진 일정 추가(지난 날짜도 — 결정 30). 홈은 '오늘'만(결정 60), 여기는 앞뒤를 훑어보고 잡는 곳.
// 오른쪽(좁으면 위) '지난 일정 N건' 칸(결정 60 — 전엔 홈에, 결정 69 — 달력 옆): 지났는데 아직 예정인 학생 일정 = 일지 안 쓴 상담(4-7). '일지 쓰기' · 완료 · 취소를 여기서, 오늘 완료한 것은 흐리게 남는다(되돌리기, F1 ⑪). 있을 때만 칸이 생긴다
// 주소에 ?month=2026-11 — 케이스에서 돌아오거나 새로 고쳐도 그 달
function SchedulePage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const today = todayISO()
  const thisMonth = today.slice(0, 7)
  const monthParam = searchParams.get("month") ?? ""
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(monthParam) ? monthParam : thisMonth // 깨진 값은 이번 달
  const cells = monthCells(month)
  const [loaded, setLoaded] = useState<{ month: string; items: ScheduleItemOut[] } | null>(null) // 받아 둔 달의 일정 (취소 빼고). 달을 넘기는 동안엔 전 달 것이 남는다 — 날짜로 찾으니 섞이지 않는다
  const [students, setStudents] = useState<StudentListItem[]>([]) // 줄의 학생 코드 · 일지 쓰기가 갈 케이스, 일정 추가의 학생 고르기 — 들어올 때 한 번만(부를 때마다 열람 기록이 남으므로)
  const [openDay, setOpenDay] = useState<string | null>(null) // 창을 연 날짜 — 칸을 누를 때만 열린다
  // 예정 일정의 '상담일지 작성' (F25-e, 결정 145): 화면을 옮기지 않고 여기서 쓴다. 날짜 창 안에서 눌렀으면 그 창 안에, 지난 일정 목록에서 눌렀으면 새 창에 양식이 열린다
  const [logItem, setLogItem] = useState<ScheduleItemOut | null>(null)
  const [addingDay, setAddingDay] = useState<string | null>(null) // 일정 추가 칸을 연 날짜 — 창을 닫으면 저절로 닫힌다
  const toast = useToast() // 다른 날로 옮긴 일정은 이 창에서 사라지니 잠깐 뜨는 알림으로 알린다. 창은 그 날에 머문다 (F1 검토: 한 날의 일정을 여러 개 옮길 때 창이 따라가면 불편하다)
  const [loadError, setLoadError] = useState("")
  const [error, setError] = useState("")
  const [version, setVersion] = useState(0) // 쓰기 뒤 1 올리면 그 달을 다시 받는다
  const [now, setNow] = useState(nowISO) // 분마다 다시 잰다 — '일지 쓰기' · '검사 시작'이 시각에 따라 나타나게 (홈과 같은 규칙)
  useEffect(() => {
    const timer = setInterval(() => setNow(nowISO()), 60_000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    getStudents().then(setStudents).catch(() => setStudents([])) // 못 받으면 줄에 링크만 없다 — 일정 자체는 보인다
  }, [])

  // 지난 일정 칸: 2주 전 ~ 어제의 학생 일정 가운데 아직 예정인 것 + 오늘 완료한 것(흐리게, 되돌리기) — 서버 대시보드의 '지난 일정'과 같은 규칙. 쓰기 뒤(version) 달과 함께 다시 받는다
  const [overdue, setOverdue] = useState<ScheduleItemOut[] | null>(null) // null = 아직. 못 받으면 [] — 칸만 안 보이고 달력은 그대로
  useEffect(() => {
    let stale = false
    getSchedule(shiftDate(today, -OVERDUE_DAYS), shiftDate(today, -1))
      .then((list) => { if (!stale) setOverdue(list.filter((item) => STUDENT_KINDS.includes(item.kind) && (item.status === "planned" || (item.status === "done" && item.done_at !== null && item.done_at.slice(0, 10) === today)))) })
      .catch(() => { if (!stale) setOverdue([]) })
    return () => { stale = true }
  }, [today, version])
  // 처음엔 아직 남은(예정) 지난 일정이 있는 첫 페이지 — 일지를 쓰고 돌아오면 오늘 완료한(흐린) 줄만 든 페이지가 아니라 남은 일부터. 연 뒤엔 그대로(완료 · 되돌리기로 페이지가 바뀌지 않게, F1)
  const [overduePage, setOverduePage] = useState<number | null>(null)
  useEffect(() => {
    if (overdue !== null && overduePage === null) {
      setOverduePage(Math.floor(Math.max(0, overdue.findIndex((item) => item.status === "planned")) / OVERDUE_PAGE))
    }
  }, [overdue, overduePage])

  useEffect(() => {
    let stale = false // 달을 빨리 넘기면 늦게 온 응답이 새 달을 덮지 않게
    async function load() {
      const range = monthCells(month)
      try {
        const list = await getSchedule(range[0], range[range.length - 1])
        if (!stale) {
          setLoaded({ month, items: list })
          setLoadError("")
        }
      } catch (err) {
        if (!stale) {
          setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
        }
      }
    }
    load()
    return () => { stale = true }
  }, [month, version])

  // 공휴일 (F25-c, 결정 144): 이 달 격자의 첫 칸부터 마지막 칸까지 서버에 묻는다. 받은 날은 날짜로 찾으니 달을 넘겨도 모아 둔다(앞뒤 달의 칸이 바로 보인다).
  // 못 받으면 표시만 없고 일정은 그대로 보인다
  const [holidays, setHolidays] = useState<Map<string, string>>(() => new Map())
  useEffect(() => {
    const range = monthCells(month)
    getHolidays(range[0], range[range.length - 1])
      .then((list) => setHolidays((known) => new Map([...known, ...list.map((one) => [one.date, one.name] as const)])))
      .catch(() => {})
  }, [month])

  // 주소의 ?month= 를 바꿔 쓴다(replace) — 뒤로 가기가 달마다 멈추지 않고 이 화면에 오기 전으로
  function setMonthParam(next: string) {
    setSearchParams(next === thisMonth ? {} : { month: next }, { replace: true })
  }

  function goMonth(next: string) {
    setMonthParam(next)
    closeDay()
  }

  function openDayWindow(day: string) {
    setOpenDay(day)
    setAddingDay(null)
    setLogItem(null)
    setError("")
  }

  function closeDay() {
    setOpenDay(null)
    setAddingDay(null)
    setLogItem(null)
    setError("")
  }

  // 완료 · 취소 · 되돌리기: 취소만 묻는다 — 완료한 일정은 달력에서 사라지지 않고 흐리게 남아 되돌릴 수 있다 (홈도 같은 규칙, F1)
  async function setStatus(item: ScheduleItemOut, status: ScheduleStatus) {
    if (status === "cancelled" && !window.confirm("이 일정을 취소할까요?")) {
      return
    }
    setError("")
    try {
      await updateSchedule(item.id, { status })
      setVersion((count) => count + 1)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  // 학생 없는 일정의 완료: 줄의 '완료' 칸이 적은 나이스 한 줄과 함께 (F9-a2-①a, 결정 40). 실패하면 던진다 — 칸 아래에 서버 문구
  async function finishWithNeis(item: ScheduleItemOut, fields: ScheduleNeisFields) {
    await updateSchedule(item.id, { status: "done", ...fields })
    setVersion((count) => count + 1)
  }

  // 시각 옮기기: 서버가 범위를 본다(오늘 0시부터 1년 — 지난 날짜면 422 문구가 줄 아래에). 창은 이 날에 머물고(옮긴 줄은 빠진다) 옮긴 곳을 한 줄로 알린다
  async function move(item: ScheduleItemOut, startsAt: string) {
    await updateSchedule(item.id, { starts_at: startsAt })
    toast(`${dayHeading(startsAt.slice(0, 10), today)} ${startsAt.slice(11, 16)}으로 옮겼습니다.`)
    setVersion((count) => count + 1)
  }

  const rowOf = new Map(students.map((row) => [row.id, row]))
  const ready = loaded !== null && loaded.month === month // 이 달을 받았는가 — 창은 그때부터 (아니면 '일정이 없습니다'가 먼저 보인다)
  const byDate = new Map(byDay(loaded?.items ?? []))
  const activeDay = openDay !== null && cells.includes(openDay) ? openDay : null // 주소로 달이 바뀌면 전 달의 창은 닫힌다
  const dayItems = activeDay ? (byDate.get(activeDay) ?? []) : []
  const activeHoliday = activeDay ? holidays.get(activeDay) : undefined // 날짜 창의 제목 옆에 적는다 (F25-c)
  const adding = addingDay !== null && addingDay === activeDay
  // 그 학생의 진행 중 상담(없으면 null). 양식이 상담 시간과 상담구분의 기본값을 지난 일지에서 가져온다
  const openCaseOf = (item: ScheduleItemOut) => {
    const latest = item.student ? rowOf.get(item.student.id)?.latest_case : null
    return latest && latest.status !== "closed" ? latest.id : null
  }
  function logSaved(item: ScheduleItemOut) {
    if (item.student) toast(`${studentLabel(item.student)} 상담일지를 저장했습니다.`)
    setLogItem(null)
    setVersion((count) => count + 1)
  }
  const writing = logItem !== null && activeDay !== null // 날짜 창 안에서 일지를 쓰는 중
  const range = scheduleRange(today)
  const canAdd = activeDay !== null && activeDay >= range.min.slice(0, 10) && activeDay <= range.max.slice(0, 10) // 지난 날짜에도 일정 추가 (결정 30 — 깜빡 못 적은 상담을 그 날에)
  const isLate = (item: ScheduleItemOut) => item.status === "planned" && item.starts_at.slice(0, 10) < today && STUDENT_KINDS.includes(item.kind) // 날짜가 지났는데 아직 '예정' — 위 '지난 일정' 칸과 같은 기준 · 같은 신호(점토색)
  const weekdays = cells.slice(0, 7).map((day) => weekdayText(day).charAt(0)) // 월 … 일
  const overdueList = overdue ?? []
  const overdueLeft = overdueList.filter((item) => item.status === "planned").length // 아직 남은 지난 일정 — 오늘 완료한 것은 흐리게 보이되 세지 않는다
  const overdueCount = pageCount(overdueList.length, OVERDUE_PAGE)
  const overdueNow = Math.min(overduePage ?? 0, overdueCount - 1) // 처리해서 줄이 줄었으면 마지막 페이지
  const linksFor = (item: ScheduleItemOut) => scheduleLinks(item, item.student ? rowOf.get(item.student.id) : undefined, now)

  return (
    <section className="calendar">
      {/* 달력과 지난 일정을 좌우로 (결정 69): 넓은 화면은 달력 왼쪽, 지난 일정 오른쪽. 좁으면 지난 일정이 위(할 일이 먼저) */}
      <div className="calendar-columns">
      <div className="calendar-main">
      <div className="calendar-head">
        <button type="button" className="link-button calendar-arrow" aria-label="지난달" onClick={() => goMonth(shiftMonth(month, -1))}>‹</button>
        <h2>{monthText(month)}</h2>
        <button type="button" className="link-button calendar-arrow" aria-label="다음 달" onClick={() => goMonth(shiftMonth(month, 1))}>›</button>
        {month !== thisMonth && <button type="button" className="link-button" onClick={() => goMonth(thisMonth)}>오늘</button>}
      </div>
      {loadError && <p className="form-error">{loadError}</p>}
      <div className="calendar-scroll">
        <div className="calendar-grid">
          {weekdays.map((name) => <div key={name} className="calendar-weekday">{name}</div>)}
          {cells.map((day, index) => {
            const list = byDate.get(day) ?? []
            const late = list.filter(isLate).length // '+n' 뒤에 숨은 줄까지 센다 — 칸 이름(낭독기)의 '지난 일정 N건' (F4-4)
            const holiday = holidays.get(day) // 공휴일이면 그 이름 (F25-c). 빈 글자면 이름 없이 붉은 숫자만 그린다(설날과 추석의 앞뒤 날, 네이버 달력과 같게)
            return (
              <button
                type="button"
                key={day}
                className="calendar-cell"
                data-day={day}
                data-other={day.slice(0, 7) !== month}
                data-today={day === today}
                data-selected={day === activeDay}
                data-weekend={index % 7 >= 5}
                data-holiday={holiday !== undefined}
                aria-current={day === today ? "date" : undefined}
                aria-haspopup="dialog"
                aria-label={`${Number(day.slice(5, 7))}월 ${Number(day.slice(8, 10))}일 ${weekdayText(day)}${holiday !== undefined ? `, ${holiday || "공휴일"}` : ""}${list.length > 0 ? `, 일정 ${list.length}건` : ""}${late > 0 ? `, 지난 일정 ${late}건` : ""}`}
                onClick={() => openDayWindow(day)}
              >
                {/* 공휴일은 날짜 옆에 이름을 적는다 (F25-c). 이름은 네이버 달력과 같게 적는다: 설날과 추석의 앞뒤 날은 이름 없이 붉은 숫자만이고,
                    그 칸의 이름(낭독기)에는 '공휴일'이 들어간다 */}
                <span className="calendar-date">{Number(day.slice(8, 10))}{holiday && <> <span className="calendar-holiday">{holiday}</span></>}</span>
                {list.slice(0, CELL_LINES).map((item) => (
                  <span key={item.id} className="calendar-item" data-status={item.status} data-late={isLate(item)}>
                    {/* 칸이 좁아 뒤가 잘리므로 이름을 앞에, 자리(학년-반-번호)는 뒤에 흐리게 (F22-b). 전엔 자리가 앞이라 '2-1-…'만 보이고 이름이 안 보였다.
                        이름만 쓰지 않는 규칙(동명이인, 4-9)은 그대로다: 자리가 뒤에 붙는다. 날짜 창과 목록도 같은 순서다('강하루 2-1-07', F25-b) */}
                    {clockText(item.starts_at)} <KindIcon kind={item.kind} />{item.student ? <>{item.student.name} <span className="calendar-code">{item.student.display_code}</span></> : scheduleHead(item)}
                  </span>
                ))}
                {list.length > CELL_LINES && <span className="calendar-more">+{list.length - CELL_LINES}</span>}
              </button>
            )
          })}
        </div>
      </div>
      {!ready && !loadError && <p className="muted">불러오는 중…</p>}
      </div>
      <aside className="calendar-side">
      {overdueList.length > 0 ? (
        // 지났는데 아직 '예정'인 학생 일정 — 상담이면 '일지 쓰기', 아니면 완료 · 취소. 제목의 수는 남은 것만(점토색) — 아래 날짜 칸 이름의 '지난 일정 N건'과 같은 말
        <div className="dash-block schedule-overdue">
          <div className="dash-label">
            <h3 className={overdueLeft > 0 ? "schedule-day-overdue" : undefined}>지난 일정</h3>  {/* 건수는 적지 않는다 (요구 사항 2026-11-13). 남은 것이 있으면 제목이 점토색이다 */}
          </div>
          {error && !activeDay && <p className="form-error">{error}</p>}
          {byDay(pageSlice(overdueList, overdueNow, OVERDUE_PAGE)).map(([day, dayItems]) => (
            <Fragment key={day}>
              <p className="schedule-day">{dayHeading(day, today)}</p>
              <ul className="schedule-list">{dayItems.map((item) => <ScheduleRow key={item.id} item={item} links={linksFor(item)} onStatus={setStatus} onLog={setLogItem} />)}</ul>
            </Fragment>
          ))}
          <Pager page={overdueNow} count={overdueCount} onPage={setOverduePage} label="지난 일정 쪽" />
        </div>
      ) : (
        <div className="dash-block">
          <div className="dash-label"><h3>지난 일정</h3></div>
          <p className="muted">{overdue === null ? "불러오는 중…" : "없습니다."}</p>
        </div>
      )}
      </aside>
      </div>
      {logItem && activeDay === null && (
        // 지난 일정 목록에서 누른 '상담일지 작성' (F25-e): 이 화면의 창으로 연다
        <Modal labelledBy="schedule-log-title" onClose={() => setLogItem(null)} className="form-modal">
          <ScheduleLog key={logItem.id} item={logItem} caseId={openCaseOf(logItem)} titleId="schedule-log-title" onSaved={() => logSaved(logItem)} onCancel={() => setLogItem(null)} />
        </Modal>
      )}
      {ready && activeDay && (
        <Modal labelledBy="calendar-day-title" onClose={closeDay} onEscape={writing ? () => setLogItem(null) : adding ? () => setAddingDay(null) : closeDay} className="calendar-day">
          <div className="dash-label modal-head">
            <h3 id="calendar-day-title">{dayHeading(activeDay, today)}{activeHoliday && <> <span className="calendar-holiday">{activeHoliday}</span></>}</h3>
            {canAdd && !adding && !writing && <button type="button" className="line-button" onClick={() => setAddingDay(activeDay)}>상담일지 추가</button>}
            <button type="button" className="line-button modal-close" onClick={() => { if (confirmLeave()) closeDay() }}>닫기</button>
          </div>
          {writing && logItem && (
            // 날짜 창 안에서 그 일정의 일지를 쓴다 (F25-e). 창을 하나 더 띄우지 않는다(창 위의 창은 Esc와 초점이 엉킨다)
            <ScheduleLog key={logItem.id} item={logItem} caseId={openCaseOf(logItem)} titleId="schedule-log-title" onSaved={() => logSaved(logItem)} onCancel={() => setLogItem(null)} />
          )}
          {adding && (
            <LogForm
              students={students}
              initialStartsAt={`${activeDay}T14:00`}
              onSaved={() => { setAddingDay(null); setVersion((count) => count + 1) }}
              onCancel={() => setAddingDay(null)}
            />
          )}
          {error && <p className="form-error">{error}</p>}
          {dayItems.length === 0 ? (
            <p className="muted">일정이 없습니다.</p>
          ) : (
            <ul className="schedule-list">
              {dayItems.map((item) => (
                <ScheduleRow key={item.id} item={item} links={linksFor(item)} onStatus={setStatus} onMove={move} onDone={finishWithNeis} onLog={(target) => { setAddingDay(null); setLogItem(target) }} />
              ))}
            </ul>
          )}
        </Modal>
      )}
    </section>
  )
}

export default SchedulePage
