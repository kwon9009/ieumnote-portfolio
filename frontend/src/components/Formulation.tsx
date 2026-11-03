import { useState, type SubmitEvent } from "react"

import { ApiError, updateCase } from "../api"
import { FORMULATION_FIELDS } from "../labels"
import type { CaseDetail, Formulation as FormulationValues } from "../types"

// 사례개념화 (결정 65, 다른 상담 도구의 아홉 칸): 상담 화면에서 접힌 채 두고, 펼쳐서 적는다. 채운 칸만 저장되고 종결한 상담은 읽기만
function Formulation({ caseId, value, readOnly, onSaved }: {
  caseId: number
  value: FormulationValues | null
  readOnly: boolean
  onSaved: (saved: CaseDetail) => void
}) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<Record<string, string>>(() => Object.fromEntries(FORMULATION_FIELDS.map(([key]) => [key, value?.[key] ?? ""])))
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const filled = FORMULATION_FIELDS.filter(([key]) => (value?.[key] ?? "").trim() !== "")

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
        <h3>사례개념화{filled.length > 0 && <span className="muted"> {filled.length}칸</span>}</h3>
        {!readOnly && <button type="button" className="line-button" aria-expanded={open} onClick={() => setOpen((current) => !current)}>{open ? "접기" : filled.length > 0 ? "고치기" : "적기"}</button>}
      </div>
      {!open && filled.length > 0 && (
        <dl className="formulation-list">
          {filled.map(([key, label]) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>{value?.[key]}</dd>
            </div>
          ))}
        </dl>
      )}
      {open && (
        <form className="note-form formulation-form" onSubmit={handleSubmit}>
          {FORMULATION_FIELDS.map(([key, label]) => (
            <label key={key}>
              {label}
              <textarea value={draft[key]} rows={2} maxLength={2000} onChange={(e) => setDraft((current) => ({ ...current, [key]: e.target.value }))} />
            </label>
          ))}
          {error && <p className="form-error">{error}</p>}
          <div className="note-form-buttons">
            <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
            <button type="button" className="line-button" onClick={() => setOpen(false)} disabled={saving}>취소</button>
          </div>
        </form>
      )}
    </div>
  )
}

export default Formulation
