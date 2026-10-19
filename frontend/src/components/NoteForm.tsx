// NoteForm.tsx: 상담 기록 폼 — 새로 쓰기와 고치기를 같이 맡는다

import { useState, type SubmitEvent } from "react"

import { ApiError, createNote, updateNote } from "../api"
import type { NoteOut } from "../types"

// 지금 시각을 datetime-local 칸이 쓰는 모양("2026-10-19T14:30")으로. 이 PC의 시각 = 한국 시간
// toISOString()은 UTC(영국 시간)로 바꿔 버려서 쓰지 않는다
function nowForInput(): string {
    const now = new Date()
    const two = (n: number) => String(n).padStart(2, "0") // 7 → "07"
    return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}T${two(now.getHours())}:${two(now.getMinutes())}`
}

// 상담 기록 폼. note가 있으면 그 일지를 고치는 폼, 없으면 새 일지를 쓰는 폼
// 저장에 성공하면 onSaved()로 부모에게 알린다. onCancel을 주면 "취소" 버튼이 생긴다
function NoteForm({ caseId, note, onSaved, onCancel }: {
  caseId: string
  note?: NoteOut // ?: 는 "안 줘도 됨" — 새로 쓸 때는 주지 않는다
  onSaved: () => void
  onCancel?: () => void
}) {
  // 처음 칸에 넣을 값: 고치기면 그 일지의 값, 새로 쓰기면 지금 시각과 빈칸
  const initial = note
    ? { heldAt: note.held_at.slice(0, 16), content: note.content, nextPlan: note.next_plan || "" }
    : { heldAt: nowForInput(), content: "", nextPlan: "" }
  const [heldAt, setHeldAt] = useState(initial.heldAt)
  const [content, setContent] = useState(initial.content)
  const [nextPlan, setNextPlan] = useState(initial.nextPlan)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 저장 방지)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      if (note) {
        // 고치기: 다음 계획을 지웠으면 ""를 보내야 지워진다 (null은 '안 바꿈' — 1-4 ③)
        await updateNote(note.id, { held_at: heldAt, content, next_plan: nextPlan })
      } else {
        await createNote(caseId, { held_at: heldAt, content, next_plan: nextPlan || null })
        setContent("") // 새로 쓰기만: 저장했으니 칸을 비운다 (일시는 그대로 둔다)
        setNextPlan("")
      }
      onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSaving(false)
    }
  }

    return (
    <form className="note-form" onSubmit={handleSubmit}>
      <h3>{note ? "상담 기록 수정하기" : "새 상담 기록"}</h3>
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
      <div className="note-form-buttons">
        <button type="submit" disabled={saving}>
          {saving ? "저장 중…" : "저장"}
        </button>
        {onCancel && (
          <button type="button" className="secondary" onClick={onCancel}>
            취소
          </button>
        )}
      </div>
    </form>
  )
}

export default NoteForm
