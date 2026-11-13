import { useEffect, useState, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, getSetupState, login, runSetup } from "../api"
import ServerCheck from "../components/ServerCheck"

// 첫 등록 (F16, 결정 85): 설치 직후 창이 열리면 이 화면 — 학교 이름 · 첫 상담사(관리자) 이메일 · 이름 · 비밀번호. 상담사가 하나라도 있으면 로그인 화면으로.
// 등록하면 바로 로그인해 홈으로 간다. 열쇠는 비밀번호로 싸서 백업 파일에 들어가므로(F16-c, 결정 86) 복구 코드를 적어 둘 필요가 없다 —
// 다른 PC에서 쓰던 기록은 '백업 파일에서 복원'(/restore)으로
function SetupPage() {
  const navigate = useNavigate()
  const [school, setSchool] = useState("")
  const [email, setEmail] = useState("")
  const [name, setName] = useState("")
  const [password, setPassword] = useState("")
  const [again, setAgain] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    getSetupState().then((state) => { if (!state.needed) navigate("/login", { replace: true }) }).catch(() => undefined)
  }, [navigate])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    if (password !== again) {
      setError("두 비밀번호가 다릅니다.")
      return
    }
    setSubmitting(true)
    try {
      await runSetup({ school_name: school, email, name, password })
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
      <section className="login setup">
        <h2>첫 상담사 등록</h2>
        <p className="muted">설치한 PC에 아직 상담사가 없습니다. 학교 이름과 첫 상담사(관리자)를 등록하면 바로 시작합니다. 다른 상담사는 나중에 '설정'의 '상담사 계정'에서 더합니다.</p>
        <form onSubmit={handleSubmit}>
          <label>
            학교 이름
            <input value={school} maxLength={60} required onChange={(e) => setSchool(e.target.value)} placeholder="예: 대전○○중학교" />
          </label>
          <label>
            이메일 (로그인 아이디)
            <input type="email" value={email} autoComplete="username" required onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            이름
            <input value={name} maxLength={50} required onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            비밀번호 (8자 이상)
            <input type="password" value={password} minLength={8} autoComplete="new-password" required onChange={(e) => setPassword(e.target.value)} />
          </label>
          <label>
            비밀번호 확인
            <input type="password" value={again} minLength={8} autoComplete="new-password" required onChange={(e) => setAgain(e.target.value)} />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" disabled={submitting}>{submitting ? "등록 중…" : "등록하고 시작"}</button>
        </form>
        <p className="muted setup-link">다른 PC에서 쓰던 기록이 있나요? <Link to="/restore">백업 파일에서 복원</Link></p>
      </section>
      <ServerCheck />
    </main>
  )
}

export default SetupPage
