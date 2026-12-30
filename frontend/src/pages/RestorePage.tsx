import { useState, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, clearToken, restoreFromBackup, waitForRestart } from "../api"
import ServerCheck from "../components/ServerCheck"

// 백업 파일(.inbak)과 그 학교에서 쓰던 이메일, 비밀번호로 학교를 복원한다
// 설치 직후면 바로 그 학교로 켜지고, 이미 상담사가 있으면 학교 목록에 더해진다
function RestorePage() {
  const navigate = useNavigate()
  const [file, setFile] = useState<File | null>(null)
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [restarting, setRestarting] = useState("")

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) return
    setError("")
    setBusy(true)
    try {
      const made = await restoreFromBackup(file, email, password)
      if (made.restarting) {
        setRestarting(`${made.name}의 기록 복원 중…`)
        await waitForRestart()
        clearToken()
        window.location.href = "/"
        return
      }
      navigate("/login", { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  if (restarting) {
    return (
      <main className="login-page">
        <h1 className="brand">이음노트</h1>
        <section className="login">
          <p className="restart-text" role="status">
            {restarting}
            <br />
            <span className="muted">서버가 다시 켜지면 로그인 화면이 열립니다(10초쯤).</span>
          </p>
        </section>
      </main>
    )
  }

  return (
    <main className="login-page">
      <h1 className="brand">이음노트</h1>
      <section className="login setup">
        <h2>백업 파일에서 복원</h2>
        <p className="muted">
          다른 PC에서 쓰던 백업 파일(.inbak)과 그 학교에서 쓰던 이메일과 비밀번호를 넣으세요. 계정과
          기록이 그대로 돌아옵니다.
        </p>
        <form onSubmit={handleSubmit}>
          <label>
            백업 파일
            <input
              type="file"
              accept=".inbak"
              required
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <label>
            이메일 (그 학교에서 쓰던 로그인 아이디)
            <input
              type="email"
              value={email}
              autoComplete="username"
              required
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            비밀번호
            <input
              type="password"
              value={password}
              autoComplete="current-password"
              required
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" disabled={busy || !file}>
            {busy ? "복원 중…" : "복원"}
          </button>
        </form>
        <p className="muted setup-link">
          <Link to="/setup">처음부터 새로 등록</Link>
        </p>
      </section>
      <ServerCheck />
    </main>
  )
}

export default RestorePage
