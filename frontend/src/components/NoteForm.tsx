// NoteForm.tsx: 상담 기록 새로 만들기 폼

import { useState, type SubmitEvent } from "react"

import { ApiError, createNote } from "../api"

// 지금 시각을 datetime-local 칸이 쓰는 모양("2026-10-19T14:30")으로. 이 PC의 시각 = 한국 시간
// toISOString()은 UTC(영국 시간)로 바꿔 버려서 쓰지 않는다
function nowForInput(): string {
    const now = new Date()
    const two = (n: number) => String(n).padStart(2, "0") // 7 → "07"
    return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}T${two(now.getHours())}:${two(now.getMinutes())}`
}

// 새 상담 기록 폼. 저장에 성공하면 onSaved()로 부모(CasePage)에게 알린다
function NoteForm({ caseId, onSaved }: { caseId: string; onSaved: () => void }) {
  const [heldAt, setHeldAt] = useState(nowForInput())
  const [content, setContent] = useState("")
  const [nextPlan, setNextPlan] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 저장 방지)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      await createNote(caseId, { held_at: heldAt, content, next_plan: nextPlan || null })
      setContent("") // 저장했으니 칸을 비운다 (일시는 그대로 둔다)
      setNextPlan("")
      onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="note-form" onSubmit={handleSubmit}>
      <h3>새 상담 기록</h3>
      <label>
        상담 일시
        <input
          type="datetime-local"
          value={heldAt}
          onChange={(e) => setHeldAt(e.target.value)}
          required
        />
      </label>
      <label>
        회기 내용
        <textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          rows={5}
          required
        />
      </label>
      <label>
        다음 계획 (선택)
        <input value={nextPlan} onChange={(e) => setNextPlan(e.target.value)} />
      </label>
      {error && <p className="form-error">{error}</p>}
      <button type="submit" disabled={saving}>
        {saving ? "저장 중…" : "저장"}
      </button>
    </form>
  )
}

export default NoteForm

