import { useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, login } from "../api"
import ServerCheck from "../components/ServerCheck"

// 로그인 화면: 이메일과 비밀번호를 받아 토큰을 얻고, 홈(대시보드)으로 보낸다
function LoginPage() {
  const navigate = useNavigate() // 코드에서 다른 주소로 이동할 때 쓰는 함수
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("") // 화면에 보여 줄 실패 이유 (없으면 빈 글자)
  // 만료돼서 옮겨진 경우: 표시를 한 번 읽고 지운다 (useState의 함수 초기값은 처음 그릴 때 한 번만 실행된다)
  const [expired] = useState(() => {
    const flag = sessionStorage.getItem("ieumnote.expired") === "1"
    sessionStorage.removeItem("ieumnote.expired")
    return flag
  })
  const [submitting, setSubmitting] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 누르기 방지)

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
        {expired && <p className="muted">로그인이 만료되어 다시 로그인해 주세요.</p>}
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
      <ServerCheck />
    </main>
  )
}

export default LoginPage
