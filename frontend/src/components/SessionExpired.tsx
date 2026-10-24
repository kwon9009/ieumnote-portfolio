import { useEffect, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, SESSION_EXPIRED_EVENT, clearSavedEmail, clearToken, expiredDuringLoad, getSavedEmail, login, resetExpired } from "../api"
import { getTestRun } from "../testMode"

// 로그인이 만료됐을 때(8시간) 화면 위에 덮는 창 (P5-3). 쓰던 화면 — 일지 초안 · 입력 중인 종이 응답 · 학생이 고른 답 — 은 그대로 두고 비밀번호만 다시 받는다.
// apiFetch가 401을 받으면 알리고(SESSION_EXPIRED_EVENT) 여기서 듣는다. 로그인 화면으로 보내지 않는 이유: 보내면 페이지를 새로 불러와 쓰던 글이 사라진다.
// 검사 모드(학생이 보는 화면)면 상담사 이메일을 보이지 않고 '선생님 확인' 말투로 — 학생은 선생님을 부르면 된다.
function SessionExpired() {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const savedEmail = getSavedEmail() // 마지막으로 로그인한 이메일 — 있으면 비밀번호만 묻는다
  const [email, setEmail] = useState(savedEmail ?? "")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const testMode = getTestRun() !== null

  useEffect(() => {
    const show = () => {
      setEmail(getSavedEmail() ?? "") // 창을 열 때 다시 읽는다 — 이 부품은 로그인한 내내 살아 있어서, 그사이 저장된 이메일이 생기거나 바뀌었을 수 있다
      setOpen(true)
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, show)
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, show)
  }, [])

  if (!open) {
    return null
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSubmitting(true)
    // 보낼 이메일은 지금 저장된 것(창에 보이는 것) — 없을 때만 입력 칸의 값. 둘을 제출 시점에 정해 보이는 것과 보내는 것이 어긋나지 않게
    const current = getSavedEmail()
    const target = current ?? email
    const loadFailed = expiredDuringLoad() // login()이 지우기 전에 읽어 둔다
    try {
      await login(target, password) // 맞으면 새 토큰이 저장된다 — 아래 화면의 다음 요청부터 그 토큰으로 간다
      // 불러오다(GET) 만료됐으면 그 화면은 빈 채로 멈춰 있다(효과는 저절로 다시 돌지 않는다) → 새로 불러온다. 다른 선생님이 로그인했어도 새로.
      // 저장 · 제출하다 만료됐으면 새로 불러오지 않는다 — 쓰던 글이 그대로 있고, 같은 단추를 한 번 더 누르면 된다
      const reload = loadFailed || (current !== null && target !== current)
      resetExpired()
      setPassword("")
      setOpen(false)
      if (reload) {
        window.location.reload()
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("비밀번호가 맞지 않습니다.")
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    } finally {
      setSubmitting(false)
    }
  }

  // 다른 계정으로: 토큰과 저장된 이메일을 지우고 로그인 화면으로 (쓰던 글은 사라진다 — 머리말의 로그아웃과 같은 동작)
  function handleLogout() {
    clearToken()
    clearSavedEmail()
    navigate("/login", { replace: true })
  }

  return (
    <div className="relogin-backdrop" role="dialog" aria-modal="true" aria-labelledby="relogin-title">
      <section className="login relogin">
        {testMode ? (
          <>
            <h2 id="relogin-title">선생님 확인이 필요해요</h2>
            <p className="muted">선생님을 불러 주세요. 선생님이 확인하면 이어서 할 수 있어요.</p>
          </>
        ) : (
          <>
            <h2 id="relogin-title">로그인이 만료되었습니다</h2>
            <p className="muted">쓰던 내용은 그대로 있습니다. 비밀번호를 다시 입력하면 이어서 할 수 있습니다.</p>
          </>
        )}
        <form onSubmit={handleSubmit}>
          {savedEmail && !testMode && <p className="relogin-email">{savedEmail}</p>}
          {!savedEmail && (
            // 저장된 이메일이 없을 때만(이 기능 전에 로그인한 채로 만료된 경우) 묻는다
            <label>
              {testMode ? "상담사 이메일" : "이메일"}
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
            </label>
          )}
          <label>
            {testMode ? "상담사 비밀번호" : "비밀번호"}
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={testMode ? "new-password" : "current-password"} // 학생 화면에선 브라우저가 저장된 비밀번호를 채워 주지 않게
              autoFocus
              required
            />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" disabled={submitting}>
            {submitting ? "확인 중…" : testMode ? "확인" : "다시 로그인"}
          </button>
        </form>
        {!testMode && (
          <button type="button" className="link-button" onClick={handleLogout}>다른 계정으로 로그인</button>
        )}
      </section>
    </div>
  )
}

export default SessionExpired
