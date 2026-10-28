import { useState, type SubmitEvent } from "react"

import { ApiError, openCase } from "../api"

// 접수 칸 (4-5): 접수 사유 한 줄(선택)을 받고 새 케이스를 연다.
// 학생 화면(케이스가 한 번도 없던 학생)과 종결한 케이스 화면('다시 접수')이 같이 쓴다 — 문구 · 오류 표시 · 두 번 누르기 방지가 하나
function IntakeForm({ studentId, title, onOpened, onCancel }: {
  studentId: number | string
  title: string // "접수" 또는 "다시 접수"
  onOpened: (caseId: number) => void // 새 케이스가 열렸다 — 부모가 그 케이스 화면으로 간다
  onCancel?: () => void // 주면 "취소" 단추가 생긴다 (종결한 케이스 화면)
}) {
  const [reason, setReason] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false) // 보내는 중이면 단추를 잠근다 (두 번 접수 방지)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSubmitting(true)
    try {
      const created = await openCase(studentId, reason.trim() || null)
      onOpened(created.id) // 성공하면 화면이 바뀌므로 submitting은 풀지 않는다
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") // 진행 중인 케이스가 있으면 서버의 409 문구가 그대로
      setSubmitting(false)
    }
  }

  return (
    <form className="note-form intake" onSubmit={handleSubmit}>
      <h3>{title}</h3>
      <label>
        접수 사유 (선택)
        <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
      </label>
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="submit" className="fill-button" disabled={submitting}>{submitting ? "접수 중…" : "접수"}</button>
        {onCancel && (
          <button type="button" className="line-button" onClick={onCancel} disabled={submitting}>취소</button>
        )}
      </div>
    </form>
  )
}

export default IntakeForm
