import { Fragment, useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link } from "react-router"

import { ackAlert, ApiError, createMemo, deleteMemo, getDashboard, getPendingAlerts, updateMemo, updateSchedule } from "../api"
import ScheduleForm from "../components/ScheduleForm"
import { clockText, dateText, dayText, nowISO, shiftDate, studentLabel, timeText, weekdayText } from "../format"
import StudentTable from "../components/StudentTable"
import { ALERT_LEVEL_LABEL, SCHEDULE_KIND_LABEL } from "../labels"
import type { CrisisBanner, DashboardAlertOut, DashboardOut, DashboardStudentRow, MemoOut, ScheduleItemOut, ScheduleStatus } from "../types"

const POLL_MS = 20_000 // 새 알림을 몇 초마다 묻나 — 설치형 PC 한 대면 폴링으로 충분 (DEV_FLOW 4-2)

// ① 대시보드 = 홈 (P4 4-1, design/MainNote.dc.html): 로그인하면 오늘 먼저 볼 것이 한 화면에
// 맨 위 띠(미확인 위기 알림) → 담당 학생 위험도순 + 메모 / 알림 내역 + 오늘 일정. 전부 내 것만 (서버가 거른다)
// 한 번 불러오고, 그 뒤엔 '새 알림이 있나'만 몇 초마다 묻는다(수와 번호만 — 열람 기록이 안 남는 주소). 바뀌었을 때만 다시 받는다
// 메모를 바꿀 때는 응답으로 메모 목록만 고친다 (대시보드를 다시 받으면 열람 기록이 그때마다 쌓인다)
function DashboardPage() {
  const [data, setData] = useState<DashboardOut | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("")
  const latest = useRef<DashboardOut | null>(null) // 폴링이 '지금 화면'과 비교하려고 — setInterval 안에서는 state가 처음 값으로 굳어 있어서 ref로 본다
  const pollFailures = useRef(0) // 폴링 연속 실패 수 — 한두 번 끊김은 조용히, 1분 넘게 끊기면 알린다
  const [acking, setAcking] = useState<number | null>(null) // 확인 처리 중인 알림 — 그동안 '확인하기'를 잠근다 (두 번 누르기 방지)

  async function load() {
    try {
      const fresh = await getDashboard()
      latest.current = fresh
      setData(fresh)
      setError("")
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  useEffect(() => {
    load()
    // 폴링: 미확인 수 · 띠에 오르는 수 · 가장 최근 미확인/위기 알림 번호 중 하나라도 바뀌면 대시보드를 다시 받는다. 탭이 안 보이면 쉰다
    const timer = setInterval(async () => {
      const current = latest.current
      if (document.hidden || current === null) {
        return
      }
      try {
        const pending = await getPendingAlerts()
        if (pollFailures.current > 0) {
          pollFailures.current = 0
          setError("") // 다시 닿으면 안내를 지운다
        }
        const changed = pending.unacked !== current.counts.unacked_alerts
          || pending.newest_unacked_id !== current.counts.newest_unacked_id
          || pending.crisis_unacked !== (current.banner ? current.banner.more + 1 : 0)
          || pending.newest_crisis_id !== (current.banner?.alert.id ?? null)
        if (changed) {
          await load()
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          return // 로그인 만료 — 이유는 만료 창이 알려 준다. 연결 실패로 세지 않는다 (다시 로그인하면 다음 폴링부터 그대로 이어진다)
        }
        pollFailures.current += 1
        if (pollFailures.current >= 3) {
          setError("연결이 끊겨 새 알림을 받지 못하고 있습니다.")
        }
      }
    }, POLL_MS)
    return () => clearInterval(timer) // 화면을 떠나면 멈춘다
  }, [])

  // 알림 확인 처리(4-2): 서버가 누가 · 언제를 남긴다. 띠 · 내역 · 숫자가 함께 바뀌니 대시보드를 다시 받는다 (의식적인 행동 한 번 = 열람 기록 한 줄)
  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    try {
      await ackAlert(alertId)
      await load()
      document.getElementById("alert-list-heading")?.focus() // 버튼(또는 띠)이 사라지니 초점을 알림 내역 제목으로 — 키보드 · 낭독기 사용자가 자리를 잃지 않게
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setAcking(null)
    }
  }

  if (data === null) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  const { today, counts } = data
  return (
    <section className="dash">
      {/* 미확인 위기 알림 띠는 화면 맨 위 — 상담사가 이 화면을 연 첫 번째 이유 (4-2-d) */}
      {data.banner && <CrisisBand banner={data.banner} today={today} busy={acking !== null} onAck={ack} />}
      <div className="dash-head">
        {/* 날짜는 손글씨체 — 화면 표기 규칙(2026-09-10)에서 손글씨를 허락한 유일한 자리 */}
        <span className="dash-date">{dateText(today)} {weekdayText(today)}</span>
        <h2>오늘의 상담 노트</h2>
        <p className="dash-counts">
          담당 학생 <b>{counts.students}</b>명 · 진행 중 케이스 <b>{counts.open_cases}</b>건 ·
          이번 주 상담 <b>{counts.week_sessions}</b>건 · 재검사 예정 <b>{counts.retests_planned}</b>건
        </p>
      </div>
      {error && <p className="form-error dash-notice">{error}</p>}

      <div className="dash-columns">
        <div className="dash-main">
          <StudentBlock rows={data.students} today={today} />
          <MemoList memos={data.memos} />
        </div>
        {/* 오른쪽은 오늘 · 내일 일정이 먼저 — 긴 알림 내역 아래로 밀리지 않게 (4-2-d 검토) */}
        <aside className="dash-side">
          <ScheduleList items={data.schedule} later={data.later} overdue={data.overdue} today={today} students={data.students} onChanged={load} />
          <AlertList alerts={data.alerts} unacked={counts.unacked_alerts} today={today} busy={acking !== null} onAck={ack} />
        </aside>
      </div>
    </section>
  )
}

// 맨 위 붉은 띠: 아직 확인하지 않은 위기 알림만 — 가장 최근 1건 + 외 N건. '확인하기'가 띠에서 할 일, 결과는 링크로
function CrisisBand({ banner, today, busy, onAck }: { banner: CrisisBanner; today: string; busy: boolean; onAck: (alertId: number) => void }) {
  const { alert, more } = banner
  return (
    <div className="crisis-band" role="alert">
      <span className="crisis-band-label">먼저 확인해 주세요</span>
      <span className="crisis-band-text">
        {/* 학생 코드는 케이스로 (케이스가 없으면 학생 화면으로) — 알림 → 결과 → 케이스를 돌지 않게 (4-4) */}
        <Link className="crisis-band-student" to={alert.case_id !== null ? `/cases/${alert.case_id}` : `/students/${alert.student_id}`}>
          <b>{studentLabel(alert)}</b>
        </Link>
        {" · "}{alert.detail} · {dayText(alert.created_at, today)} {timeText(alert.created_at)}
      </span>
      {more > 0 && <span className="crisis-band-more">외 {more}건 미확인</span>}
      <span className="crisis-band-actions">
        {alert.run_id !== null && <Link className="crisis-band-link" to={`/runs/${alert.run_id}`}>결과 보기</Link>}
        <button type="button" className="ack-button" disabled={busy} onClick={() => onAck(alert.id)}>확인하기</button>
      </span>
    </div>
  )
}

// 담당 학생 · 위험도순 — 표는 학생 목록과 같은 부품(components/StudentTable) (4-4)
function StudentBlock({ rows, today }: { rows: DashboardStudentRow[]; today: string }) {
  return (
    <div className="dash-block">
      <div className="dash-label">
        <h3>담당 학생 · 위험도순</h3>
        <Link to="/students">학생 목록</Link>
      </div>
      {rows.length === 0 ? <p className="muted">담당 학생이 없습니다.</p> : <StudentTable rows={rows} today={today} />}
    </div>
  )
}

// 서버와 같은 순서: 아직 안 한 것(오래된 순) → 끝낸 것(최근에 끝낸 순). 메모를 고친 뒤 화면에서 다시 줄을 세울 때 쓴다
function sortMemos(list: MemoOut[]): MemoOut[] {
  return [...list].sort((a, b) => {
    if ((a.done_at === null) !== (b.done_at === null)) {
      return a.done_at === null ? -1 : 1
    }
    const [x, y] = a.done_at === null || b.done_at === null ? [a.created_at, b.created_at] : [b.done_at, a.done_at]
    return x < y ? -1 : x > y ? 1 : a.id - b.id
  })
}

// 메모: 체크 목록. 쓰기 · 끝냄 · 지우기 — 서버 응답으로 목록만 고친다 (대시보드 전체를 다시 받지 않는다)
function MemoList({ memos }: { memos: MemoOut[] }) {
  const [items, setItems] = useState(memos) // 처음 값은 대시보드에서, 그 뒤엔 응답으로 직접 고친다
  const [content, setContent] = useState("")
  const [adding, setAdding] = useState(false)
  const [busyId, setBusyId] = useState<number | null>(null) // 요청 중인 메모 — 그 줄의 체크 · 지우기를 잠근다 (두 번 누르기 방지)
  const [error, setError] = useState("")

  // 하나의 요청을 보내고 성공했는지 돌려준다. 실패하면 문구만 보여 주고 화면은 그대로
  async function attempt(task: () => Promise<void>): Promise<boolean> {
    setError("")
    try {
      await task()
      return true
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      return false
    }
  }

  async function handleAdd(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = content.trim()
    if (text === "") {
      return // 서버도 공백만은 받지 않는다 (422) — 보내기 전에 막는다
    }
    setAdding(true)
    const ok = await attempt(async () => {
      const created = await createMemo(text)
      setItems((prev) => sortMemos([...prev, created]))
    })
    if (ok) {
      setContent("") // 실패했으면 쓴 글을 남겨 둔다 — 다시 보낼 수 있게
    }
    setAdding(false)
  }

  async function toggle(memo: MemoOut, done: boolean) {
    setBusyId(memo.id)
    await attempt(async () => {
      const updated = await updateMemo(memo.id, { done })
      setItems((prev) => sortMemos(prev.map((one) => (one.id === updated.id ? updated : one))))
    })
    setBusyId(null)
  }

  async function remove(memo: MemoOut) {
    // 아직 안 한 메모는 되돌릴 수 없으니 한 번 더 묻는다 (상담일지 지우기와 같은 이유). 끝낸 메모를 치우는 건 일상이라 바로
    if (memo.done_at === null && !window.confirm("이 메모를 지울까요?")) {
      return
    }
    setBusyId(memo.id)
    await attempt(async () => {
      try {
        await deleteMemo(memo.id)
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 404)) {
          throw err
        }
        // 404 = 이미 없음 (연타 등) — 지우려던 결과와 같으니 성공으로 본다. 대시보드는 내 메모만 보여 주므로 남의 메모일 수는 없다
      }
      setItems((prev) => prev.filter((one) => one.id !== memo.id))
    })
    setBusyId(null)
  }

  return (
    <div className="dash-block">
      <div className="dash-label"><h3>메모</h3></div>
      <ul className="memo-list">
        {items.map((memo) => (
          <li key={memo.id} className="memo" data-done={memo.done_at !== null}>
            <label>
              <input
                type="checkbox"
                checked={memo.done_at !== null}
                disabled={busyId === memo.id}
                onChange={(e) => toggle(memo, e.target.checked)}
              />
              <span className="memo-text">{memo.content}</span>
            </label>
            <button
              type="button"
              className="memo-delete"
              disabled={busyId === memo.id}
              onClick={() => remove(memo)}
              aria-label={`메모 지우기: ${memo.content}`} // 화면 낭독기에 어느 메모인지 — 보이는 글자 '지우기'는 그대로
            >
              지우기
            </button>
          </li>
        ))}
      </ul>
      <form className="memo-form" onSubmit={handleAdd}>
        <input
          type="text"
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="+ 메모 추가"
          aria-label="새 메모"
          maxLength={500} // 서버와 같은 한도
        />
        <button type="submit" disabled={adding || content.trim() === ""}>추가</button>
      </form>
      {error && <p className="form-error">{error}</p>}
    </div>
  )
}

// 알림 내역: 최근 20건. 줄마다 결과 화면으로. '미확인 N'은 20건 너머까지 센 서버 값. 미확인이면 '확인하기'
const ALERTS_OPEN = 5 // 확인한 알림은 '최근에 확인한' 5건까지 펼치고 나머지는 '지난 알림 더 보기' 뒤에 — 미확인은 모두 보인다 (4-4)

function AlertList({ alerts, unacked, today, busy, onAck }: {
  alerts: DashboardAlertOut[]
  unacked: number
  today: string
  busy: boolean
  onAck: (alertId: number) => void
}) {
  const [showAll, setShowAll] = useState(false)
  const acked = alerts.filter((alert) => alert.acknowledged_at !== null)
  // 펼칠 5건은 '확인한 시각'이 늦은 순 — 만든 순으로 고르면 오래된 알림을 방금 확인했을 때 그 줄이 '더 보기' 뒤로 숨는다. 표시 순서(만든 순)는 그대로
  const recent = new Set(
    [...acked]
      .sort((a, b) => (a.acknowledged_at === b.acknowledged_at ? b.id - a.id : (a.acknowledged_at ?? "") < (b.acknowledged_at ?? "") ? 1 : -1))
      .slice(0, ALERTS_OPEN)
      .map((alert) => alert.id),
  )
  const shown = showAll ? alerts : alerts.filter((alert) => alert.acknowledged_at === null || recent.has(alert.id))
  const hidden = alerts.length - shown.length
  return (
    <div className="dash-block">
      <div className="dash-label">
        <h3 id="alert-list-heading" tabIndex={-1}>알림 내역</h3>  {/* tabIndex -1 : 확인 처리 뒤 초점을 받을 수 있게 (Tab 순서엔 안 들어감) */}
        {unacked > 0 && <span className="badge-crisis">미확인 {unacked}</span>}
      </div>
      {alerts.length === 0 ? (
        <p className="muted">알림이 없습니다.</p>
      ) : (
        <ul className="alert-list">
          {shown.map((alert) => (
            // data-acked : 확인한 알림은 흐리게, 미확인 위기 알림의 시각 줄은 점토색 (시안)
            <li key={alert.id} className="alert-item" data-level={alert.level} data-acked={alert.acknowledged_at !== null}>
              {alert.run_id !== null
                ? <Link to={`/runs/${alert.run_id}`}><b>{studentLabel(alert)}</b> · {alert.detail}</Link>
                : <span><b>{studentLabel(alert)}</b> · {alert.detail}</span>}
              <span className="alert-when">
                {dayText(alert.created_at, today)} {clockText(alert.created_at)} ·{" "}
                {alert.acknowledged_at === null ? "미확인" : `${alert.acknowledged_by_name ?? "상담사"} 확인`}
                {alert.level === "check" && <> · {ALERT_LEVEL_LABEL.check}{alert.answer_changed && " (답 바뀜)"}</>}
              </span>
              {alert.acknowledged_at === null && (
                <button type="button" className="ack-button" disabled={busy} onClick={() => onAck(alert.id)} aria-label={`확인하기: ${studentLabel(alert)} ${alert.detail}`}>
                  확인하기
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {hidden > 0 && (
        <button type="button" className="link-button" onClick={() => setShowAll(true)}>지난 알림 더 보기</button>
      )}
      {showAll && acked.length > ALERTS_OPEN && (
        <button type="button" className="link-button" onClick={() => setShowAll(false)}>접기</button>
      )}
    </div>
  )
}

// 오늘 일정 (+ 내일, 지난 일정, 그리고 접힌 '이후 일정'). 학생 일정은 "2-1-07 강하루 · 개인상담", 학생 없는 일정은 제목으로.
// '일정 추가'로 잡고, 예정인 일정은 완료 · 취소할 수 있다 (4-6). 지났는데 아직 '예정'인 상담은 '일지 쓰기'로 케이스의 일지 칸을 열고, 저장하면 완료가 된다 (4-7)
function ScheduleList({ items, later, overdue, today, students, onChanged }: {
  items: ScheduleItemOut[] // 오늘 · 내일
  later: ScheduleItemOut[] // 모레부터 전부 — 잡은 것을 찾아 취소 · 완료할 자리 (주간 일정 화면 ⑪ 전까지)
  overdue: ScheduleItemOut[] // 지났는데 아직 '예정'인 것(2주 안) — 일지를 쓰거나 완료 · 취소할 것
  today: string
  students: DashboardStudentRow[] // 일정 추가 칸의 학생 고르기, 그리고 줄의 학생 코드 · '일지 쓰기'가 갈 케이스 (홈의 담당 학생 표와 같은 목록)
  onChanged: () => void // 잡거나 바꾼 뒤 — 대시보드를 다시 받는다 (학생 표의 '다음 일정'도 같이 바뀌므로)
}) {
  const [adding, setAdding] = useState(false)
  const [showLater, setShowLater] = useState(false) // '이후 일정'을 펼쳤는가 — 평소엔 접어 둔다 (알림 내역이 아래로 밀리지 않게)
  const [error, setError] = useState("")
  const todays = items.filter((item) => item.starts_at.slice(0, 10) === today)
  const tomorrows = items.filter((item) => item.starts_at.slice(0, 10) !== today)
  const [now, setNow] = useState(nowISO) // 분마다 다시 잰다 — 홈을 열어 둔 채 시각이 지나면 그 줄에 '일지 쓰기' · '검사 시작'이 나타나게 (4-7 검토)
  useEffect(() => {
    const timer = setInterval(() => setNow(nowISO()), 60_000)
    return () => clearInterval(timer)
  }, [])
  const rowOf = new Map(students.map((row) => [row.id, row]))

  // 줄에 붙는 링크 (4-7). 학생 코드 → 케이스(없으면 학생 화면) — 띠 · 표와 같은 규칙 (4-4).
  // '일지 쓰기' → 시각이 지난 개인상담 · 보호자 상담 일정에만: 진행 중 케이스의 일지 칸을 그 일정의 시각으로 연다(케이스가 없거나 종결이면 학생 화면 = 접수 — ?schedule=&at=는 접수를 거쳐도 따라간다).
  //   보호자 상담은 ?kind=guardian — 일지 구분이 '보호자 상담'으로 열려 회기로 세어지지 않는다 (4-10, 결정 18).
  // '검사 시작' → 시각이 된 재검사 일정에만: 학생 · 검사를 고른 채로 검사 시작 화면
  function linksFor(item: ScheduleItemOut): RowLinks {
    const row = item.student ? rowOf.get(item.student.id) : undefined
    if (!row) {
      return {}
    }
    const started = item.status === "planned" && item.starts_at.slice(0, 16) <= now
    const openCase = row.latest_case && row.latest_case.status !== "closed" ? row.latest_case : null
    const query = `?schedule=${item.id}&at=${item.starts_at.slice(0, 16)}${item.kind === "guardian" ? "&kind=guardian" : ""}`
    return {
      code: row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`,
      log: started && (item.kind === "counseling" || item.kind === "guardian") ? `${openCase ? `/cases/${openCase.id}` : `/students/${row.id}`}${query}` : undefined,
      assess: started && item.kind === "retest" && item.assessment_id ? `/assess?student=${row.id}&assessment=${item.assessment_id}` : undefined,
    }
  }

  // 완료 · 취소 · 되돌리기: 화면에서 사라져 되돌릴 수 없는 것만 한 번 묻는다 — 취소, 그리고 오늘 전 일정의 완료(지난 일정 묶음은 '예정'만 보여서 완료하면 어디에도 안 남는다).
  // 오늘 이후의 완료는 흐리게 남고 '되돌리기'로 되살릴 수 있어 묻지 않는다 (4-6 · 4-7 검토)
  async function setStatus(item: ScheduleItemOut, status: ScheduleStatus) {
    const vanishes = status === "cancelled" || (status === "done" && item.starts_at.slice(0, 10) < today)
    if (vanishes && !window.confirm(status === "cancelled" ? "이 일정을 취소할까요?" : "이 일정을 완료할까요?")) {
      return
    }
    setError("")
    try {
      await updateSchedule(item.id, { status })
      onChanged()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  const rows = (list: ScheduleItemOut[]) => list.map((item) => <ScheduleRow key={item.id} item={item} links={linksFor(item)} onStatus={setStatus} />)

  return (
    <div className="dash-block">
      <div className="dash-label">
        <h3>일정</h3>
        {!adding && <button type="button" className="link-button" onClick={() => setAdding(true)}>일정 추가</button>}
      </div>
      {adding && (
        <ScheduleForm
          students={students}
          onSaved={(item) => {
            setAdding(false)
            if (item.starts_at.slice(0, 10) > shiftDate(today, 1)) {
              setShowLater(true) // 모레 이후 일정은 오늘 · 내일에 안 보인다 — 저장된 것을 '이후 일정'에서 바로 보여 준다
            }
            onChanged()
          }}
          onCancel={() => setAdding(false)}
        />
      )}
      {error && <p className="form-error">{error}</p>}
      {overdue.length > 0 && (
        // 지났는데 아직 '예정'인 일정 — 상담이면 '일지 쓰기', 아니면 완료 · 취소. 없으면 묶음 자체가 안 보인다
        <div className="schedule-overdue">
          <p className="schedule-day schedule-day-overdue">지난 일정 {overdue.length}건</p>
          {byDay(overdue).map(([day, dayItems]) => (
            <Fragment key={day}>
              <p className="schedule-day">{dayText(day, today)}{day !== shiftDate(today, -1) && ` ${weekdayText(day)}`}</p>
              <ul className="schedule-list">{rows(dayItems)}</ul>
            </Fragment>
          ))}
        </div>
      )}
      {items.length === 0 && <p className="muted">오늘 · 내일 일정이 없습니다.</p>}
      {todays.length > 0 && (
        <>
          <p className="schedule-day">오늘</p>
          <ul className="schedule-list">{rows(todays)}</ul>
        </>
      )}
      {tomorrows.length > 0 && (
        <>
          <p className="schedule-day">내일</p>
          <ul className="schedule-list">{rows(tomorrows)}</ul>
        </>
      )}
      {later.length > 0 && (
        <div className="schedule-later">
          <button type="button" className="link-button" onClick={() => setShowLater(!showLater)}>
            {showLater ? "이후 일정 접기" : `이후 일정 ${later.length}건 더 보기`}
          </button>
          {showLater && byDay(later).map(([day, dayItems]) => (
            <Fragment key={day}>
              <p className="schedule-day">{dateText(day, today)} {weekdayText(day)}</p>
              <ul className="schedule-list">{rows(dayItems)}</ul>
            </Fragment>
          ))}
        </div>
      )}
    </div>
  )
}

// 시각순 목록을 날짜별로 묶는다 — [["2026-10-27", [그날 일정…]], …]
function byDay(items: ScheduleItemOut[]): [string, ScheduleItemOut[]][] {
  const groups: [string, ScheduleItemOut[]][] = []
  for (const item of items) {
    const day = item.starts_at.slice(0, 10)
    const last = groups[groups.length - 1]
    if (last && last[0] === day) {
      last[1].push(item)
    } else {
      groups.push([day, [item]])
    }
  }
  return groups
}

type RowLinks = { code?: string; log?: string; assess?: string } // 학생 코드 · '일지 쓰기' · '검사 시작'이 갈 곳 (없으면 안 그린다)

function ScheduleRow({ item, links, onStatus }: { item: ScheduleItemOut; links: RowLinks; onStatus: (item: ScheduleItemOut, status: ScheduleStatus) => void }) {
  const kind = SCHEDULE_KIND_LABEL[item.kind] ?? item.kind
  const head = item.student ? studentLabel(item.student) : (item.title ?? kind) // 굵은 앞부분: '2-1-07 강하루' 또는 제목
  // 뒤에 붙는 설명: 종류(앞부분에 이미 들어 있으면 생략) · 검사 이름
  const what = [head === kind || item.title?.includes(kind) ? null : kind, item.assessment_name].filter(Boolean).join(" · ")
  return (
    <li className="schedule-item" data-status={item.status}>
      <span className="schedule-time">{clockText(item.starts_at)}</span>
      <span className="schedule-body">
        <span className="schedule-who">{links.code ? <Link to={links.code}><b>{head}</b></Link> : <b>{head}</b>}{what && ` · ${what}`}</span>
        {item.note && <span className="schedule-note">{item.note}</span>}
        {item.status === "planned" && (
          <span className="schedule-actions">
            {links.log && <Link to={links.log}>일지 쓰기</Link>}
            {links.assess && <Link to={links.assess}>검사 시작</Link>}
            <button type="button" className="link-button" onClick={() => onStatus(item, "done")}>완료</button>
            <button type="button" className="link-button" onClick={() => onStatus(item, "cancelled")}>취소</button>
          </span>
        )}
        {item.status === "done" && (
          <span className="schedule-actions">
            <button type="button" className="link-button" onClick={() => onStatus(item, "planned")}>되돌리기</button>
          </span>
        )}
      </span>
    </li>
  )
}

export default DashboardPage
