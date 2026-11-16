import { useEffect, useState, type SubmitEvent } from "react"
import { useLocation, useNavigate } from "react-router"

import { ApiError, clearTakeToken, joinClass, openCode } from "../api"
import type { GoOut } from "../types"

// 검사 화면이 이 화면으로 돌려보내며 남긴 까닭 (F23-k). 예: "코드의 시간이 지났어요. 선생님께 새 코드를 받아 주세요." 없으면 빈 글
function noticeOf(state: unknown): string {
  if (typeof state === "object" && state !== null && "notice" in state && typeof state.notice === "string") {
    return state.notice
  }
  return ""
}

// 학생 기기의 입구 (F6, 결정 72): 로그인 없이 /go 를 열고 선생님이 알려 준 6자리 코드를 친다.
// 맞으면 이 탭에만 실시 토큰이 남고(sessionStorage) 검사 화면(/take)으로 간다. 상담사 정보는 이 기기에 오지 않는다.
// 학급 실시(F7)의 세션 코드면 한 단계 더 — 자기 출석번호를 고른다(이름은 보이지 않는다)
function GoPage() {
  const navigate = useNavigate()
  const location = useLocation() // 지금 주소와, 이 화면으로 옮겨 올 때 함께 온 값(state)
  const [code, setCode] = useState("")
  const [session, setSession] = useState<GoOut | null>(null) // 학급 세션 코드였으면 번호 고르기 단계
  const [error, setError] = useState(() => noticeOf(location.state)) // 돌려보낸 까닭이 있으면 코드 칸 아래에 그 글부터 보인다
  const [busy, setBusy] = useState(false)

  // 이 화면은 언제나 새로 시작하는 자리다 (F23-k): 이 탭에 앞서 쓰던 표시(실시 토큰)가 남아 있으면 지운다.
  // 전에는 표시가 남아 있으면 곧장 검사 화면으로 넘겼다. 그래서 같은 기기에 앉은 다음 학생이 이 주소를 열면 앞 학생의 검사가 이어서 열렸고
  // ('이전 문항'으로 앞 학생의 답과 적은 말까지 보였다), 코드가 끊긴 기기에서는 새 코드를 넣을 수 없었다.
  // 근거는 OWASP Session Management Cheat Sheet의 대목(같은 컴퓨터를 쓰는 다음 사람이 앞서 쓰던 세션을 다시 쓰게 되는 일을 피한다)이고,
  // 그것을 이 화면에 적용한 것은 우리 판단이다.
  // 검사 도중에 새로 불러오는 것은 주소가 /take라서 이 화면을 거치지 않는다(하던 곳부터 그대로 이어진다)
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
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없어요. 선생님께 알려 주세요.")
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
              <button type="submit" className="take-primary" disabled={busy}>{busy ? "여는 중…" : "시작할게요"}</button>
            </div>
          </form>
        ) : (
          <div className="take-body">
            <p className="take-question">{session.class_label} {session.assessment_name}. 자기 출석번호를 골라 주세요.</p>
            <div className="go-numbers">
              {(session.numbers ?? []).map((one) => (
                <button key={one.number} type="button" className="go-number" data-status={one.status} disabled={busy || one.status === "done" || one.status === "other"} onClick={() => pick(one.number)}>
                  {one.number}
                </button>
              ))}
            </div>
            <p className="take-text muted">흐린 번호는 이미 제출했거나 고를 수 없는 번호예요. 내 번호가 없으면 선생님께 말해 주세요.</p>
            {error && <p className="form-error">{error}</p>}
            <div className="take-nav">
              <button type="button" className="link-button" onClick={() => { setSession(null); setError("") }} disabled={busy}>← 코드 다시 입력</button>
            </div>
          </div>
        )}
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
