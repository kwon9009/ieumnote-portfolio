import { useState } from "react"

import { ApiError, draftNote } from "../api"
import type { DraftIn, DraftOut, NoteKind } from "../types"

// 상세 일지에 적은 메모를 이 PC의 모델이 글로 정리한다
// 학생 이름은 서버가 가려서 보내고, '상세 일지에 넣기'를 누르기 전에는 어디에도 저장하지 않는다
function AiDraft({
  target,
  memo,
  kind,
  neisType,
  disabled,
  onApply,
}: {
  target: Pick<DraftIn, "student_id" | "case_id" | "note_id"> // 일지, 케이스, 학생 중 하나
  memo: string // 상세 일지 칸에 적은 글
  kind: NoteKind
  neisType: string
  disabled?: boolean
  onApply: (draft: DraftOut) => void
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
        <button
          type="button"
          className="line-button note-ai-button"
          disabled={busy || disabled}
          onClick={ask}
        >
          {busy ? "AI가 쓰는 중…" : "AI 초안"}
        </button>
        <span className="field-hint">
          메모를 적은 뒤 누르면 이 PC 안의 AI가 정리합니다. 학생 이름은 보내지 않습니다
        </span>
      </div>
      {error && <p className="form-error note-ai-error">{error}</p>}
      {draft !== null && (
        <fieldset className="registry-block note-ai">
          <legend>AI 초안</legend>
          <p className="ai-sources">
            근거: {draft.sources.join(", ")} ({draft.model}, {draft.seconds}초)
          </p>
          {draft.warnings.map((line) => (
            <p key={line} className="form-error">
              {line}
            </p>
          ))}
          <p className="note-ai-text">{draft.content}</p>
          {draft.neis_line && <p className="note-ai-line">간결 일지: {draft.neis_line}</p>}
          <div className="transcript-actions">
            <button
              type="button"
              className="fill-button"
              onClick={() => {
                onApply(draft)
                setDraft(null)
              }}
            >
              상세 일지에 넣기
            </button>
            <button type="button" className="line-button" onClick={() => setDraft(null)}>
              닫기
            </button>
            <span className="muted">넣은 뒤 수정해서 저장하세요</span>
          </div>
        </fieldset>
      )}
    </>
  )
}

export default AiDraft
