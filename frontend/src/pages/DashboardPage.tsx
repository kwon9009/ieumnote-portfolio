import { useEffect, useRef, useState, type ReactNode, type SubmitEvent } from "react"
import { Link, useOutletContext } from "react-router"

import { ackAlert, ApiError, createMemo, deleteMemo, getDashboard, updateMemo, updateSchedule } from "../api"
import type { AlertsContext } from "../components/AppLayout"
import Clamp from "../components/Clamp"
import { TrashIcon } from "../components/Icon"
import Pager from "../components/Pager"
import LogForm from "../components/LogForm"
import Modal from "../components/Modal"
import ScheduleLog from "../components/ScheduleLog"
import ScheduleRow, { scheduleLinks } from "../components/ScheduleRow"
import StudentLabel from "../components/StudentLabel"
import { clockText, dateText, dayHeading, dayText, nowISO, studentLabel, timeText, weekdayText } from "../format"
import { pageCount, pageSlice } from "../paging"
import { useToast } from "../toast"
import type { CrisisBanner, DashboardOut, DashboardStudentRow, MemoOut, ScheduleItemOut, ScheduleNeisFields, ScheduleStatus } from "../types"

// ① 대시보드 = 홈 (P4 4-1 → 결정 60, 2026-11-02): 홈은 오늘 할 일만 — 다른 상담 도구 홈과 같은 짜임.
// 맨 위 띠(미확인 위기 알림) → 숫자 카드 셋(오늘 상담 · 일지 안 쓴 상담 · 미확인 알림, 카드마다 그다음 할 일 링크 하나) → 오늘 일정 / 메모.
// 담당 학생 표는 '학생 목록' 메뉴에(같은 표), 지난 일정(일지 안 쓴 상담) 목록은 '일정' 메뉴 맨 위에, 알림 내역은 헤더 '알림' 창에(F2) — 홈에 다시 두지 않는다
// ("홈이 너무 복잡하다 — 당일 일정만, 다른 상담 도구처럼", 2026-11-02).
// 전부 내 것만 (서버가 거른다). 한 번 불러오고, 그 뒤엔 헤더가 몇 초마다 묻는 '새 알림이 있나'(수와 번호만 — 열람 기록이 안 남는 주소)를 받아 바뀌었을 때만 다시 받는다
// 메모를 바꿀 때는 응답으로 메모 목록만 고친다 (대시보드를 다시 받으면 열람 기록이 그때마다 쌓인다)
function DashboardPage() {
  const [data, setData] = useState<DashboardOut | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("")
  const latest = useRef<DashboardOut | null>(null) // 폴링 값을 '지금 화면'과 비교하려고 — 효과 안에서 늘 최신 대시보드를 본다
  const { pending, pollFailed, refreshPending, openAlerts } = useOutletContext<AlertsContext>() // 헤더의 폴링 · 알림 창 (F2)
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

  // 헤더 폴링이 새 값을 받으면: 미확인 수 · 띠에 오르는 수 · 가장 최근 미확인/위기 알림 번호 중 하나라도 이 화면과 다르면 대시보드를 다시 받는다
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

  // 띠의 알림 확인 처리(4-2): 서버가 누가 · 언제를 남긴다. 띠 · 카드의 수가 함께 바뀌니 대시보드를 다시 받는다 (의식적인 행동 한 번 = 열람 기록 한 줄)
  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    try {
      await ackAlert(alertId)
      await load()
      refreshPending() // 헤더의 알림 수도 바로 — 다음 폴링을 기다리지 않게 (F2)
      document.getElementById("dash-heading")?.focus() // 띠(와 그 단추)가 사라지니 초점을 화면 제목으로 — 키보드 · 스크린 리더 사용자가 자리를 잃지 않게. 확인한 알림은 헤더 '알림' 창에 남는다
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
  const todays = data.schedule.filter((item) => item.starts_at.slice(0, 10) === today) // 취소한 것은 서버가 안 보낸다 — 예정 · 완료가 오늘 상담 수
  const overdueLeft = data.overdue.filter((item) => item.status === "planned").length // 지났는데 아직 예정인 학생 일정 = 일지 안 쓴 상담 (목록은 일정 화면 맨 위)
  return (
    <section className="dash">
      {/* 미확인 위기 알림 띠는 화면 맨 위 — 상담사가 이 화면을 연 첫 번째 이유 (4-2-d) */}
      {data.banner && <CrisisBand banner={data.banner} today={today} busy={acking !== null} onAck={ack} />}
      <div className="dash-head">
        <h2 id="dash-heading" tabIndex={-1}>오늘의 상담 노트</h2>  {/* tabIndex -1 : 띠에서 확인한 뒤 초점을 받을 수 있게 (Tab 순서엔 안 들어감) */}
        {/* 날짜는 제목 뒤 작은 글자 (F4-3, 피드백 ⑫ — 손글씨체를 걷음) */}
        <span className="dash-date">{dateText(today)} {weekdayText(today)}</span>
      </div>
      {(error || pollFailed) && <p className="form-error dash-notice">{error || "연결이 끊겨 새 알림을 받지 못하고 있습니다."}</p>}

      {/* 숫자 카드 셋 — 셋 다 그다음 할 일로 이어진다(숫자는 할 일로 이어지거나 놓칠 학생을 막는 것만, F4-3). 관심군 수는 학생 목록 위에 */}
      <div className="dash-cards">
        <DashCard label="오늘 상담" count={todays.length}>
          <Link to="/schedule">이번 달 일정</Link>
        </DashCard>
        <DashCard label="미작성 상담일지" count={overdueLeft} urgent={overdueLeft > 0}>
          <Link to="/schedule">{overdueLeft > 0 ? "상담일지 작성" : "지난 일정 보기"}</Link>  {/* 목록은 일정 화면 맨 위 '지난 일정' 칸 */}
        </DashCard>
        <DashCard label="미확인 알림" count={counts.unacked_alerts} urgent={counts.unacked_alerts > 0}>
          <button type="button" className="link-button" onClick={() => openAlerts(true)}>알림 보기</button>  {/* 헤더 '알림' 창 — 위기 응답은 띠에서 바로 확인한다 */}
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

// 숫자 카드 하나: 라벨 · 수 · 링크 하나. 할 일이 남은 카드(urgent)만 수가 점토색
function DashCard({ label, count, urgent = false, children }: { label: string; count: number; urgent?: boolean; children: ReactNode }) {
  return (
    <div className="dash-card" data-urgent={urgent}>
      <p className="dash-card-label">{label}</p>
      <p className="dash-card-count"><b>{count}</b>건</p>
      <p className="dash-card-link">{children}</p>
    </div>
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
          <b><StudentLabel student={alert} /></b>
        </Link>
        {", "}{alert.detail}, {dayText(alert.created_at, today)} {timeText(alert.created_at)}
      </span>
      {more > 0 && <span className="crisis-band-more">외 {more}건 미확인</span>}
      <span className="crisis-band-actions">
        {alert.run_id !== null && <Link className="crisis-band-link" to={`/runs/${alert.run_id}`}>결과 보기</Link>}
        <button type="button" className="line-button ack-button" disabled={busy} onClick={() => onAck(alert.id)}>확인</button>
      </span>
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

// 메모: 체크 목록. 쓰기 · 끝냄 · 지우기 — 서버 응답으로 목록만 고친다 (대시보드 전체를 다시 받지 않는다). 5개씩 페이지로 (F4-2)
// 복구(F5-2c)가 '바뀌는 것' 한 줄을 여기에 남기므로 홈에 그대로 둔다 — 오른쪽 열에 작게 (결정 60)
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
      // 새 메모는 '아직 안 한 것'의 맨 뒤(오래된 순)라 다음 페이지일 수 있다 — 그 페이지로 넘겨 쓴 메모가 보이게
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
        // 404 = 이미 없음 (연타 등) — 지우려던 결과와 같으니 성공으로 본다. 대시보드는 내 메모만 보여 주므로 남의 메모일 수는 없다
      }
      setItems((prev) => prev.filter((one) => one.id !== memo.id))
    })
    setBusyId(null)
  }

  const count = pageCount(items.length, MEMOS_PAGE)
  const current = Math.min(page, count - 1) // 지워서 페이지가 없어졌으면 마지막 페이지
  return (
    <div className="dash-block">
      <div className="dash-label"><h3>메모</h3></div>
      <ul className="memo-list">
        {pageSlice(items, current, MEMOS_PAGE).map((memo) => (
          <li key={memo.id} className="memo" data-done={memo.done_at !== null}>
            {/* 글이 체크 칸의 이름표다(글을 눌러도 체크된다). 긴 메모는 세 줄만 보이고 '더 보기'로 펼친다 (F22-f) */}
            <label className="memo-check">  {/* 체크 칸을 감싼 이름표: 손가락으로 누를 자리를 넓힌다 */}
              <input
                id={`memo-${memo.id}`}
                type="checkbox"
                checked={memo.done_at !== null}
                disabled={busyId === memo.id}
                onChange={(e) => toggle(memo, e.target.checked)}
              />
            </label>
            <Clamp lines={3} className="memo-text" labelFor={`memo-${memo.id}`}>{memo.content}</Clamp>
            <button
              type="button"
              className="line-button trash-only"
              disabled={busyId === memo.id}
              onClick={() => remove(memo)}
              aria-label={`메모 삭제: ${memo.content}`} // 화면 낭독기에 어느 메모인지 알린다. 보이는 것은 휴지통 그림 하나다 (F25-a)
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
          required // 빈 칸으로 '추가'를 누르면 브라우저가 이 칸을 가리킨다(다른 폼과 같이). 공백만은 handleAdd가 거른다
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="+ 메모 추가"
          aria-label="새 메모"
          maxLength={500} // 서버와 같은 한도
        />
        <button type="submit" className="line-button" disabled={adding}>추가</button>  {/* 한 줄 폼의 제출은 테두리. 빈 칸은 위 required가 가리킨다 — 잠가 두면 흐린 버튼이 거의 안 보인다 (F4-3) */}
      </form>
      {error && <p className="form-error">{error}</p>}
    </div>
  )
}

// 오늘 일정 칸 (홈, 결정 60): 오늘 줄과 '상담일지 추가'. 당일 것만 보인다. 앞뒤를 훑어보고 잡는 곳은 월간 일정이고, 지난 일정도 일정 화면에 있다.
// '내일 몇 건, 이번 주 몇 건' 줄은 뺐다(요구 사항 2026-11-13: 화면에 건수 줄을 두지 않는다).
// 오늘 일정은 페이지로 나누지 않는다(하루 일정이 뒤로 숨지 않게). 줄은 월간 화면과 같은 부품(ScheduleRow)이다
function TodayBlock({ todays, today, students, onChanged }: {
  todays: ScheduleItemOut[] // 오늘 것만 (카드의 수와 같은 목록)
  today: string
  students: DashboardStudentRow[] // 일정 추가 칸의 학생 고르기, 그리고 줄의 학생 코드 · '일지 쓰기'가 갈 케이스 (학생 목록과 같은 줄 — 홈엔 표로 보이지 않는다)
  onChanged: () => void // 잡거나 바꾼 뒤 — 대시보드를 다시 받는다
}) {
  const [adding, setAdding] = useState(false)
  const toast = useToast() // '오늘 밖'에 잡은 일정은 홈에 줄이 생기지 않으니 잠깐 뜨는 알림으로 알린다 (F22-f)
  const [error, setError] = useState("")
  const [now, setNow] = useState(nowISO) // 분마다 다시 잰다 — 홈을 열어 둔 채 시각이 지나면 그 줄에 '일지 쓰기' · '검사 시작'이 나타나게 (4-7 검토)
  useEffect(() => {
    const timer = setInterval(() => setNow(nowISO()), 60_000)
    return () => clearInterval(timer)
  }, [])
  const rowOf = new Map(students.map((row) => [row.id, row]))
  const [logItem, setLogItem] = useState<ScheduleItemOut | null>(null) // '상담일지 작성'을 누른 일정 (F25-e). 이 화면의 창에서 쓴다
  // 그 학생의 진행 중 상담(없으면 null). 양식이 상담 시간과 상담구분의 기본값을 지난 일지에서 가져온다
  const openCaseOf = (item: ScheduleItemOut) => {
    const latest = item.student ? rowOf.get(item.student.id)?.latest_case : null
    return latest && latest.status !== "closed" ? latest.id : null
  }

  // 줄에 붙는 링크(학생 코드 · 일지 쓰기 · 검사 시작)는 월간 화면과 같은 규칙 — components/ScheduleRow.scheduleLinks (4-7 · 4-11)
  const linksFor = (item: ScheduleItemOut) => scheduleLinks(item, item.student ? rowOf.get(item.student.id) : undefined, now)

  // 학생 없는 일정(학급 검사 · 연계 회의 · 행정 업무)의 완료: 줄의 '완료' 칸이 적은 나이스 한 줄과 함께 — 실패하면 던져서 칸 아래에 문구가 남는다 (F9-a2-①a, 결정 40)
  async function finishWithNeis(item: ScheduleItemOut, fields: ScheduleNeisFields) {
    await updateSchedule(item.id, { status: "done", ...fields })
    onChanged()
  }

  // 완료 · 취소 · 되돌리기: 취소만 묻는다 — 완료한 일정은 흐리게 남아 '되돌리기'로 되살릴 수 있다(F1). 취소한 것은 어디에도 안 보인다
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
        <Link to="/schedule">이번 달</Link>  {/* 월간 일정 화면 (4-11) */}
        {/* 구역의 버튼은 구역 제목 줄의 오른쪽 끝 (F22-e) */}
        <button type="button" className="line-button" onClick={() => setAdding(true)}>상담일지 추가</button>
      </div>
      {adding && (
        // 창으로 연다 (결정 69) — 오늘 일정 칸이 길어지지 않게
        <Modal labelledBy="log-form-title" onClose={() => setAdding(false)} className="form-modal">
          <LogForm
            students={students}
            titleId="log-form-title"
            onSaved={({ item }) => {
              setAdding(false)
              if (item !== null && item.starts_at.slice(0, 10) !== today) { // 오늘 것은 줄이 바로 생긴다
                toast(`${dayHeading(item.starts_at.slice(0, 10), today)} ${clockText(item.starts_at)} 일정을 잡았습니다.`)
              }
              onChanged()
            }}
            onCancel={() => setAdding(false)}
          />
        </Modal>
      )}
      {logItem && (
        // 예정 일정의 상담일지를 이 화면에서 쓴다 (F25-e, 결정 145). 전에는 케이스 화면으로 옮겨 가서 썼다
        <Modal labelledBy="schedule-log-title" onClose={() => setLogItem(null)} className="form-modal">
          <ScheduleLog
            key={logItem.id}
            item={logItem}
            caseId={openCaseOf(logItem)}
            titleId="schedule-log-title"
            onSaved={() => {
              if (logItem.student) toast(`${studentLabel(logItem.student)} 상담일지를 저장했습니다.`)
              setLogItem(null)
              onChanged()
            }}
            onCancel={() => setLogItem(null)}
          />
        </Modal>
      )}
      {error && <p className="form-error">{error}</p>}
      {todays.length === 0
        ? <p className="muted">오늘 일정이 없습니다.</p>
        : <ul className="schedule-list">{todays.map((item) => <ScheduleRow key={item.id} item={item} links={linksFor(item)} onStatus={setStatus} onDone={finishWithNeis} onLog={setLogItem} />)}</ul>}
    </div>
  )
}

export default DashboardPage
