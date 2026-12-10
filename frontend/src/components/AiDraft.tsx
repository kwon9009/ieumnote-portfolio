import { useState } from "react"

import { ApiError, draftNote } from "../api"
import type { DraftIn, DraftOut, NoteKind } from "../types"

// AI 초안 (F13, 결정 83): 상세 일지 칸 아래 'AI 초안' 버튼과 초안 묶음. 적은 메모를 이 PC의 모델이 글로 정리한다 — 학생 이름은 서버가 가려 보내고,
// '상세 일지에 넣기'를 누르기 전엔 어디에도 저장되지 않는다. 상담일지 양식(NoteForm — 고치기)과 일정 · 일지 양식(LogForm — 새로 쓰기)이 같이 쓴다.
// 메모가 짧으면 서버가 422로 '메모를 몇 줄 적은 뒤'를 보낸다(AI는 적은 것을 정리할 뿐 새 사실을 만들지 않는다)
function AiDraft({ target, memo, kind, neisType, disabled, onApply }: {
  target: Pick<DraftIn, "student_id" | "case_id" | "note_id"> // 누구의 초안인지 — 일지(고치기) · 케이스 · 학생 중 하나
  memo: string // 상세 일지 칸에 적은 글
  kind: NoteKind
  neisType: string
  disabled?: boolean // 저장 중이거나 학생을 아직 안 골랐을 때
  onApply: (draft: DraftOut) => void // 양식이 칸에 넣는다 — 상세 일지는 바꾸고, 간결 일지는 비어 있을 때만. 다음 계획은 모델이 쓰지 않는다(상담사 몫)
}) {
  const [draft, setDraft] = useState<DraftOut | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  async function ask() {
    setError("")
    setBusy(true)
    try {
      setDraft(await draftNote({ ...target, memo, kind, neis_type: neisType || null }))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="note-ai-row">
        <button type="button" className="line-button note-ai-button" disabled={busy || disabled} onClick={ask}>{busy ? "AI가 쓰는 중…" : "AI 초안"}</button>
        <span className="field-hint">메모를 적은 뒤 누르면 이 PC 안의 AI가 정리합니다. 학생 이름은 보내지 않습니다</span>
      </div>
      {error && <p className="form-error note-ai-error">{error}</p>}
      {draft !== null && (
        <fieldset className="registry-block note-ai">
          <legend>AI 초안</legend>
          <p className="ai-sources">근거: {draft.sources.join(", ")} ({draft.model}, {draft.seconds}초)</p>
          {draft.warnings.map((line) => <p key={line} className="form-error">{line}</p>)}
          <p className="note-ai-text">{draft.content}</p>
          {draft.neis_line && <p className="note-ai-line">간결 일지: {draft.neis_line}</p>}
          <div className="transcript-actions">
            <button type="button" className="fill-button" onClick={() => { onApply(draft); setDraft(null) }}>상세 일지에 넣기</button>
            <button type="button" className="line-button" onClick={() => setDraft(null)}>닫기</button>
            <span className="muted">넣은 뒤 수정해서 저장하세요</span>
          </div>
        </fieldset>
      )}
    </>
  )
}

export default AiDraft
