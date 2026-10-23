import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link } from "react-router"

import { ackAlert, ApiError, createMemo, deleteMemo, getDashboard, getPendingAlerts, updateMemo } from "../api"
import { clockText, dateText, dayText, timeText, weekdayText } from "../format"
import { ALERT_LEVEL_LABEL, RISK_LABEL, SCHEDULE_KIND_LABEL } from "../labels"
import type { CrisisBanner, DashboardAlertOut, DashboardOut, DashboardStudentRow, MemoOut, ScheduleItemOut } from "../types"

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
      } catch {
        pollFailures.current += 1 // 401이면 apiFetch가 로그인 화면으로 보낸다
        if (pollFailures.current >= 3) {
          setError("새 알림을 확인하지 못하고 있어요. 서버 연결을 확인해 주세요.")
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
    return error ? <p className="form-error">{error}</p> : <p className="muted">오늘의 노트를 펼치는 중…</p>
  }

  const { today, counts } = data
  return (
    <section className="dash">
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

      {data.banner && <CrisisBand banner={data.banner} today={today} busy={acking !== null} onAck={ack} />}

      <div className="dash-columns">
        <div className="dash-main">
          <StudentTable rows={data.students} today={today} />
          <MemoList memos={data.memos} />
        </div>
        <aside className="dash-side">
          <AlertList alerts={data.alerts} unacked={counts.unacked_alerts} today={today} busy={acking !== null} onAck={ack} />
          <ScheduleList items={data.schedule} today={today} />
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
        <b>{alert.display_code}</b> · {alert.detail} · {dayText(alert.created_at, today)} {timeText(alert.created_at)}
      </span>
      {more > 0 && <span className="crisis-band-more">외 {more}건 미확인</span>}
      <span className="crisis-band-actions">
        {alert.run_id !== null && <Link className="crisis-band-link" to={`/runs/${alert.run_id}`}>결과 보기</Link>}
        <button type="button" className="ack-button" disabled={busy} onClick={() => onAck(alert.id)}>확인하기</button>
      </span>
    </div>
  )
}

// 담당 학생 · 위험도순 (학생 목록과 같은 순서). 줄의 학생 코드는 케이스로, 케이스가 없으면 학생 화면으로
function StudentTable({ rows, today }: { rows: DashboardStudentRow[]; today: string }) {
  return (
    <div className="dash-block">
      <div className="dash-label">
        <h3>담당 학생 · 위험도순</h3>
        <Link to="/students">전체 보기</Link>
      </div>
      {rows.length === 0 ? (
        <p className="muted">담당 학생이 없습니다.</p>
      ) : (
        <table className="student-table dash-table">
          <thead>
            <tr>
              <th scope="col">학생</th><th scope="col">위험도</th><th scope="col">최근 검사</th>
              <th scope="col">마지막 상담</th><th scope="col">다음 일정</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => <StudentRow key={row.id} row={row} today={today} />)}
          </tbody>
        </table>
      )}
    </div>
  )
}

function StudentRow({ row, today }: { row: DashboardStudentRow; today: string }) {
  const run = row.latest_run
  const next = row.next_schedule_at
  return (
    <tr>
      <td className="code">
        <Link to={row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`}>{row.display_code}</Link>
      </td>
      <td>
        {row.latest_case
          ? <span className="risk" data-risk={row.latest_case.risk_level}>{RISK_LABEL[row.latest_case.risk_level]}</span>
          : <span className="muted">—</span>}
      </td>
      <td>
        {run ? (
          <Link to={`/runs/${run.id}`} className="dash-run">
            {run.assessment_name}{" "}
            {run.total_score !== null
              ? <><b>{run.total_score}</b>점 · {run.band_label}</>
              // 총점이 없는 이유는 둘: 아직 제출 전 / 건너뛴 문항이 많아 산출 불가 (검사 이력 표와 같은 규칙)
              : <span className="muted">{run.finished_at === null ? "제출 전" : "산출 불가"}</span>}
          </Link>
        ) : <span className="muted">—</span>}
      </td>
      <td>{row.last_note_at ? dateText(row.last_note_at, today) : <span className="muted">—</span>}</td>
      <td>
        {next
          ? `${dayText(next, today)}${next.slice(0, 10) === today ? ` ${timeText(next)}` : ""}` // 오늘 오후 2시 · 내일 · 10월 31일
          : <span className="muted">—</span>}
      </td>
    </tr>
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
    if (memo.done_at === null && !window.confirm("이 메모를 지울까요? 지우면 되돌릴 수 없습니다.")) {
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
      {items.length === 0 && <p className="muted">메모가 없습니다.</p>}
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
function AlertList({ alerts, unacked, today, busy, onAck }: {
  alerts: DashboardAlertOut[]
  unacked: number
  today: string
  busy: boolean
  onAck: (alertId: number) => void
}) {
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
          {alerts.map((alert) => (
            // data-acked : 확인한 알림은 흐리게, 미확인 위기 알림의 시각 줄은 점토색 (시안)
            <li key={alert.id} className="alert-item" data-level={alert.level} data-acked={alert.acknowledged_at !== null}>
              {alert.run_id !== null
                ? <Link to={`/runs/${alert.run_id}`}><b>{alert.display_code}</b> · {alert.detail}</Link>
                : <span><b>{alert.display_code}</b> · {alert.detail}</span>}
              <span className="alert-when">
                {dayText(alert.created_at, today)} {clockText(alert.created_at)} ·{" "}
                {alert.acknowledged_at === null ? "아직 확인하지 않았어요" : `${alert.acknowledged_by_name ?? "상담사"} 확인`}
                {alert.level === "check" && <> · {ALERT_LEVEL_LABEL.check}{alert.answer_changed && " (답 바뀜)"}</>}
              </span>
              {alert.acknowledged_at === null && (
                <button type="button" className="ack-button" disabled={busy} onClick={() => onAck(alert.id)} aria-label={`확인하기: ${alert.display_code} ${alert.detail}`}>
                  확인하기
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// 오늘 일정 (+ 내일). 학생 일정은 "중2-A-07 · 개인상담", 학생 없는 일정은 제목으로
function ScheduleList({ items, today }: { items: ScheduleItemOut[]; today: string }) {
  const todays = items.filter((item) => item.starts_at.slice(0, 10) === today)
  const tomorrows = items.filter((item) => item.starts_at.slice(0, 10) !== today)
  return (
    <div className="dash-block">
      <div className="dash-label"><h3>오늘 일정</h3></div>
      {items.length === 0 && <p className="muted">오늘 · 내일 일정이 없습니다.</p>}
      {todays.length > 0 && <ul className="schedule-list">{todays.map((item) => <ScheduleRow key={item.id} item={item} />)}</ul>}
      {tomorrows.length > 0 && (
        <>
          <p className="schedule-day">내일</p>
          <ul className="schedule-list">{tomorrows.map((item) => <ScheduleRow key={item.id} item={item} />)}</ul>
        </>
      )}
    </div>
  )
}

function ScheduleRow({ item }: { item: ScheduleItemOut }) {
  const kind = SCHEDULE_KIND_LABEL[item.kind] ?? item.kind
  const head = item.student ? item.student.display_code : (item.title ?? kind) // 굵은 앞부분: 학생 코드 또는 제목
  // 뒤에 붙는 설명: 종류(앞부분에 이미 들어 있으면 생략) · 검사 이름
  const what = [head === kind || item.title?.includes(kind) ? null : kind, item.assessment_name].filter(Boolean).join(" · ")
  return (
    <li className="schedule-item" data-status={item.status}>
      <span className="schedule-time">{clockText(item.starts_at)}</span>
      <span className="schedule-body">
        <span className="schedule-who"><b>{head}</b>{what && ` · ${what}`}</span>
        {item.note && <span className="schedule-note">{item.note}</span>}
      </span>
    </li>
  )
}

export default DashboardPage
