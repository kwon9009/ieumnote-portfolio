import { useEffect, useState } from "react"
import { useNavigate, useParams } from "react-router"

import { ApiError, createRunCode, getRun, getRunCode } from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, useGoBack } from "../back"
import KeepWords from "../components/KeepWords"
import StudentLabel from "../components/StudentLabel"
import type { RunCodeOut, RunDetail } from "../types"

const POLL_MS = 3000 // 학생 기기의 진행 상황을 묻는 간격

const CODE_PARENTS = [HOME, STUDENT, CASE, SCHEDULE, CLASS_SESSION] // 돌아갈 수 있는 앞 화면

// 다른 기기에서 실시할 때 6자리 코드를 띄우는 화면. 학생이 제출하면 결과 화면으로 넘어간다
// 코드는 2시간 동안 한 번만 쓸 수 있고, 다시 만들면 앞의 코드는 무효가 된다
function RunCodePage() {
  const { runId = "" } = useParams()
  const navigate = useNavigate()
  const [run, setRun] = useState<RunDetail | null>(null)
  const [code, setCode] = useState<RunCodeOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [now, setNow] = useState(() => Date.now()) // 남은 시간을 계산할 현재 시각

  useEffect(() => {
    getRun(runId)
      .then(setRun)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."),
      )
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
          navigate(`/runs/${runId}`, { replace: true })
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

  const goBack = useGoBack(CODE_PARENTS, run === null ? "/students" : `/students/${run.student.id}`)

  if (run === null || code === null) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  const minutesLeft = Math.max(0, Math.round((new Date(code.expires_at).getTime() - now) / 60000))
  const expired = minutesLeft === 0 && code.opened_at === null
  const address = `${window.location.origin}/go`

  return (
    <section className="code-page">
      <button type="button" className="link-button" onClick={() => goBack()}>
        ← 돌아가기
      </button>
      <div className="paper-head">
        <h2>
          <span className="result-student">
            <StudentLabel student={run.student} />
          </span>{" "}
          <KeepWords text={run.assessment.name} /> 다른 기기에서 실시
        </h2>
      </div>
      <p className="code-step">
        학생 기기의 브라우저에서 <b className="code-address">{address}</b> 를 열고 이 코드를 치세요.
      </p>
      <div className="code-big" aria-label={`코드 ${code.code}`}>
        {code.code.slice(0, 3)} {code.code.slice(3)}
      </div>
      <p className="code-status" role="status">
        {expired
          ? "시간이 지났습니다. 코드를 다시 만드세요."
          : code.opened_at === null
            ? `아직 열지 않았습니다. 남은 시간 ${minutesLeft}분`
            : `답하는 중, ${code.seen_count} / ${code.item_count}문항. 제출하면 결과로 넘어갑니다`}
      </p>
      <div className="code-actions">
        <button type="button" className="line-button" onClick={regenerate} disabled={busy}>
          {busy ? "만드는 중…" : "코드 재발급"}
        </button>
        <button
          type="button"
          className="line-button"
          onClick={() => navigate(`/runs/${runId}/take`)}
        >
          이 PC에서 실시
        </button>
      </div>
      <p className="muted">코드는 2시간 동안 한 번만 유효합니다.</p>
      {error && <p className="form-error">{error}</p>}
    </section>
  )
}

export default RunCodePage
