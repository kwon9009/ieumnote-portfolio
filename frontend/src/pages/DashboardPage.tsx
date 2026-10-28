import { Fragment, useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useOutletContext, useSearchParams } from "react-router"

import { ackAlert, ApiError, createMemo, deleteMemo, getDashboard, updateMemo, updateSchedule } from "../api"
import AlertRow from "../components/AlertRow"
import type { AlertsContext } from "../components/AppLayout"
import { Icon } from "../components/Icon"
import Pager from "../components/Pager"
import ScheduleForm from "../components/ScheduleForm"
import ScheduleRow, { byDay, scheduleLinks } from "../components/ScheduleRow"
import { clockText, dateText, dayHeading, dayText, nowISO, shiftDate, studentLabel, timeText, weekdayText, weekEndOf } from "../format"
import { pageCount, pageParam, pageSlice } from "../paging"
import StudentTable from "../components/StudentTable"
import type { AlertRowOut, CrisisBanner, DashboardCounts, DashboardOut, DashboardStudentRow, MemoOut, ScheduleItemOut, ScheduleStatus } from "../types"

// ① 대시보드 = 홈 (P4 4-1, design/MainNote.dc.html): 로그인하면 오늘 먼저 볼 것이 한 화면에
// 맨 위 띠(미확인 위기 알림) → 담당 학생 위험도순 + 메모 / 알림 내역 + 오늘 일정. 전부 내 것만 (서버가 거른다)
// 한 번 불러오고, 그 뒤엔 머리말이 몇 초마다 묻는 '새 알림이 있나'(수와 번호만 — 열람 기록이 안 남는 주소, F2에서 머리말로)를 받아 바뀌었을 때만 다시 받는다
// 메모를 바꿀 때는 응답으로 메모 목록만 고친다 (대시보드를 다시 받으면 열람 기록이 그때마다 쌓인다)
function DashboardPage() {
  const [data, setData] = useState<DashboardOut | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("")
  const latest = useRef<DashboardOut | null>(null) // 폴링 값을 '지금 화면'과 비교하려고 — 효과 안에서 늘 최신 대시보드를 본다
  const { pending, pollFailed, refreshPending } = useOutletContext<AlertsContext>() // 머리말의 폴링 (F2)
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
  }, [])

  // 머리말 폴링이 새 값을 받으면: 미확인 수 · 띠에 오르는 수 · 가장 최근 미확인/위기 알림 번호 중 하나라도 이 화면과 다르면 대시보드를 다시 받는다
  useEffect(() => {
    const current = latest.current
    if (pending === null || current === null) {
      return
    }
    const changed = pending.unacked !== current.counts.unacked_alerts
      || pending.newest_unacked_id !== current.counts.newest_unacked_id
      || pending.crisis_unacked !== (current.banner ? current.banner.more + 1 : 0)
      || pending.newest_crisis_id !== (current.banner?.alert.id ?? null)
    if (changed) {
      load()
    }
  }, [pending])

  // 알림 확인 처리(4-2): 서버가 누가 · 언제를 남긴다. 띠 · 내역 · 숫자가 함께 바뀌니 대시보드를 다시 받는다 (의식적인 행동 한 번 = 열람 기록 한 줄)
  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    try {
      await ackAlert(alertId)
      await load()
      refreshPending() // 머리말의 알림 수도 바로 — 다음 폴링을 기다리지 않게 (F2)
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
        <h2>오늘의 상담 노트</h2>
        {/* 날짜는 제목 뒤 작은 글자 (F4-3, 피드백 ⑫ — 손글씨체를 걷음) */}
        <span className="dash-date">{dateText(today)} {weekdayText(today)}</span>
        {/* 머리엔 숫자를 두지 않는다 — 담당 수 · 진행 중 케이스 · 이번 주 상담 · 재검사 예정은 표 · 일정 칸과 겹치고 할 일로 이어지지 않는다 (F4-3 사용자 리뷰) */}
      </div>
      {(error || pollFailed) && <p className="form-error dash-notice">{error || "연결이 끊겨 새 알림을 받지 못하고 있습니다."}</p>}

      <div className="dash-columns">
        <div className="dash-main">
          <StudentBlock rows={data.students} counts={counts} today={today} />
          <MemoList memos={data.memos} />
        </div>
        {/* 오른쪽은 일정(지난 일정 · 오늘)이 먼저 — 긴 알림 내역 아래로 밀리지 않게 (4-2-d 검토, F1) */}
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
        <button type="button" className="line-button ack-button" disabled={busy} onClick={() => onAck(alert.id)}>확인하기</button>
      </span>
    </div>
  )
}

// 담당 학생 · 위험도순 — 표는 학생 목록과 같은 부품(components/StudentTable) (4-4).
// 10명씩 쪽으로(F4-2) — 첫 쪽이 가장 급한 학생(서버의 순서). 지금 쪽은 주소의 ?page= — 케이스에 갔다가 '뒤로' 오면 보던 쪽으로
const STUDENTS_PAGE = 10

function StudentBlock({ rows, counts, today }: { rows: DashboardStudentRow[]; counts: DashboardCounts; today: string }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const count = pageCount(rows.length, STUDENTS_PAGE)
  const page = Math.min(pageParam(searchParams.get("page")), count - 1) // 학생이 줄어 쪽이 없어졌으면 마지막 쪽
  return (
    <div className="dash-block">
      <div className="dash-label">
        <h3>담당 학생 · 위험도순</h3>
        <Link to="/students">학생 목록</Link>
      </div>
      <RiskBand counts={counts} />
      {rows.length === 0 ? <p className="muted">담당 학생이 없습니다.</p> : <StudentTable rows={pageSlice(rows, page, STUDENTS_PAGE)} today={today} />}
      {/* replace : 쪽마다 '뒤로'가 멈추지 않게 (월간 일정의 ?month= 와 같은 규칙) */}
      <Pager page={page} count={count} onPage={(next) => setSearchParams(next === 0 ? {} : { page: String(next + 1) }, { replace: true })} label="담당 학생 쪽" />
    </div>
  )
}

// 표 위 관심군 수 (F4-3, 피드백 ②⑥ — 사용자 리뷰 '꼭 필요한 것만'): 첫 쪽 표에서 안 보이는 관심군만 한 줄로. 쪽과 상관없이 담당 전체, 글자만(누르지 않는다).
// 묶음 둘 — 진행 중 케이스 없는 자살위험 · 우선관리군(표에서 진행 중 케이스 뒤로 밀린 줄, 서버가 표의 줄 순서와 같은 갈래로 센다)과
// 아무도 맡지 않은 자살위험 · 우선관리군(학생 목록 '담당 없음' 칩과 같은 계산). 0인 이름 · 묶음은 숨기고, 넷 다 0이면 줄도 없다.
// 묶음 사이 공백은 낭독기 · 복사에서 숫자가 다음 말에 붙지 않게
function RiskBand({ counts }: { counts: DashboardCounts }) {
  const num = (key: string, value: number) => <b data-count={key}>{value}</b>
  const flagged = (key: string, suicide: number, priority: number) => ( // '자살위험 N · 우선관리군 N' — 0인 이름은 뺀다
    <>{suicide > 0 && <>자살위험 {num(`${key}-suicide`, suicide)}</>}{suicide > 0 && priority > 0 && " · "}{priority > 0 && <>우선관리군 {num(`${key}-priority`, priority)}</>}</>
  )
  const { suicide_outside: suicide, priority_outside: priority, unassigned_suicide: freeSuicide, unassigned_priority: freePriority } = counts
  const groups = [
    (suicide > 0 || priority > 0) && <span key="outside">진행 중 케이스 없는 {flagged("outside", suicide, priority)}</span>,
    (freeSuicide > 0 || freePriority > 0) && <span key="free">담당 없는 {flagged("free", freeSuicide, freePriority)}</span>,
  ].filter(Boolean)
  if (groups.length === 0) {
    return null
  }
  return <p className="risk-counts">{groups.map((group, i) => <Fragment key={i}>{i > 0 && " "}{group}</Fragment>)}</p>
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

// 메모: 체크 목록. 쓰기 · 끝냄 · 지우기 — 서버 응답으로 목록만 고친다 (대시보드 전체를 다시 받지 않는다). 5개씩 쪽으로 (F4-2)
const MEMOS_PAGE = 5

function MemoList({ memos }: { memos: MemoOut[] }) {
  const [items, setItems] = useState(memos) // 처음 값은 대시보드에서, 그 뒤엔 응답으로 직접 고친다
  const [page, setPage] = useState(0)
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
      // 새 메모는 '아직 안 한 것'의 맨 뒤(오래된 순)라 다음 쪽일 수 있다 — 그 쪽으로 넘겨 쓴 메모가 보이게
      setPage(Math.floor(sortMemos([...items, created]).findIndex((one) => one.id === created.id) / MEMOS_PAGE))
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
    // 아직 안 한 메모는 진짜 지워져 되돌릴 수 없으니 한 번 더 묻는다(메모는 기록물이 아니다 — 상담일지는 P5-5부터 '지운 일지'로 가므로 묻지 않는다). 끝낸 메모를 치우는 건 일상이라 바로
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

  const count = pageCount(items.length, MEMOS_PAGE)
  const current = Math.min(page, count - 1) // 지워서 쪽이 없어졌으면 마지막 쪽
  return (
    <div className="dash-block">
      <div className="dash-label"><h3>메모</h3></div>
      <ul className="memo-list">
        {pageSlice(items, current, MEMOS_PAGE).map((memo) => (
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
              className="line-button"
              disabled={busyId === memo.id}
              onClick={() => remove(memo)}
              aria-label={`메모 지우기: ${memo.content}`} // 화면 낭독기에 어느 메모인지 — 보이는 글자 '지우기'는 그대로
            >
              지우기
            </button>
          </li>
        ))}
      </ul>
      <Pager page={current} count={count} onPage={setPage} label="메모 쪽" />
      <form className="memo-form" onSubmit={handleAdd}>
        <input
          type="text"
          required // 빈 칸으로 '추가'를 누르면 브라우저가 이 칸을 가리킨다(다른 폼과 같이). 공백만은 handleAdd가 거른다
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="+ 메모 추가"
          aria-label="새 메모"
          maxLength={500} // 서버와 같은 한도
        />
        <button type="submit" className="line-button" disabled={adding}>추가</button>  {/* 한 줄 폼의 제출은 테두리. 빈 칸은 위 required가 가리킨다 — 잠가 두면 흐린 단추가 거의 안 보인다 (F4-3) */}
      </form>
      {error && <p className="form-error">{error}</p>}
    </div>
  )
}

// 알림 내역: 최근 20건(전체는 머리말 '알림' 창 — F2). 미확인이 먼저, 5건씩 쪽으로(F4-2 — 전엔 미확인 전부 + 확인한 것 5건, 4-4).
// 미확인이 다섯을 넘으면 다음 쪽에도 있다 — 제목 옆 '미확인 N'은 20건 너머까지 센 서버 값이라 늘 전체 수. 줄마다 결과 화면으로, 미확인이면 '확인하기'
const ALERTS_PAGE = 5

function AlertList({ alerts, unacked, today, busy, onAck }: {
  alerts: AlertRowOut[]
  unacked: number
  today: string
  busy: boolean
  onAck: (alertId: number) => void
}) {
  const [page, setPage] = useState(0)
  // 미확인 → 확인한 것. 미확인은 서버 순서(만든 시각이 늦은 것부터), 확인한 것은 '확인한 시각'이 늦은 것부터 —
  // 오래된 알림을 방금 확인해도 그 줄이 남은 미확인 바로 뒤에 '○○ 확인'으로 남는다(4-4 검토와 같은 까닭. 남은 미확인이 다섯보다 적으면 같은 쪽)
  const acked = alerts
    .filter((alert) => alert.acknowledged_at !== null)
    .sort((a, b) => (a.acknowledged_at === b.acknowledged_at ? b.id - a.id : (a.acknowledged_at ?? "") < (b.acknowledged_at ?? "") ? 1 : -1))
  const ordered = [...alerts.filter((alert) => alert.acknowledged_at === null), ...acked]
  const count = pageCount(ordered.length, ALERTS_PAGE)
  const current = Math.min(page, count - 1) // 다시 받아 줄이 줄었으면 마지막 쪽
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
          {pageSlice(ordered, current, ALERTS_PAGE).map((alert) => <AlertRow key={alert.id} alert={alert} today={today} busy={busy} onAck={onAck} />)}  {/* 머리말 알림 창(F2)과 같은 줄 */}
        </ul>
      )}
      <Pager page={current} count={count} onPage={setPage} label="알림 내역 쪽" />
    </div>
  )
}

// 일정 (홈, F1 — 피드백 ③ · ⑪): 지난 일정(일지 안 쓴 상담, 4-7) + 오늘만. 내일부터는 수만 한 줄 — 앞뒤를 훑어보고 잡는 곳은 월간 일정(4-11).
// 지난 일정은 5건씩 쪽으로, 그 쪽 안에서 날짜별로 묶는다 (F4-2). 오늘 일정은 나누지 않는다 — 하루 일정이 쪽 뒤로 숨지 않게
// 학생 일정은 "2-1-07 강하루 · 개인상담", 학생 없는 일정은 제목으로. 줄은 월간 화면과 같은 부품(ScheduleRow). 지난 일정을 완료하면 그 날엔 흐리게 남는다(되돌리기)
const OVERDUE_PAGE = 5

function ScheduleList({ items, later, overdue, today, students, onChanged }: {
  items: ScheduleItemOut[] // 오늘 · 내일 (서버가 보내는 그대로 — 내일은 수만 센다)
  later: ScheduleItemOut[] // 모레부터 — '이번 주 남은 일정' 수만 센다
  overdue: ScheduleItemOut[] // 지났는데 아직 '예정'인 학생 일정(2주 안) + 오늘 완료한 것(흐리게)
  today: string
  students: DashboardStudentRow[] // 일정 추가 칸의 학생 고르기, 그리고 줄의 학생 코드 · '일지 쓰기'가 갈 케이스 (홈의 담당 학생 표와 같은 목록)
  onChanged: () => void // 잡거나 바꾼 뒤 — 대시보드를 다시 받는다 (학생 표의 '다음 일정'도 같이 바뀌므로)
}) {
  const [adding, setAdding] = useState(false)
  const [saved, setSaved] = useState<ScheduleItemOut | null>(null) // 방금 잡은 '오늘 밖' 일정 — 홈엔 줄이 생기지 않으니 한 줄로 알린다
  const [error, setError] = useState("")
  const todays = items.filter((item) => item.starts_at.slice(0, 10) === today)
  const tomorrow = shiftDate(today, 1)
  const weekEnd = weekEndOf(today) // 이번 주 일요일
  const ahead = [...items, ...later].filter((item) => item.status === "planned" && item.starts_at.slice(0, 10) > today)
  const tomorrowCount = ahead.filter((item) => item.starts_at.slice(0, 10) === tomorrow).length
  const weekCount = ahead.filter((item) => item.starts_at.slice(0, 10) <= weekEnd).length
  const overdueLeft = overdue.filter((item) => item.status === "planned").length // 아직 남은 지난 일정 — 오늘 완료한 것은 흐리게 보이되 세지 않는다
  // 처음 열 때는 아직 남은(예정) 지난 일정이 있는 첫 쪽 — 일지를 쓰고 돌아오면 오늘 완료한(흐린) 줄만 든 쪽이 아니라 남은 일부터.
  // 연 뒤엔 그대로 — 완료 · 되돌리기로 쪽이 바뀌지 않게(흐린 줄은 제자리에 남는다, F1)
  const [overduePage, setOverduePage] = useState(() => Math.floor(Math.max(0, overdue.findIndex((item) => item.status === "planned")) / OVERDUE_PAGE))
  const overdueCount = pageCount(overdue.length, OVERDUE_PAGE)
  const overdueNow = Math.min(overduePage, overdueCount - 1) // 처리해서 줄이 줄었으면 마지막 쪽
  const [now, setNow] = useState(nowISO) // 분마다 다시 잰다 — 홈을 열어 둔 채 시각이 지나면 그 줄에 '일지 쓰기' · '검사 시작'이 나타나게 (4-7 검토)
  useEffect(() => {
    const timer = setInterval(() => setNow(nowISO()), 60_000)
    return () => clearInterval(timer)
  }, [])
  const rowOf = new Map(students.map((row) => [row.id, row]))

  // 줄에 붙는 링크(학생 코드 · 일지 쓰기 · 검사 시작)는 월간 화면과 같은 규칙 — components/ScheduleRow.scheduleLinks (4-7 · 4-11)
  const linksFor = (item: ScheduleItemOut) => scheduleLinks(item, item.student ? rowOf.get(item.student.id) : undefined, now)

  // 완료 · 취소 · 되돌리기: 취소만 묻는다 — 완료한 일정은 홈에서도 흐리게 남아 '되돌리기'로 되살릴 수 있다(지난 일정은 완료한 그 날 동안, F1). 취소한 것은 어디에도 안 보인다
  async function setStatus(item: ScheduleItemOut, status: ScheduleStatus) {
    if (status === "cancelled" && !window.confirm("이 일정을 취소할까요?")) {
      return
    }
    setError("")
    setSaved(null)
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
        {!adding && <button type="button" className="line-button" onClick={() => { setAdding(true); setSaved(null) }}>일정 추가</button>}
        <Link to="/schedule">이번 달</Link>  {/* 월간 일정 화면 (4-11) — 맨 뒤라야 오른쪽 끝, 담당 학생 블록의 '학생 목록'과 같은 자리 */}
      </div>
      {adding && (
        <ScheduleForm
          students={students}
          onSaved={(item) => {
            setAdding(false)
            setSaved(item.starts_at.slice(0, 10) === today ? null : item) // 오늘 것은 줄이 바로 생긴다
            onChanged()
          }}
          onCancel={() => setAdding(false)}
        />
      )}
      <div role="status">  {/* 늘 있는 알림 자리 — 글이 생기면 낭독기가 읽는다 (줄이 생기지 않는 저장이라 이것이 유일한 확인) */}
        {saved && <p className="schedule-saved">{dayHeading(saved.starts_at.slice(0, 10), today)} {clockText(saved.starts_at)} 일정을 잡았습니다.</p>}
      </div>
      {error && <p className="form-error">{error}</p>}
      {overdue.length > 0 && (
        // 지났는데 아직 '예정'인 일정 — 상담이면 '일지 쓰기', 아니면 완료 · 취소. 오늘 완료한 것은 흐리게 남는다. 없으면 묶음 자체가 안 보인다
        <div className="schedule-overdue">
          <p className={overdueLeft > 0 ? "schedule-day schedule-day-overdue" : "schedule-day"}>{overdueLeft > 0 ? <><Icon name="late" />지난 일정 {overdueLeft}건</> : "지난 일정"}</p>  {/* 점토색 · '!'는 남은 것이 있을 때만 — 월간 달력 칸의 '!'와 같은 뜻 (F4-4) */}
          {byDay(pageSlice(overdue, overdueNow, OVERDUE_PAGE)).map(([day, dayItems]) => (
            <Fragment key={day}>
              <p className="schedule-day">{dayHeading(day, today)}</p>
              <ul className="schedule-list">{rows(dayItems)}</ul>
            </Fragment>
          ))}
          <Pager page={overdueNow} count={overdueCount} onPage={setOverduePage} label="지난 일정 쪽" />
        </div>
      )}
      <p className="schedule-day">오늘</p>
      {todays.length === 0 ? <p className="muted">오늘 일정이 없습니다.</p> : <ul className="schedule-list">{rows(todays)}</ul>}
      <p className="schedule-ahead">내일 {tomorrowCount}건 · 이번 주 남은 일정 {weekCount}건</p>
    </div>
  )
}

export default DashboardPage
