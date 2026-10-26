import { useEffect, useState } from "react"
import { useSearchParams } from "react-router"

import { ApiError, getSchedule, getStudents, updateSchedule } from "../api"
import ScheduleForm from "../components/ScheduleForm"
import ScheduleRow, { byDay, scheduleHead, scheduleLinks } from "../components/ScheduleRow"
import { clockText, dayHeading, monthCells, monthText, nowISO, shiftMonth, todayISO, weekdayText } from "../format"
import { STUDENT_KINDS } from "../labels"
import type { ScheduleItemOut, ScheduleStatus, StudentListItem } from "../types"

const CELL_LINES = 3 // 날짜 칸에 보이는 줄 수 — 넘치면 '+n', 전체는 아래 날짜 패널에서

// 월간 일정 화면 (4-11, 결정 20): 한 달을 한눈에 — 월요일 시작 7칸. 날짜를 누르면 아래에 그 날의 일정이 홈과 같은 줄로 나오고,
// 거기서 완료 · 취소 · 일지 쓰기 · 검사 시작 · 시각 옮기기, 그리고 그 날짜로 채워진 일정 추가. 홈은 '지금 처리할 것'(지난 · 오늘 · 내일), 여기는 앞뒤를 훑어보고 잡는 곳.
// 주소에 ?month=2026-11 — 케이스에서 돌아오거나 새로 고쳐도 그 달. 시안 ⑪은 주간이었으나 사용자 요청으로 월간 하나로
function SchedulePage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const today = todayISO()
  const thisMonth = today.slice(0, 7)
  const monthParam = searchParams.get("month") ?? ""
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(monthParam) ? monthParam : thisMonth // 깨진 값은 이번 달
  const cells = monthCells(month)
  const [loaded, setLoaded] = useState<{ month: string; items: ScheduleItemOut[] } | null>(null) // 받아 둔 달의 일정 (취소 빼고). 달을 넘기는 동안엔 전 달 것이 남는다 — 날짜로 찾으니 섞이지 않는다
  const [students, setStudents] = useState<StudentListItem[]>([]) // 줄의 학생 코드 · 일지 쓰기가 갈 케이스, 일정 추가의 학생 고르기 — 들어올 때 한 번만(부를 때마다 열람 기록이 남으므로)
  const [selected, setSelected] = useState<string | null>(null) // 누른 날짜 — 이번 달에서 없으면 오늘
  const [addingDay, setAddingDay] = useState<string | null>(null) // 일정 추가 칸을 연 날짜 — 다른 날을 고르거나 옮기면 저절로 닫힌다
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

  // 주소의 ?month= 를 바꿔 쓴다(replace) — 뒤로 가기가 달마다 멈추지 않고 이 화면에 오기 전으로
  function setMonthParam(next: string) {
    setSearchParams(next === thisMonth ? {} : { month: next }, { replace: true })
  }

  function goMonth(next: string) {
    setMonthParam(next)
    setSelected(null) // 이번 달이면 오늘, 아니면 고른 날 없음
  }

  // 완료 · 취소 · 되돌리기: 취소만 묻는다 — 완료한 일정은 달력에서 사라지지 않고 흐리게 남아 되돌릴 수 있다 (홈은 지난 일정의 완료도 묻는다 — 거기선 사라지므로)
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

  // 시각 옮기기: 서버가 범위를 본다(오늘 0시부터 1년 — 지난 날짜면 422 문구가 줄 아래에). 옮긴 날짜로 패널이 따라가고, 격자에 없는 날이면 그 달로
  async function move(item: ScheduleItemOut, startsAt: string) {
    await updateSchedule(item.id, { starts_at: startsAt })
    const day = startsAt.slice(0, 10)
    setSelected(day)
    if (!cells.includes(day)) {
      setMonthParam(day.slice(0, 7))
    }
    setVersion((count) => count + 1)
  }

  const rowOf = new Map(students.map((row) => [row.id, row]))
  const ready = loaded !== null && loaded.month === month // 이 달을 받았는가 — 날짜 패널은 그때부터 (아니면 '일정이 없습니다'가 먼저 보인다)
  const byDate = new Map(byDay(loaded?.items ?? []))
  const activeDay = selected !== null && cells.includes(selected) ? selected : (month === thisMonth ? today : null) // 달을 바꾸면 전 달의 선택은 버린다. 이번 달은 늘 오늘부터
  const dayItems = activeDay ? (byDate.get(activeDay) ?? []) : []
  const adding = addingDay !== null && addingDay === activeDay
  const isLate = (item: ScheduleItemOut) => item.status === "planned" && item.starts_at.slice(0, 10) < today && STUDENT_KINDS.includes(item.kind) // 날짜가 지났는데 아직 '예정' — 홈 '지난 일정'과 같은 기준 · 같은 신호(점토색)
  const weekdays = cells.slice(0, 7).map((day) => weekdayText(day).charAt(0)) // 월 … 일

  return (
    <section className="calendar">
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
                aria-current={day === today ? "date" : undefined}
                aria-label={`${Number(day.slice(5, 7))}월 ${Number(day.slice(8, 10))}일 ${weekdayText(day)}${list.length > 0 ? ` · 일정 ${list.length}건` : ""}`}
                onClick={() => setSelected(day)}
              >
                <span className="calendar-date">{Number(day.slice(8, 10))}</span>
                {list.slice(0, CELL_LINES).map((item) => (
                  <span key={item.id} className="calendar-item" data-status={item.status} data-late={isLate(item)}>
                    {clockText(item.starts_at)} {scheduleHead(item)}
                  </span>
                ))}
                {list.length > CELL_LINES && <span className="calendar-more">+{list.length - CELL_LINES}</span>}
              </button>
            )
          })}
        </div>
      </div>
      {!ready && !loadError && <p className="muted">불러오는 중…</p>}
      {ready && activeDay && (
        <div className="calendar-day">
          <div className="dash-label">
            <h3>{dayHeading(activeDay, today)}</h3>
            {activeDay >= today && !adding && <button type="button" className="link-button" onClick={() => setAddingDay(activeDay)}>일정 추가</button>}
          </div>
          {adding && (
            <ScheduleForm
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
                <ScheduleRow key={item.id} item={item} links={scheduleLinks(item, item.student ? rowOf.get(item.student.id) : undefined, now)} onStatus={setStatus} onMove={move} />
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}

export default SchedulePage
