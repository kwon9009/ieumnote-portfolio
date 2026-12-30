import { useEffect, useState, type SubmitEvent } from "react"
import { useLocation, useNavigate } from "react-router"

import { ApiError, clearTakeToken, joinClass, openCode } from "../api"
import type { GoOut } from "../types"

// 검사 화면에서 돌려보낸 이유. 없으면 빈 문자열
function noticeOf(state: unknown): string {
  if (
    typeof state === "object" &&
    state !== null &&
    "notice" in state &&
    typeof state.notice === "string"
  ) {
    return state.notice
  }
  return ""
}

// 학생 기기의 첫 화면. 로그인 없이 상담사가 알려 준 6자리 코드를 넣는다
// 학급 세션의 코드면 출석번호를 한 번 더 고른다. 이름은 보여 주지 않는다
function GoPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const [code, setCode] = useState("")
  const [session, setSession] = useState<GoOut | null>(null) // 학급 세션의 코드였으면 출석번호를 고르는 단계
  const [error, setError] = useState(() => noticeOf(location.state))
  const [busy, setBusy] = useState(false)

  // 같은 기기를 쓰는 다음 학생에게 앞 학생의 검사가 이어지지 않도록 남은 토큰을 지운다
  // 검사 중에 새로고침하면 주소가 /take라서 이 화면을 거치지 않는다
  useEffect(() => {
    clearTakeToken()
  }, [])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const digits = code.replace(/\D/g, "")
    if (digits.length !== 6) {
      setError("숫자 6자리를 입력해 주세요.")
      return
    }
    setError("")
    setBusy(true)
    try {
      const result = await openCode(digits)
      if (result.kind === "class") {
        setSession(result)
        setBusy(false)
      } else {
        navigate("/take", { replace: true })
      }
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "서버에 연결할 수 없어요. 선생님께 알려 주세요.",
      )
      setBusy(false)
    }
  }

  async function pick(number: number) {
    setError("")
    setBusy(true)
    try {
      await joinClass(code.replace(/\D/g, ""), number)
      navigate("/take", { replace: true })
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "서버에 연결할 수 없어요. 선생님께 알려 주세요.",
      )
      setBusy(false)
    }
  }

  return (
    <div className="take-page">
      <main className="take-card">
        <div className="take-head">
          <h1 className="take-title">마음 체크인</h1>
        </div>
        {session === null ? (
          <form className="take-body" onSubmit={handleSubmit}>
            <p className="take-question">선생님이 알려 준 코드를 넣어 주세요.</p>
            <label className="take-field">
              코드 6자리
              <input
                className="go-code"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={7}
                placeholder="000 000"
                autoFocus
                value={code}
                onChange={(e) => setCode(e.target.value)}
                disabled={busy}
              />
            </label>
            {error && <p className="form-error">{error}</p>}
            <div className="take-nav">
              <button type="submit" className="take-primary" disabled={busy}>
                {busy ? "여는 중…" : "시작할게요"}
              </button>
            </div>
          </form>
        ) : (
          <div className="take-body">
            <p className="take-question">
              {session.class_label} {session.assessment_name}. 자기 출석번호를 골라 주세요.
            </p>
            <div className="go-numbers">
              {(session.numbers ?? []).map((one) => (
                <button
                  key={one.number}
                  type="button"
                  className="go-number"
                  data-status={one.status}
                  disabled={busy || one.status === "done"}
                  onClick={() => pick(one.number)}
                >
                  {one.number}
                </button>
              ))}
            </div>
            <p className="take-text muted">
              흐린 번호는 이미 제출한 번호예요. 내 번호가 없으면 선생님께 말해 주세요.
            </p>
            {error && <p className="form-error">{error}</p>}
            <div className="take-nav">
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setSession(null)
                  setError("")
                }}
                disabled={busy}
              >
                ← 코드 다시 입력
              </button>
            </div>
          </div>
        )}
        <p className="take-help">
          <span>
            이 검사는 진단이 아니에요. 많이 힘들 땐 <span className="take-phone">109</span>,{" "}
            <span className="take-phone">1388</span>
          </span>
        </p>
      </main>
    </div>
  )
}

export default GoPage
