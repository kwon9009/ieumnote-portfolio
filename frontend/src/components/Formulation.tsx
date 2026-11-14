import { useState, type SubmitEvent } from "react"

import { ApiError, updateCase } from "../api"
import { FORMULATION_EXAMPLE, FORMULATION_FIELDS } from "../labels"
import type { CaseDetail, Formulation as FormulationValues } from "../types"
import { confirmLeave, useDraft } from "../draft"
import Clamp from "./Clamp"
import Modal from "./Modal"

function draftOf(value: FormulationValues | null): Record<string, string> {
  return Object.fromEntries(FORMULATION_FIELDS.map(([key]) => [key, value?.[key] ?? ""]))
}

// 사례개념화 (결정 65, 다른 상담 도구의 아홉 칸): 상담 화면엔 적은 칸만 목록으로 보이고, 적기와 고치기는 창에서 한다(결정 69 — 화면이 길어지지 않게).
// 칸마다 예시가 흐리게 들어 있다. 채운 칸만 저장되고 종결한 상담은 읽기만
function Formulation({ caseId, value, readOnly, onSaved }: {
  caseId: number
  value: FormulationValues | null
  readOnly: boolean
  onSaved: (saved: CaseDetail) => void
}) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<Record<string, string>>(() => draftOf(value))
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const filled = FORMULATION_FIELDS.filter(([key]) => (value?.[key] ?? "").trim() !== "")
  useDraft(open && FORMULATION_FIELDS.some(([key]) => draft[key] !== (value?.[key] ?? ""))) // 고치다 만 칸이 있으면 닫을 때 묻는다 (결정 69)

  function openForm() {
    setDraft(draftOf(value)) // 취소했다 다시 열면 저장된 값부터
    setError("")
    setOpen(true)
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      const saved = await updateCase(caseId, { formulation: Object.fromEntries(FORMULATION_FIELDS.map(([key]) => [key, draft[key].trim() || null])) as FormulationValues })
      onSaved(saved)
      setOpen(false)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="formulation">
      <div className="formulation-head">
        <h3>사례개념화</h3>
        {!readOnly && <button type="button" className="line-button" onClick={openForm}>{filled.length > 0 ? "수정" : "입력"}</button>}
      </div>
      {filled.length > 0 && (
        <dl className="formulation-list">
          {filled.map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd><Clamp lines={4}>{value?.[key]}</Clamp></dd>  {/* 칸마다 네 줄만 보이고 '더 보기'로 (F22-f) */}
            </div>
          ))}
        </dl>
      )}
      {open && (
        <Modal labelledBy="formulation-title" onClose={() => setOpen(false)} className="form-modal">
          <form className="note-form formulation-form" onSubmit={handleSubmit}>
            <h3 id="formulation-title">사례개념화</h3>
            {FORMULATION_FIELDS.map(([key, label]) => (
              <label key={key}>
                {label}
                <textarea value={draft[key]} rows={2} maxLength={2000} placeholder={FORMULATION_EXAMPLE[key]} onChange={(e) => setDraft((current) => ({ ...current, [key]: e.target.value }))} />
              </label>
            ))}
            {error && <p className="form-error">{error}</p>}
            <div className="note-form-buttons">
              <button type="button" className="line-button" onClick={() => { if (confirmLeave()) setOpen(false) }} disabled={saving}>취소</button>
              <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}

export default Formulation
