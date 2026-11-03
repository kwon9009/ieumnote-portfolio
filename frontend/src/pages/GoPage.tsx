import { useEffect, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, getTakeToken, openCode } from "../api"

// 학생 기기의 입구 (F6, 결정 72): 로그인 없이 /go 를 열고 선생님이 알려 준 6자리 코드를 친다.
// 맞으면 이 탭에만 실시 토큰이 남고(sessionStorage) 검사 화면(/take)으로 간다. 상담사 정보는 이 기기에 오지 않는다
function GoPage() {
  const navigate = useNavigate()
  const [code, setCode] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  // 이미 코드를 연 탭이면(새로고침) 바로 검사 화면으로
  useEffect(() => {
    if (getTakeToken() !== null) {
      navigate("/take", { replace: true })
    }
  }, [navigate])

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
      await openCode(digits)
      navigate("/take", { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없어요. 선생님께 알려 주세요.")
      setBusy(false)
    }
  }

  return (
    <div className="take-page">
      <main className="take-card">
        <div className="take-head">
          <h1 className="take-title">마음 체크인</h1>
        </div>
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
            <button type="submit" className="take-primary" disabled={busy}>{busy ? "여는 중…" : "시작할게요"}</button>
          </div>
        </form>
        <p className="take-help">
          <span>
            이 검사는 진단이 아니에요. 많이 힘들 땐 <span className="take-phone">109</span>, <span className="take-phone">1388</span>
          </span>
        </p>
      </main>
    </div>
  )
}

export default GoPage
