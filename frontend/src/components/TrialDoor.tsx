import { useState, type SubmitEvent } from "react"

import { ApiError } from "../api"

const SLOW_MS = 1000 // 이보다 오래 걸리면 서버를 켜는 중이라고 알린다

// 체험판에 들어가는 버튼. 서버가 꺼져 있었으면 켜지는 데 10초쯤 걸린다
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
      setError(
        err instanceof ApiError
          ? err.message
          : "서버에 연결할 수 없습니다. 잠시 뒤 다시 눌러 주세요.",
      )
    } finally {
      window.clearTimeout(timer)
      setSlow(false)
      setBusy(false)
    }
  }

  return (
    <form className="trial-door" onSubmit={handleSubmit}>
      <button type="submit" disabled={busy} autoFocus>
        {busy ? "여는 중…" : label}
      </button>
      {slow && (
        <p className="muted" role="status">
          서버를 켜는 중입니다. 처음 열 때는 10초쯤 걸릴 수 있습니다.
        </p>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </form>
  )
}

export default TrialDoor
