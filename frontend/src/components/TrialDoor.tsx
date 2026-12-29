import { useState, type SubmitEvent } from "react"

import { ApiError } from "../api"

const SLOW_MS = 1000 // 이보다 오래 걸리면 꺼져 있던 서버가 켜지는 중이다

// 체험판에 들어가는 버튼 (trial.ts): 첫 화면(TrialPage)과 잠금 창(SessionExpired)이 같이 쓴다. enter는 토큰을 받고 화면을 여는 일이다.
// 체험판 서버는 한동안 아무도 쓰지 않으면 꺼지고, 다음 방문자가 왔을 때 새로 켜진다. 그때는 10초 안팎이 걸리므로 멈춘 것으로 보이지 않게 켜는 중이라고 알린다
function TrialDoor({ label, enter }: { label: string; enter: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const [slow, setSlow] = useState(false)
  const [error, setError] = useState("")

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setBusy(true)
    const timer = window.setTimeout(() => setSlow(true), SLOW_MS)
    try {
      await enter()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다. 잠시 뒤 다시 눌러 주세요.")
    } finally {
      window.clearTimeout(timer)
      setSlow(false)
      setBusy(false)
    }
  }

  return (
    <form className="trial-door" onSubmit={handleSubmit}>
      <button type="submit" disabled={busy} autoFocus>{busy ? "여는 중…" : label}</button>
      {slow && <p className="muted" role="status">서버를 켜는 중입니다. 처음 열 때는 10초쯤 걸릴 수 있습니다.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
    </form>
  )
}

export default TrialDoor
