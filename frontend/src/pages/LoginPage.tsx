import { useEffect, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, getSavedEmail, getSetupState, login } from "../api"
import ServerCheck from "../components/ServerCheck"
import { getTestRun } from "../testMode"

// 로그인 화면: 이메일과 비밀번호를 받아 토큰을 얻고, 홈(대시보드)으로 보낸다
function LoginPage() {
  const navigate = useNavigate() // 코드에서 다른 주소로 이동할 때 쓰는 함수
  // 마지막으로 로그인한 이메일을 채워 둔다 — 상담사 PC에서 매번 치지 않게. 검사 모드인 탭(학생이 주소를 친 경우)에는 채우지 않는다
  const [email, setEmail] = useState(getTestRun() !== null ? "" : getSavedEmail() ?? "")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("") // 화면에 보여 줄 실패 이유 (없으면 빈 글자)
  const [submitting, setSubmitting] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 누르기 방지)
  const [school, setSchool] = useState("") // 어느 학교의 이음노트인지(설치형은 학교가 여럿일 수 있다, F16-b)

  // 설치 직후(상담사가 하나도 없음)면 첫 등록 화면으로 (F16). 학생 검사 모드 탭은 그대로 둔다
  useEffect(() => {
    if (getTestRun() !== null) return
    getSetupState().then((state) => { setSchool(state.school); if (state.needed) navigate("/setup", { replace: true }) }).catch(() => undefined)
  }, [navigate])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault() // 폼의 기본 동작(페이지 전체 새로고침)을 막는다
    setError("")
    setSubmitting(true)
    try {
      await login(email, password)
      navigate("/", { replace: true }) // 성공 → 홈(대시보드)으로 (뒤로 가기로 로그인 화면에 돌아오지 않게)
    } catch (err) {
      // 서버가 답한 실패면 그 문구를, 답 자체가 없으면 연결 문제로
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
