import { useEffect, useState } from "react"
import { Link, useParams } from "react-router"

import { ApiError, closeClassSession, getClassSession } from "../api"
import type { SessionOut, SessionRow } from "../types"

const POLL_MS = 5000 // 출석번호별 진행 — 이 간격으로 묻는다

// 학급 실시 진행 현황 (F7, 결정 73): 세션 코드를 크게, 출석번호마다 안 함 · 답하는 중 · 제출(점수). 제출한 줄은 결과로 가는 링크.
// '세션 닫기'로 끝낸다 (F23-l, 결정 134): 새 참여가 막히고, 답하던 학생의 검사 화면도 닫힌다(전에는 답하던 학생은 제출까지 됐다).
// 닫은 뒤 그 학생의 줄은 '마치지 못함'이 되고, 누르면 그 실시의 기록으로 간다. 거기서 '이어서 실시'로 마칠 수 있다
function ClassSessionPage() {
  const { sessionId = "" } = useParams()
  const [session, setSession] = useState<SessionOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    let stale = false
    async function poll() {
      try {
        const status = await getClassSession(sessionId)
        if (!stale) {
          setSession(status)
          setNow(Date.now())
        }
      } catch (err) {
        if (!stale) {
          setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
        }
      }
    }
    poll()
    const timer = setInterval(poll, POLL_MS)
    return () => {
      stale = true
      clearInterval(timer)
    }
  }, [sessionId])

  async function handleClose() {
    // 아직 답하는 학생이 있으면 그 번호를 알리며 묻는다 (F23-l): 닫으면 그 학생들의 검사 화면도 닫힌다. 번호는 마지막으로 받은 현황(5초 안쪽)의 것이다
    const answering = (session?.rows ?? []).filter((row) => row.status === "joined").map((row) => `${row.number}번`)
    const question = answering.length === 0
      ? "세션을 닫을까요? 닫으면 이 코드로 더는 들어올 수 없습니다."
      : `아직 답하는 학생이 있습니다(${answering.join(", ")}). 세션을 닫으면 이 학생들의 검사 화면도 닫힙니다. 지금까지 한 답은 남습니다. 닫을까요?`
    if (!window.confirm(question)) {
      return
    }
    setBusy(true)
    setError("")
    try {
      setSession(await closeClassSession(sessionId))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  if (session === null) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  const closed = session.closed_at !== null
  const minutesLeft = Math.max(0, Math.round((new Date(session.expires_at).getTime() - now) / 60000))
  const over = closed || new Date(session.expires_at).getTime() <= now // 닫았거나 시간이 지난 세션: 답하던 학생은 더 답할 수 없다 (F23-l)

  return (
    <section className="code-page class-session">
      {/* '돌아가기'는 제목 줄 위에 (F22-e) */}
      <Link to="/assess/class" className="link-button">← 학급 실시로</Link>
      <div className="paper-head">
        <h2>{session.label} {session.assessment_name} 학급 실시</h2>
      </div>
      <p className="code-step">학생 PC에서 <b className="code-address">{window.location.origin}/go</b> 를 열고 이 코드를 친 뒤 자기 출석번호를 고릅니다.</p>
      <div className="code-big" aria-label={`세션 코드 ${session.code}`}>{session.code.slice(0, 3)} {session.code.slice(3)}</div>
      <p className="code-status" role="status">
        {closed
          ? `닫은 세션입니다. 제출 ${session.done} / 참여 ${session.joined} / 명단 ${session.rows.length}명`
          : `제출 ${session.done} / 참여 ${session.joined} / 명단 ${session.rows.length}명, 남은 시간 ${minutesLeft}분`}
      </p>
      <div className="code-actions">
        {!closed && <button type="button" className="line-button" onClick={handleClose} disabled={busy}>{busy ? "닫는 중…" : "세션 닫기"}</button>}
      </div>
      <div className="class-rows">
        <div className="class-row class-row-head"><span>번호</span><span>이름</span><span>진행</span><span>점수</span></div>
        {session.rows.map((row) => <Row key={row.number} row={row} itemCount={session.item_count} over={over} />)}
      </div>
      {error && <p className="form-error">{error}</p>}
    </section>
  )
}

function Row({ row, itemCount, over }: { row: SessionRow; itemCount: number; over: boolean }) {
  return (
    <div className="class-row" data-status={row.status}>
      <span>{row.number}</span>
      <span>{row.name}</span>
      <span>
        {row.status === "none" && "-"}
        {row.status === "other" && <span className="muted">다른 선생님 담당</span>}
        {row.status === "joined" && !over && `답하는 중, ${row.seen_count} / ${itemCount}문항`}
        {/* 끝난 세션에서 마치지 못한 학생 (F23-l): 그 실시의 기록으로 간다. 지금까지의 답이 보이고 '이어서 실시'로 마칠 수 있다 */}
        {row.status === "joined" && over && row.run_id !== null && <Link to={`/runs/${row.run_id}`}>마치지 못함, {row.seen_count} / {itemCount}문항</Link>}
        {row.status === "done" && "제출"}
      </span>
      <span>
        {row.status === "done" && row.run_id !== null && (
          <Link to={`/runs/${row.run_id}`}><b className="history-score">{row.total_score ?? "-"}</b> {row.band_label ?? "총점 없음"}</Link>
        )}
      </span>
    </div>
  )
}

export default ClassSessionPage
