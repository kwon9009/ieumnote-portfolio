import { useEffect, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, getSavedEmail, getSetupState, login } from "../api"
import ServerCheck from "../components/ServerCheck"
import { getTestRun } from "../testMode"

function LoginPage() {
  const navigate = useNavigate()
  // 마지막으로 로그인한 이메일을 채운다. 검사 모드인 탭에는 채우지 않는다
  const [email, setEmail] = useState(getTestRun() !== null ? "" : (getSavedEmail() ?? ""))
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const [school, setSchool] = useState("") // 학교 이름. 설치형은 한 PC에 학교가 여럿일 수 있다

  // 상담사가 한 명도 없으면(설치 직후) 첫 등록 화면으로 보낸다
  useEffect(() => {
    if (getTestRun() !== null) return
    getSetupState()
      .then((state) => {
        setSchool(state.school)
        if (state.needed) navigate("/setup", { replace: true })
      })
      .catch(() => undefined)
  }, [navigate])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSubmitting(true)
    try {
      await login(email, password)
      navigate("/", { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="login-page">
      <h1 className="brand">이음노트</h1>
      <section className="login">
        <h2>로그인</h2>
        {school && <p className="muted login-school">{school}</p>}
        <form onSubmit={handleSubmit}>
          <label>
            이메일
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="username"
              required
            />
          </label>
          <label>
            비밀번호
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" disabled={submitting}>
            {submitting ? "확인 중…" : "로그인"}
          </button>
        </form>
      </section>
      <ServerCheck notice />
    </main>
  )
}

export default LoginPage
