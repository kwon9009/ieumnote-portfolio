import { useState, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, clearToken, restoreFromBackup, waitForRestart } from "../api"
import ServerCheck from "../components/ServerCheck"

// 백업 파일에서 복원 (F16-c, 결정 86): 새 PC에 깔고 첫 등록 대신, 또는 학교 설정의 '백업에서 가져오기'와 같은 길.
// 백업 파일(.inbak) + 그 학교에서 쓰던 이메일 · 비밀번호 → 서버가 파일 머리의 싼 열쇠를 비밀번호로 풀어 새 학교를 만든다.
// 설치 직후(상담사 없음)면 바로 그 학교로 바꿔 켠다 → 로그인 화면. 이미 상담사가 있으면 학교 목록에 더해지고 학교 설정에서 바꾼다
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
        setRestarting(`${made.name}의 기록을 되살리는 중…`)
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
          <p className="restart-text" role="status">{restarting}<br /><span className="muted">서버가 다시 켜지면 로그인 화면이 열립니다(10초쯤).</span></p>
        </section>
      </main>
    )
  }

  return (
    <main className="login-page">
      <h1 className="brand">이음노트</h1>
      <section className="login setup">
        <h2>백업 파일에서 복원</h2>
        <p className="muted">다른 PC에서 쓰던 백업 파일(.inbak)과 그 학교에서 쓰던 이메일 · 비밀번호를 넣으세요. 계정 · 기록이 그대로 돌아옵니다.</p>
        <form onSubmit={handleSubmit}>
          <label>
            백업 파일
            <input type="file" accept=".inbak" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
          <label>
            이메일 (그 학교에서 쓰던 로그인 아이디)
            <input type="email" value={email} autoComplete="username" required onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            비밀번호
            <input type="password" value={password} autoComplete="current-password" required onChange={(e) => setPassword(e.target.value)} />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" disabled={busy || !file}>{busy ? "되살리는 중…" : "복원"}</button>
        </form>
        <p className="muted setup-link"><Link to="/setup">처음부터 새로 등록</Link></p>
      </section>
      <ServerCheck />
    </main>
  )
}

export default RestorePage
