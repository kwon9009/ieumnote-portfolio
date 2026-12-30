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
import {
  clockText,
  dateText,
  dayHeading,
  monthCells,
  monthText,
  nowISO,
  scheduleRange,
  shiftDate,
  shiftMonth,
  studentLabel,
  todayISO,
  weekdayText,
} from "../format"
import { STUDENT_KINDS } from "../labels"
import { pageCount, pageSlice } from "../paging"
import { useToast } from "../toast"
import type { ScheduleItemOut, ScheduleNeisFields, ScheduleStatus, StudentListItem } from "../types"

const CELL_LINES = 4 // 날짜 칸에 보이는 줄 수. 넘으면 '+n'으로 줄인다
const OVERDUE_DAYS = 14 // 서버의 대시보드에서 보여 주는 지난 일정과 같은 범위(일)
const OVERDUE_PAGE = 5 // 한 페이지의 줄 수

// 달력 칸을 스크린 리더가 읽는 글. 예: "12월 31일 목요일, 일정 2건"
function cellLabel(day: string, holiday: string | undefined, count: number, late: number): string {
  const parts = [`${dateText(day)} ${weekdayText(day)}`]
  if (holiday !== undefined) parts.push(holiday || "공휴일")
  if (count > 0) parts.push(`일정 ${count}건`)
  if (late > 0) parts.push(`지난 일정 ${late}건`)
  return parts.join(", ")
}

// 월간 일정 화면. 보고 있는 달은 주소(?month=2026-11)에 남는다
// 날짜를 누르면 그날의 일정이 창으로 뜬다. 지났는데 아직 예정인 학생 일정은 옆의 '지난 일정'에 모아 보여 준다
function SchedulePage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const today = todayISO()
  const thisMonth = today.slice(0, 7)
  const monthParam = searchParams.get("month") ?? ""
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(monthParam) ? monthParam : thisMonth // 형식이 틀리면 이번 달
  const cells = monthCells(month)
  // 달을 넘기는 동안에는 앞 달의 일정이 남아 있다
  const [loaded, setLoaded] = useState<{ month: string; items: ScheduleItemOut[] } | null>(null)
  // 부를 때마다 열람 기록이 남으므로 처음 한 번만 받는다
  const [students, setStudents] = useState<StudentListItem[]>([])
  const [openDay, setOpenDay] = useState<string | null>(null) // 창을 연 날짜
  // '상담일지 작성'을 누른 일정. 날짜 창에서 눌렀으면 그 창 안에, 지난 일정에서 눌렀으면 새 창에 양식을 연다
  const [logItem, setLogItem] = useState<ScheduleItemOut | null>(null)
  const [addingDay, setAddingDay] = useState<string | null>(null)
  const toast = useToast() // 다른 날로 옮긴 일정은 이 창에서 사라지므로 알림으로 알린다
  const [loadError, setLoadError] = useState("")
  const [error, setError] = useState("")
  const [version, setVersion] = useState(0) // 일정을 바꿀 때마다 1씩 늘려 다시 받는다
  const [now, setNow] = useState(nowISO) // 1분마다 갱신해서 시각이 지난 일정에 '일지 쓰기'가 나타나게 한다
  useEffect(() => {
    const timer = setInterval(() => setNow(nowISO()), 60_000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    getStudents()
      .then(setStudents)
      .catch(() => setStudents([])) // 받지 못해도 일정은 볼 수 있다
  }, [])

  // 2주 전부터 어제까지의 예정인 학생 일정과 오늘 완료한 일정
  // null이면 불러오는 중. 받지 못하면 빈 배열
  const [overdue, setOverdue] = useState<ScheduleItemOut[] | null>(null)
  useEffect(() => {
    let stale = false
    getSchedule(shiftDate(today, -OVERDUE_DAYS), shiftDate(today, -1))
      .then((list) => {
        if (!stale)
          setOverdue(
            list.filter(
              (item) =>
                STUDENT_KINDS.includes(item.kind) &&
                (item.status === "planned" ||
                  (item.status === "done" &&
                    item.done_at !== null &&
                    item.done_at.slice(0, 10) === today)),
            ),
          )
      })
      .catch(() => {
        if (!stale) setOverdue([])
      })
    return () => {
      stale = true
    }
  }, [today, version])
  // 처음에는 남은 일정이 있는 첫 페이지를 연다
  const [overduePage, setOverduePage] = useState<number | null>(null)
  useEffect(() => {
    if (overdue !== null && overduePage === null) {
      setOverduePage(
        Math.floor(
          Math.max(
            0,
            overdue.findIndex((item) => item.status === "planned"),
          ) / OVERDUE_PAGE,
        ),
      )
    }
  }, [overdue, overduePage])

  useEffect(() => {
    let stale = false // 달을 빨리 넘기면 늦게 온 응답이 새 달을 덮을 수 있다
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
    return () => {
      stale = true
    }
  }, [month, version])

  // 날짜로 찾으므로 달을 넘겨도 모아 둔다
  const [holidays, setHolidays] = useState<Map<string, string>>(() => new Map())
  useEffect(() => {
    const range = monthCells(month)
    getHolidays(range[0], range[range.length - 1])
      .then((list) =>
        setHolidays(
          (known) => new Map([...known, ...list.map((one) => [one.date, one.name] as const)]),
        ),
      )
      .catch(() => {})
  }, [month])

  // 뒤로 가기가 달마다 멈추지 않도록 replace로 바꾼다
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

  // 취소는 되돌릴 수 없어 한 번 묻는다. 완료는 되돌릴 수 있다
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

  // 학생이 없는 일정의 완료. 실패하면 던져서 줄 아래에 문구를 보여 준다
  async function finishWithNeis(item: ScheduleItemOut, fields: ScheduleNeisFields) {
    await updateSchedule(item.id, { status: "done", ...fields })
    setVersion((count) => count + 1)
  }

  // 창은 원래 날짜에 그대로 두고 옮긴 날짜를 알려 준다
  async function move(item: ScheduleItemOut, startsAt: string) {
    await updateSchedule(item.id, { starts_at: startsAt })
    toast(`${dayHeading(startsAt.slice(0, 10), today)} ${startsAt.slice(11, 16)}으로 옮겼습니다.`)
    setVersion((count) => count + 1)
  }

  const rowOf = new Map(students.map((row) => [row.id, row]))
  // 받기 전에 '일정이 없습니다'가 먼저 보이지 않게 한다
  const ready = loaded !== null && loaded.month === month
  const byDate = new Map(byDay(loaded?.items ?? []))
  // 달이 바뀌면 앞 달의 창은 닫는다
  const activeDay = openDay !== null && cells.includes(openDay) ? openDay : null
  const dayItems = activeDay ? (byDate.get(activeDay) ?? []) : []
  const activeHoliday = activeDay ? holidays.get(activeDay) : undefined
  const adding = addingDay !== null && addingDay === activeDay
  // 그 학생의 진행 중인 케이스. 없으면 null
  const openCaseOf = (item: ScheduleItemOut) => {
    const latest = item.student ? rowOf.get(item.student.id)?.latest_case : null
    return latest && latest.status !== "closed" ? latest.id : null
  }
  function logSaved(item: ScheduleItemOut) {
    if (item.student) toast(`${studentLabel(item.student)} 상담일지를 저장했습니다.`)
    setLogItem(null)
    setVersion((count) => count + 1)
  }
  const writing = logItem !== null && activeDay !== null
  const range = scheduleRange(today)
  // 깜빡하고 적지 못한 상담을 그 날짜에 적을 수 있게 지난 날짜도 허용한다
  const canAdd =
    activeDay !== null && activeDay >= range.min.slice(0, 10) && activeDay <= range.max.slice(0, 10)
  // 날짜가 지났는데 아직 예정인 일정
  const isLate = (item: ScheduleItemOut) =>
    item.status === "planned" &&
    item.starts_at.slice(0, 10) < today &&
    STUDENT_KINDS.includes(item.kind)
  const weekdays = cells.slice(0, 7).map((day) => weekdayText(day).charAt(0))
  const overdueList = overdue ?? []
  // 오늘 완료한 일정은 세지 않는다
  const overdueLeft = overdueList.filter((item) => item.status === "planned").length
  const overdueCount = pageCount(overdueList.length, OVERDUE_PAGE)
  // 줄이 줄어 페이지가 없어졌으면 마지막 페이지로
  const overdueNow = Math.min(overduePage ?? 0, overdueCount - 1)
  const linksFor = (item: ScheduleItemOut) =>
    scheduleLinks(item, item.student ? rowOf.get(item.student.id) : undefined, now)

  return (
    <section className="calendar">
      <div className="calendar-columns">
        <div className="calendar-main">
          <div className="calendar-head">
            <button
              type="button"
              className="link-button calendar-arrow"
              aria-label="지난달"
              onClick={() => goMonth(shiftMonth(month, -1))}
            >
              ‹
            </button>
            <h2>{monthText(month)}</h2>
            <button
              type="button"
              className="link-button calendar-arrow"
              aria-label="다음 달"
              onClick={() => goMonth(shiftMonth(month, 1))}
            >
              ›
            </button>
            {month !== thisMonth && (
              <button type="button" className="link-button" onClick={() => goMonth(thisMonth)}>
                오늘
              </button>
            )}
          </div>
          {loadError && <p className="form-error">{loadError}</p>}
          <div className="calendar-scroll">
            <div className="calendar-grid">
              {weekdays.map((name) => (
                <div key={name} className="calendar-weekday">
                  {name}
                </div>
              ))}
              {cells.map((day, index) => {
                const list = byDate.get(day) ?? []
                const late = list.filter(isLate).length // '+n'으로 숨은 줄까지 센다
                const holiday = holidays.get(day) // 설날과 추석의 앞뒤 날은 이름 없이 빈 문자열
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
                    aria-label={cellLabel(day, holiday, list.length, late)}
                    onClick={() => openDayWindow(day)}
                  >
                    <span className="calendar-date">
                      {Number(day.slice(8, 10))}
                      {holiday && (
                        <>
                          {" "}
                          <span className="calendar-holiday">{holiday}</span>
                        </>
                      )}
                    </span>
                    {list.slice(0, CELL_LINES).map((item) => (
                      <span
                        key={item.id}
                        className="calendar-item"
                        data-status={item.status}
                        data-late={isLate(item)}
                      >
                        {/* 칸이 좁아 뒤가 잘리므로 이름을 앞에 둔다 */}
                        {clockText(item.starts_at)} <KindIcon kind={item.kind} />
                        {item.student ? (
                          <>
                            {item.student.name}{" "}
                            <span className="calendar-code">{item.student.display_code}</span>
                          </>
                        ) : (
                          scheduleHead(item)
                        )}
                      </span>
                    ))}
                    {list.length > CELL_LINES && (
                      <span className="calendar-more">+{list.length - CELL_LINES}</span>
                    )}
                  </button>
                )
              })}
            </div>
          </div>
          {!ready && !loadError && <p className="muted">불러오는 중…</p>}
        </div>
        <aside className="calendar-side">
          {overdueList.length > 0 ? (
            <div className="dash-block schedule-overdue">
              <div className="dash-label">
                <h3 className={overdueLeft > 0 ? "schedule-day-overdue" : undefined}>지난 일정</h3>
              </div>
              {error && !activeDay && <p className="form-error">{error}</p>}
              {byDay(pageSlice(overdueList, overdueNow, OVERDUE_PAGE)).map(([day, dayItems]) => (
                <Fragment key={day}>
                  <p className="schedule-day">{dayHeading(day, today)}</p>
                  <ul className="schedule-list">
                    {dayItems.map((item) => (
                      <ScheduleRow
                        key={item.id}
                        item={item}
                        links={linksFor(item)}
                        onStatus={setStatus}
                        onLog={setLogItem}
                      />
                    ))}
                  </ul>
                </Fragment>
              ))}
              <Pager
                page={overdueNow}
                count={overdueCount}
                onPage={setOverduePage}
                label="지난 일정 쪽"
              />
            </div>
          ) : (
            <div className="dash-block">
              <div className="dash-label">
                <h3>지난 일정</h3>
              </div>
              <p className="muted">{overdue === null ? "불러오는 중…" : "없습니다."}</p>
            </div>
          )}
        </aside>
      </div>
      {logItem && activeDay === null && (
        <Modal
          labelledBy="schedule-log-title"
          onClose={() => setLogItem(null)}
          className="form-modal"
        >
          <ScheduleLog
            key={logItem.id}
            item={logItem}
            caseId={openCaseOf(logItem)}
            titleId="schedule-log-title"
            onSaved={() => logSaved(logItem)}
            onCancel={() => setLogItem(null)}
          />
        </Modal>
      )}
      {ready && activeDay && (
        <Modal
          labelledBy="calendar-day-title"
          onClose={closeDay}
          onEscape={writing ? () => setLogItem(null) : adding ? () => setAddingDay(null) : closeDay}
          className="calendar-day"
        >
          <div className="dash-label modal-head">
            <h3 id="calendar-day-title">
              {dayHeading(activeDay, today)}
              {activeHoliday && (
                <>
                  {" "}
                  <span className="calendar-holiday">{activeHoliday}</span>
                </>
              )}
            </h3>
            {canAdd && !adding && !writing && (
              <button type="button" className="line-button" onClick={() => setAddingDay(activeDay)}>
                상담일지 추가
              </button>
            )}
            <button
              type="button"
              className="line-button modal-close"
              onClick={() => {
                if (confirmLeave()) closeDay()
              }}
            >
              닫기
            </button>
          </div>
          {writing && logItem && (
            // 창 위에 창을 띄우면 Esc와 초점이 엉키므로 날짜 창 안에서 연다
            <ScheduleLog
              key={logItem.id}
              item={logItem}
              caseId={openCaseOf(logItem)}
              titleId="schedule-log-title"
              onSaved={() => logSaved(logItem)}
              onCancel={() => setLogItem(null)}
            />
          )}
          {adding && (
            <LogForm
              students={students}
              initialStartsAt={`${activeDay}T14:00`}
              onSaved={() => {
                setAddingDay(null)
                setVersion((count) => count + 1)
              }}
              onCancel={() => setAddingDay(null)}
            />
          )}
          {error && <p className="form-error">{error}</p>}
          {dayItems.length === 0 ? (
            <p className="muted">일정이 없습니다.</p>
          ) : (
            <ul className="schedule-list">
              {dayItems.map((item) => (
                <ScheduleRow
                  key={item.id}
                  item={item}
                  links={linksFor(item)}
                  onStatus={setStatus}
                  onMove={move}
                  onDone={finishWithNeis}
                  onLog={(target) => {
                    setAddingDay(null)
                    setLogItem(target)
                  }}
                />
              ))}
            </ul>
          )}
        </Modal>
      )}
    </section>
  )
}

export default SchedulePage
