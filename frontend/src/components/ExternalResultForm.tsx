import { useState, type SubmitEvent } from "react"

import { ApiError, createExternalResult, deleteExternalResult, updateExternalResult } from "../api"
import { confirmLeave, useDraft } from "../draft"
import { todayISO } from "../format"
import { EXTERNAL_AGENCIES, EXTERNAL_TESTS } from "../labels"
import type { ExternalResult, ExternalResultIn, ScaleScore } from "../types"

// 외부 검사 결과 (F10, ⑨): MMPI-A처럼 문항을 전산에 넣을 수 없는 검사, Wee센터 심층평가의 결과를 기록한다 — 검사명, 실시일, 기관, 척도 점수, 해석 요약.
// 새로 적기와 고치기가 같은 양식. 고치기엔 '지우기'도 있다(되살리기 없음 — 접속기록엔 남는다). 척도 점수는 한 줄에 하나, 척도와 점수를 띄어 적는다
function scoresText(scores: ScaleScore[]): string {
  return scores.map((one) => `${one.scale} ${one.value}`.trim()).join("\n")
}

// "D(우울) 71" → { scale: "D(우울)", value: "71" }. 마지막 토막이 점수, 앞이 척도. 토막이 하나뿐이면 어디까지가 척도인지 알 수 없어 알려 준다
function parseScores(text: string): { scores: ScaleScore[]; error: string } {
  const scores: ScaleScore[] = []
  for (const raw of text.split("\n")) {
    const line = raw.trim()
    if (line === "") {
      continue
    }
    const parts = line.split(/\s+/)
    if (parts.length < 2) {
      return { scores, error: `'${line}': 척도와 점수를 띄어 적어 주세요 (예: D(우울) 71)` }
    }
    const value = parts.pop() as string
    scores.push({ scale: parts.join(" "), value })
  }
  return { scores, error: "" }
}

function ExternalResultForm({ titleId, studentId, initial, onSaved, onDeleted, onCancel }: {
  titleId: string
  studentId: number
  initial?: ExternalResult // 있으면 고치기
  onSaved: (saved: ExternalResult) => void
  onDeleted?: () => void
  onCancel: () => void
}) {
  const [testName, setTestName] = useState(initial?.test_name ?? "")
  const [administeredOn, setAdministeredOn] = useState(initial?.administered_on ?? todayISO())
  const [agency, setAgency] = useState(initial?.agency ?? "")
  const [scores, setScores] = useState(initial ? scoresText(initial.scores) : "")
  const [summary, setSummary] = useState(initial?.summary ?? "")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [touched, setTouched] = useState(false) // 칸을 하나라도 바꿨는가 — 닫을 때 묻는다 (결정 69)
  useDraft(touched)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const parsed = parseScores(scores)
    if (parsed.error) {
      setError(parsed.error)
      return
    }
    const body: ExternalResultIn = { test_name: testName.trim(), administered_on: administeredOn, agency: agency.trim() || null, scores: parsed.scores, summary: summary.trim() || null }
    setError("")
    setSaving(true)
    try {
      onSaved(initial ? await updateExternalResult(initial.id, body) : await createExternalResult(studentId, body))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  async function handleDelete() {
    if (initial === undefined || !window.confirm("이 외부 검사 결과를 지울까요? 되살릴 수 없습니다.")) {
      return
    }
    setError("")
    setSaving(true)
    try {
      await deleteExternalResult(initial.id)
      onDeleted?.()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  return (
    <form className="note-form external-form" onSubmit={handleSubmit} onChange={() => setTouched(true)}>
      <h3 id={titleId}>{initial ? "외부 검사 결과 수정" : "외부 검사 결과 기록"}</h3>
      <div className="external-grid">
        <label>
          검사명
          <input list="external-tests" value={testName} required maxLength={100} placeholder="예: MMPI-A" onChange={(e) => setTestName(e.target.value)} />
          <datalist id="external-tests">
            {EXTERNAL_TESTS.map((name) => <option key={name} value={name} />)}
          </datalist>
          {/* 그림검사(HTP · KFD)는 기록지만 인쇄한다 (F18-c, 결정 89) — 그리게 하고 묻고 적은 뒤 여기에 요약을 남긴다 */}
          {["HTP", "KFD"].includes(testName.trim().toUpperCase()) && (
            <a className="external-form-link" href={`/forms/drawing/${testName.trim().toLowerCase()}`} target="_blank" rel="noreferrer">기록지 인쇄 →</a>
          )}
        </label>
        <label>
          실시일
          <input type="date" value={administeredOn} min="2000-01-01" max={todayISO()} required onChange={(e) => setAdministeredOn(e.target.value)} />
        </label>
        <label>
          실시 기관
          <input list="external-agencies" value={agency} maxLength={100} placeholder="예: ○○ Wee센터" onChange={(e) => setAgency(e.target.value)} />
          <datalist id="external-agencies">
            {EXTERNAL_AGENCIES.map((name) => <option key={name} value={name} />)}
          </datalist>
        </label>
      </div>
      <label>
        척도 점수
        <textarea value={scores} rows={4} placeholder={"한 줄에 하나, 척도와 점수를 띄어서\n예: D(우울) 71\nPt(강박) 68"} onChange={(e) => setScores(e.target.value)} />
      </label>
      <label>
        해석 요약
        <textarea value={summary} rows={5} maxLength={4000} placeholder="예: 우울과 강박 척도가 높고 자기 비난이 두드러짐. 센터에서 월 1회 심리치료 권고" onChange={(e) => setSummary(e.target.value)} />
      </label>
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
        <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onCancel() }} disabled={saving}>취소</button>
        {initial && <button type="button" className="line-button external-delete" onClick={handleDelete} disabled={saving}>삭제</button>}
      </div>
    </form>
  )
}

export default ExternalResultForm
