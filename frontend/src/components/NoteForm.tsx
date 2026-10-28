// NoteForm.tsx: 상담 기록 폼 — 새로 쓰기와 고치기를 같이 맡는다

import { useEffect, useRef, useState, type SubmitEvent, type ReactNode } from "react"

import { ApiError, createNote, updateNote } from "../api"
import { nowISO } from "../format"
import { NOTE_KIND_LABEL } from "../labels"
import type { NoteKind, NoteOut } from "../types"

// 상담 기록 폼. note가 있으면 그 일지를 고치는 폼, 없으면 새 일지를 쓰는 폼
// 저장에 성공하면 onSaved(저장된 일지)로 부모에게 알린다. onCancel을 주면 "취소" 버튼이 생긴다
// onDirtyChange를 주면 '저장하지 않은 글이 있는가'를 알린다 — 케이스를 종결하기 전에 부모가 한 번 묻는 데 쓴다 (4-5)
// initialHeldAt을 주면(홈의 일정에서 '일지 쓰기'로 왔을 때 그 일정의 시각) 상담 일시를 그 값으로 채우고 내용 칸에 바로 커서를 둔다 (4-7)
// initialKind를 주면(보호자 상담 일정에서 왔을 때) 구분을 그 값으로 — 구분은 학생 회기 · 보호자 상담 둘뿐이고 회기는 학생 회기만 센다 (4-10, 결정 18)
function NoteForm({ caseId, note, initialHeldAt, initialKind, aside, onSaved, onCancel, onDirtyChange }: {
  caseId: string
  note?: NoteOut // ?: 는 "안 줘도 됨" — 새로 쓸 때는 주지 않는다
  initialHeldAt?: string // "2026-10-24T14:00" — 새로 쓸 때만
  initialKind?: NoteKind // 새로 쓸 때만 — 비우면 학생 회기
  aside?: ReactNode // 제목 줄 오른쪽 — 케이스 화면이 '준비 중' 표시(AI 초안 · 축어록)를 둔다 (F1)
  onSaved: (saved: NoteOut) => void // 케이스 화면이 그 일지가 '이전 일지' 뒤로 숨는지 본다 (F4-2)
  onCancel?: () => void
  onDirtyChange?: (dirty: boolean) => void
}) {
  // 처음 칸에 넣을 값: 고치기면 그 일지의 값, 새로 쓰기면 (일정의 시각 또는) 지금 시각과 빈칸
  const initial = note
    ? { heldAt: note.held_at.slice(0, 16), kind: note.kind, content: note.content, nextPlan: note.next_plan || "" }
    : { heldAt: initialHeldAt ? initialHeldAt.slice(0, 16) : nowISO(), kind: initialKind ?? "student", content: "", nextPlan: "" }
  const contentRef = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (initialHeldAt) {
      contentRef.current?.focus() // 일정에서 왔으면 일시는 채워져 있으니 바로 내용부터
    }
  }, [initialHeldAt])
  const [heldAt, setHeldAt] = useState(initial.heldAt)
  const [kind, setKind] = useState<NoteKind>(initial.kind)
  const [content, setContent] = useState(initial.content)
  const [nextPlan, setNextPlan] = useState(initial.nextPlan)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 저장 방지)

  // 저장하지 않은 글이 있는가: 새로 쓰기면 뭔가 적었는지, 고치기면 원래 값과 달라졌는지
  const dirty = note
    ? content !== note.content || nextPlan !== (note.next_plan || "") || heldAt !== note.held_at.slice(0, 16) || kind !== note.kind
    : content.trim() !== "" || nextPlan.trim() !== ""
  useEffect(() => {
    onDirtyChange?.(dirty)
  }, [dirty, onDirtyChange])
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange]) // 폼이 사라지면(저장 뒤 · 종결 뒤) '없음'으로 되돌린다

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      let saved: NoteOut
      if (note) {
        // 고치기: 다음 계획을 지웠으면 ""를 보내야 지워진다 (null은 '안 바꿈' — 1-4 ③)
        saved = await updateNote(note.id, { held_at: heldAt, kind, content, next_plan: nextPlan })
      } else {
        saved = await createNote(caseId, { held_at: heldAt, kind, content, next_plan: nextPlan || null })
        setContent("") // 새로 쓰기만: 저장했으니 칸을 비운다 (일시는 그대로 둔다)
        setNextPlan("")
        setKind("student") // 다음 일지는 학생 회기부터 — 보호자 상담이 이어서 잘못 찍히지 않게
      }
      onSaved(saved)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSaving(false)
    }
  }

    return (
    <form className="note-form" onSubmit={handleSubmit}>
      <div className="note-form-head">
        <h3>{note ? "상담일지 고치기" : "새 상담일지"}</h3>
        {aside}
      </div>
      <label>
        상담 일시
        <input
          type="datetime-local"
          value={heldAt}
          onChange={(e) => setHeldAt(e.target.value)}
          required
        />
      </label>
      {/* 구분 (4-10): 학생 회기 · 보호자 상담 — 보호자 통화는 같은 케이스에 남기되 회기 번호를 받지 않는다 */}
      <fieldset className="note-kind">
        <legend>구분</legend>
        {(Object.keys(NOTE_KIND_LABEL) as NoteKind[]).map((value) => (
          <label key={value}>
            <input type="radio" name="kind" value={value} checked={kind === value} onChange={() => setKind(value)} />
            {NOTE_KIND_LABEL[value]}
          </label>
        ))}
      </fieldset>
      <label>
        상담 내용
        <textarea
          ref={contentRef}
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
        <button type="submit" className="fill-button" disabled={saving}>
          {saving ? "저장 중…" : "저장"}
        </button>
        {onCancel && (
          <button type="button" className="line-button" onClick={onCancel}>
            취소
          </button>
        )}
      </div>
    </form>
  )
}

export default NoteForm
