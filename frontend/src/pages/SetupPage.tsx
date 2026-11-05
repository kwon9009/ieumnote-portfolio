import { useEffect, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, getSetupState, login, runSetup } from "../api"
import ServerCheck from "../components/ServerCheck"

// 첫 등록 (F16, 결정 85): 설치 직후 브라우저가 열리면 이 화면 — 학교 이름 · 첫 상담사(관리자) 이메일 · 이름 · 비밀번호. 상담사가 하나라도 있으면 로그인 화면으로.
// 등록하면 복구 코드(이 학교 기록을 여는 열쇠)를 한 번 보여 주고, '적어 두었습니다'를 누르면 바로 로그인해 홈으로 간다
function SetupPage() {
  const navigate = useNavigate()
  const [school, setSchool] = useState("")
  const [email, setEmail] = useState("")
  const [name, setName] = useState("")
  const [password, setPassword] = useState("")
  const [again, setAgain] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const [code, setCode] = useState<string | null>(null)   // 등록 뒤 복구 코드 — 보여 주는 단계
  const [kept, setKept] = useState(false)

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
      const result = await runSetup({ school_name: school, email, name, password })
      setCode(result.recovery_code ?? "")
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSubmitting(false)
    }
  }

  async function start() {
    try {
      await login(email, password)
      navigate("/", { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  if (code !== null) {
    return (
      <main className="login-page">
        <h1 className="brand">이음노트</h1>
        <section className="login setup-done">
          <h2>등록했습니다</h2>
          {code ? (
            <>
              <p>아래 <strong>복구 코드</strong>는 이 학교의 기록(DB · 백업)을 여는 열쇠입니다. PC를 바꾸거나 윈도 계정이 바뀌면 이 코드로만 기록을 열 수 있습니다.</p>
              <p className="setup-code" aria-label="복구 코드">{code}</p>
              <p className="muted">적어서 학교 개인정보 보호책임자와 상담사가 한 부씩 보관하세요. 사진이나 메신저로 보내지 않습니다. 나중에는 실행기의 '복구 코드 보기'에서 다시 볼 수 있습니다.</p>
              <label className="setup-keep"><input type="checkbox" checked={kept} onChange={(e) => setKept(e.target.checked)} /> 복구 코드를 적어 두었습니다</label>
            </>
          ) : (
            <p className="muted">이 서버는 복구 코드를 따로 관리합니다(시연 · 서버 설치).</p>
          )}
          {error && <p className="form-error">{error}</p>}
          <button type="button" className="fill-button" disabled={Boolean(code) && !kept} onClick={start}>시작하기</button>
        </section>
      </main>
    )
  }

  return (
    <main className="login-page">
      <h1 className="brand">이음노트</h1>
      <section className="login setup">
        <h2>첫 상담사 등록</h2>
        <p className="muted">설치한 PC에 아직 상담사가 없습니다. 학교 이름과 첫 상담사(관리자)를 등록하면 바로 시작합니다. 다른 상담사는 나중에 '학교 설정'에서 더합니다.</p>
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
      </section>
      <ServerCheck />
    </main>
  )
}

export default SetupPage
