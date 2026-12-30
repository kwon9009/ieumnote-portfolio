import { useEffect, useState } from "react"
import { useNavigate, useParams } from "react-router"

import { ApiError, createRunCode, getRun, getRunCode } from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, useGoBack } from "../back"
import KeepWords from "../components/KeepWords"
import StudentLabel from "../components/StudentLabel"
import type { RunCodeOut, RunDetail } from "../types"

const POLL_MS = 3000 // 학생 기기가 열었는지 · 어디까지 했는지 · 제출했는지 — 이 간격으로 묻는다

// 다른 기기에서 실시 (F6, 결정 72): 상담사 PC에 6자리 코드를 크게 띄운다. 학생은 자기 기기에서 /go 를 열고 코드를 친다.
// 학생이 제출하면 이 화면이 알아서 결과로 넘어간다. 코드는 2시간, 한 번만 열린다 — 다시 만들면 옛 코드는 바로 무효
const CODE_PARENTS = [HOME, STUDENT, CASE, SCHEDULE, CLASS_SESSION]   // 돌아가기가 갈 수 있는 앞 화면 (F18-f)

function RunCodePage() {
  const { runId = "" } = useParams()
  const navigate = useNavigate()
  const [run, setRun] = useState<RunDetail | null>(null)
  const [code, setCode] = useState<RunCodeOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [now, setNow] = useState(() => Date.now()) // 남은 시간 표시용 — 폴링마다 갱신

  useEffect(() => {
    getRun(runId).then(setRun).catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [runId])

  useEffect(() => {
    let stale = false
    async function poll() {
      try {
        const status = await getRunCode(runId)
        if (stale) {
          return
        }
        setCode(status)
        setNow(Date.now())
        if (status.finished_at !== null) {
          navigate(`/runs/${runId}`, { replace: true }) // 제출됨 — 결과로. replace : 뒤로 가기로 코드 화면에 돌아오지 않게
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
  }, [runId, navigate])

  async function regenerate() {
    setBusy(true)
    setError("")
    try {
      setCode(await createRunCode(runId))
      setNow(Date.now())
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  const goBack = useGoBack(CODE_PARENTS, run === null ? "/students" : `/students/${run.student.id}`) // 돌아가기 (F18-f, back.ts)

  if (run === null || code === null) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  const minutesLeft = Math.max(0, Math.round((new Date(code.expires_at).getTime() - now) / 60000))
  const expired = minutesLeft === 0 && code.opened_at === null
  const address = `${window.location.origin}/go`

  return (
    <section className="code-page">
      {/* '돌아가기'는 제목 줄 위에 (F22-e) */}
      <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
      <div className="paper-head">
        <h2><span className="result-student"><StudentLabel student={run.student} /></span> <KeepWords text={run.assessment.name} /> 다른 기기에서 실시</h2>
      </div>
      <p className="code-step">학생 기기의 브라우저에서 <b className="code-address">{address}</b> 를 열고 이 코드를 치세요.</p>
      <div className="code-big" aria-label={`코드 ${code.code}`}>{code.code.slice(0, 3)} {code.code.slice(3)}</div>
      <p className="code-status" role="status">
        {expired
          ? "시간이 지났습니다. 코드를 다시 만드세요."
          : code.opened_at === null
            ? `아직 열지 않았습니다. 남은 시간 ${minutesLeft}분`
            : `답하는 중, ${code.seen_count} / ${code.item_count}문항. 제출하면 결과로 넘어갑니다`}
      </p>
      <div className="code-actions">
        <button type="button" className="line-button" onClick={regenerate} disabled={busy}>{busy ? "만드는 중…" : "코드 재발급"}</button>
        <button type="button" className="line-button" onClick={() => navigate(`/runs/${runId}/take`)}>이 PC에서 실시</button>
      </div>
      <p className="muted">코드는 2시간 동안 한 번만 유효합니다.</p>
      {error && <p className="form-error">{error}</p>}
    </section>
  )
}

export default RunCodePage
