import { useEffect, useRef, useState, type ReactNode, type SubmitEvent } from "react"
import { Link, useOutletContext } from "react-router"

import {
  ackAlert,
  ApiError,
  createMemo,
  deleteMemo,
  getDashboard,
  updateMemo,
  updateSchedule,
} from "../api"
import type { AlertsContext } from "../components/AppLayout"
import Clamp from "../components/Clamp"
import { TrashIcon } from "../components/Icon"
import Pager from "../components/Pager"
import LogForm from "../components/LogForm"
import Modal from "../components/Modal"
import ScheduleLog from "../components/ScheduleLog"
import ScheduleRow, { scheduleLinks } from "../components/ScheduleRow"
import StudentLabel from "../components/StudentLabel"
import {
  clockText,
  dateText,
  dayHeading,
  dayText,
  nowISO,
  studentLabel,
  timeText,
  weekdayText,
} from "../format"
import { pageCount, pageSlice } from "../paging"
import { useToast } from "../toast"
import type {
  CrisisBanner,
  DashboardOut,
  DashboardStudentRow,
  MemoOut,
  ScheduleItemOut,
  ScheduleNeisFields,
  ScheduleStatus,
} from "../types"

// 홈. 오늘 할 일만 보여 주고, 담당 학생 표와 지난 일정은 각 메뉴에 둔다
// 열 때마다 열람 기록이 남으므로, 사이드바의 폴링 값이 바뀌었을 때만 다시 불러온다
function DashboardPage() {
  const [data, setData] = useState<DashboardOut | null>(null) // null이면 불러오는 중
  const [error, setError] = useState("")
  const latest = useRef<DashboardOut | null>(null) // effect 안에서 폴링 값과 비교할 최신 대시보드
  const { pending, pollFailed, refreshPending, openAlerts } = useOutletContext<AlertsContext>()
  const [acking, setAcking] = useState<number | null>(null) // 확인 처리 중인 알림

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

  // 미확인 알림의 수나 번호가 화면과 다르면 다시 불러온다
  useEffect(() => {
    const current = latest.current
    if (pending === null || current === null) {
      return
    }
    const changed =
      pending.unacked !== current.counts.unacked_alerts ||
      pending.newest_unacked_id !== current.counts.newest_unacked_id ||
      pending.crisis_unacked !== (current.banner ? current.banner.more + 1 : 0) ||
      pending.newest_crisis_id !== (current.banner?.alert.id ?? null)
    if (changed) {
      load()
    }
  }, [pending])

  // 확인하면 띠와 카드의 수가 함께 바뀌므로 대시보드를 다시 받는다
  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    try {
      await ackAlert(alertId)
      await load()
      refreshPending()
      document.getElementById("dash-heading")?.focus() // 확인 버튼이 사라지므로 초점을 제목으로 옮긴다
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
  // 예정과 완료. 취소한 일정은 서버가 보내지 않는다
  const todays = data.schedule.filter((item) => item.starts_at.slice(0, 10) === today)
  // 지났는데 아직 예정인 학생 일정
  const overdueLeft = data.overdue.filter((item) => item.status === "planned").length
  return (
    <section className="dash">
      {data.banner && (
        <CrisisBand banner={data.banner} today={today} busy={acking !== null} onAck={ack} />
      )}
      <div className="dash-head">
        <h2 id="dash-heading" tabIndex={-1}>
          오늘의 상담 노트
        </h2>
        <span className="dash-date">
          {dateText(today)} {weekdayText(today)}
        </span>
      </div>
      {(error || pollFailed) && (
        <p className="form-error dash-notice">
          {error || "연결이 끊겨 새 알림을 받지 못하고 있습니다."}
        </p>
      )}

      <div className="dash-cards">
        <DashCard label="오늘 상담" count={todays.length}>
          <Link to="/schedule">이번 달 일정</Link>
        </DashCard>
        <DashCard label="미작성 상담일지" count={overdueLeft} urgent={overdueLeft > 0}>
          <Link to="/schedule">{overdueLeft > 0 ? "상담일지 작성" : "지난 일정 보기"}</Link>
        </DashCard>
        <DashCard
          label="미확인 알림"
          count={counts.unacked_alerts}
          urgent={counts.unacked_alerts > 0}
        >
          <button type="button" className="link-button" onClick={() => openAlerts(true)}>
            알림 보기
          </button>
        </DashCard>
      </div>

      <div className="dash-columns">
        <div className="dash-main">
          <TodayBlock todays={todays} today={today} students={data.students} onChanged={load} />
        </div>
        <aside className="dash-side">
          <MemoList memos={data.memos} />
        </aside>
      </div>
    </section>
  )
}

// urgent면 수를 강조한다
function DashCard({
  label,
  count,
  urgent = false,
  children,
}: {
  label: string
  count: number
  urgent?: boolean
  children: ReactNode
}) {
  return (
    <div className="dash-card" data-urgent={urgent}>
      <p className="dash-card-label">{label}</p>
      <p className="dash-card-count">
        <b>{count}</b>건
      </p>
      <p className="dash-card-link">{children}</p>
    </div>
  )
}

// 확인하지 않은 위기 알림. 가장 최근 한 건과 나머지 건수를 보여 준다
function CrisisBand({
  banner,
  today,
  busy,
  onAck,
}: {
  banner: CrisisBanner
  today: string
  busy: boolean
  onAck: (alertId: number) => void
}) {
  const { alert, more } = banner
  return (
    <div className="crisis-band" role="alert">
      <span className="crisis-band-label">먼저 확인해 주세요</span>
      <span className="crisis-band-text">
        <Link
          className="crisis-band-student"
          to={alert.case_id !== null ? `/cases/${alert.case_id}` : `/students/${alert.student_id}`}
        >
          <b>
            <StudentLabel student={alert} />
          </b>
        </Link>
        {", "}
        {alert.detail}, {dayText(alert.created_at, today)} {timeText(alert.created_at)}
      </span>
      {more > 0 && <span className="crisis-band-more">외 {more}건 미확인</span>}
      <span className="crisis-band-actions">
        {alert.run_id !== null && (
          <Link className="crisis-band-link" to={`/runs/${alert.run_id}`}>
            결과 보기
          </Link>
        )}
        <button
          type="button"
          className="line-button ack-button"
          disabled={busy}
          onClick={() => onAck(alert.id)}
        >
          확인
        </button>
      </span>
    </div>
  )
}

// 서버와 같은 순서. 안 한 것은 오래된 순, 끝낸 것은 최근에 끝낸 순
function sortMemos(list: MemoOut[]): MemoOut[] {
  return [...list].sort((a, b) => {
    if ((a.done_at === null) !== (b.done_at === null)) {
      return a.done_at === null ? -1 : 1
    }
    const [x, y] =
      a.done_at === null || b.done_at === null
        ? [a.created_at, b.created_at]
        : [b.done_at, a.done_at]
    return x < y ? -1 : x > y ? 1 : a.id - b.id
  })
}

// 한 페이지의 메모 수
const MEMOS_PAGE = 5

function MemoList({ memos }: { memos: MemoOut[] }) {
  const [items, setItems] = useState(memos) // 처음에는 대시보드의 값, 그 뒤에는 서버 응답으로 고친다
  const [page, setPage] = useState(0)
  const [content, setContent] = useState("")
  const [adding, setAdding] = useState(false)
  const [busyId, setBusyId] = useState<number | null>(null) // 요청 중인 메모
  const [error, setError] = useState("")

  // 성공했는지 돌려준다. 실패하면 문구만 보여 준다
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
      return // 서버도 공백만 있는 메모는 거절한다(422)
    }
    setAdding(true)
    const ok = await attempt(async () => {
      const created = await createMemo(text)
      setItems((prev) => sortMemos([...prev, created]))
      // 새 메모는 '안 한 것'의 맨 뒤에 들어가므로 그 페이지로 옮긴다
      setPage(
        Math.floor(
          sortMemos([...items, created]).findIndex((one) => one.id === created.id) / MEMOS_PAGE,
        ),
      )
    })
    if (ok) {
      setContent("") // 실패하면 쓴 글을 남겨 둔다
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
    // 끝내지 않은 메모는 지우면 되돌릴 수 없어 한 번 묻는다
    if (memo.done_at === null && !window.confirm("이 메모를 삭제할까요?")) {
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
        // 404면 이미 지워진 메모다
      }
      setItems((prev) => prev.filter((one) => one.id !== memo.id))
    })
    setBusyId(null)
  }

  const count = pageCount(items.length, MEMOS_PAGE)
  const current = Math.min(page, count - 1) // 지워서 페이지가 없어졌으면 마지막 페이지로
  return (
    <div className="dash-block">
      <div className="dash-label">
        <h3>메모</h3>
      </div>
      <ul className="memo-list">
        {pageSlice(items, current, MEMOS_PAGE).map((memo) => (
          <li key={memo.id} className="memo" data-done={memo.done_at !== null}>
            <label className="memo-check">
              <input
                id={`memo-${memo.id}`}
                type="checkbox"
                checked={memo.done_at !== null}
                disabled={busyId === memo.id}
                onChange={(e) => toggle(memo, e.target.checked)}
              />
            </label>
            <Clamp lines={3} className="memo-text" labelFor={`memo-${memo.id}`}>
              {memo.content}
            </Clamp>
            <button
              type="button"
              className="line-button trash-only"
              disabled={busyId === memo.id}
              onClick={() => remove(memo)}
              aria-label={`메모 삭제: ${memo.content}`}
              title="삭제"
            >
              <TrashIcon />
            </button>
          </li>
        ))}
      </ul>
      <Pager page={current} count={count} onPage={setPage} label="메모 쪽" />
      <form className="memo-form" onSubmit={handleAdd}>
        <input
          type="text"
          required // 공백만 있는 글은 handleAdd에서 거른다
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="+ 메모 추가"
          aria-label="새 메모"
          maxLength={500} // 서버와 같은 한도
        />
        <button type="submit" className="line-button" disabled={adding}>
          추가
        </button>
      </form>
      {error && <p className="form-error">{error}</p>}
    </div>
  )
}

// 홈의 오늘 일정. 하루 일정이 뒤로 숨지 않도록 페이지로 나누지 않는다
function TodayBlock({
  todays,
  today,
  students,
  onChanged,
}: {
  todays: ScheduleItemOut[]
  today: string
  students: DashboardStudentRow[] // 일정 추가에서 고를 학생
  onChanged: () => void
}) {
  const [adding, setAdding] = useState(false)
  const toast = useToast() // 오늘이 아닌 일정은 홈에 보이지 않으므로 알림으로 알린다
  const [error, setError] = useState("")
  const [now, setNow] = useState(nowISO) // 1분마다 갱신해서 시각이 지난 일정에 '일지 쓰기'가 나타나게 한다
  useEffect(() => {
    const timer = setInterval(() => setNow(nowISO()), 60_000)
    return () => clearInterval(timer)
  }, [])
  const rowOf = new Map(students.map((row) => [row.id, row]))
  const [logItem, setLogItem] = useState<ScheduleItemOut | null>(null) // '상담일지 작성'을 누른 일정
  // 그 학생의 진행 중인 케이스. 없으면 null
  const openCaseOf = (item: ScheduleItemOut) => {
    const latest = item.student ? rowOf.get(item.student.id)?.latest_case : null
    return latest && latest.status !== "closed" ? latest.id : null
  }

  const linksFor = (item: ScheduleItemOut) =>
    scheduleLinks(item, item.student ? rowOf.get(item.student.id) : undefined, now)

  // 학생이 없는 일정의 완료. 실패하면 던져서 줄 아래에 문구를 보여 준다
  async function finishWithNeis(item: ScheduleItemOut, fields: ScheduleNeisFields) {
    await updateSchedule(item.id, { status: "done", ...fields })
    onChanged()
  }

  // 취소는 되돌릴 수 없어 한 번 묻는다. 완료는 되돌릴 수 있다
  async function setStatus(item: ScheduleItemOut, status: ScheduleStatus) {
    if (status === "cancelled" && !window.confirm("이 일정을 취소할까요?")) {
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

  return (
    <div className="dash-block">
      <div className="dash-label">
        <h3>오늘 일정</h3>
        <Link to="/schedule">이번 달</Link>
        <button type="button" className="line-button" onClick={() => setAdding(true)}>
          상담일지 추가
        </button>
      </div>
      {adding && (
        <Modal labelledBy="log-form-title" onClose={() => setAdding(false)} className="form-modal">
          <LogForm
            students={students}
            titleId="log-form-title"
            onSaved={({ item }) => {
              setAdding(false)
              // 오늘 일정은 바로 보이므로 알리지 않는다
              if (item !== null && item.starts_at.slice(0, 10) !== today) {
                toast(
                  `${dayHeading(item.starts_at.slice(0, 10), today)} ${clockText(item.starts_at)} 일정을 잡았습니다.`,
                )
              }
              onChanged()
            }}
            onCancel={() => setAdding(false)}
          />
        </Modal>
      )}
      {logItem && (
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
            onSaved={() => {
              if (logItem.student)
                toast(`${studentLabel(logItem.student)} 상담일지를 저장했습니다.`)
              setLogItem(null)
              onChanged()
            }}
            onCancel={() => setLogItem(null)}
          />
        </Modal>
      )}
      {error && <p className="form-error">{error}</p>}
      {todays.length === 0 ? (
        <p className="muted">오늘 일정이 없습니다.</p>
      ) : (
        <ul className="schedule-list">
          {todays.map((item) => (
            <ScheduleRow
              key={item.id}
              item={item}
              links={linksFor(item)}
              onStatus={setStatus}
              onDone={finishWithNeis}
              onLog={setLogItem}
            />
          ))}
        </ul>
      )}
    </div>
  )
}

export default DashboardPage
