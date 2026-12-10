import { useState, type SubmitEvent } from "react"

import { ApiError, createExternalResult, deleteExternalResult, updateExternalResult } from "../api"
import { confirmLeave, useDraft } from "../draft"
import { todayISO } from "../format"
import { EXTERNAL_AGENCIES, EXTERNAL_TESTS } from "../labels"
import type { ExternalPreset, ExternalResult, ExternalResultIn, ScaleScore } from "../types"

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

function ExternalResultForm({ titleId, studentId, initial, preset, inline, onSaved, onDeleted, onCancel }: {
  titleId: string
  studentId: number
  initial?: ExternalResult // 있으면 고치기
  preset?: ExternalPreset | null // 새로 적을 때 미리 채울 검사명, 실시일, 기관 (F25-g): 외부 검사 결과 화면에서 앞에 적은 값을 다음 학생에게 이어 준다
  inline?: boolean // 창이 아니라 화면에 놓인 양식인가 (F25-g). 열리면 처음 적을 칸에 초점을 둔다(창은 Modal이 초점을 잡는다)
  onSaved: (saved: ExternalResult) => void
  onDeleted?: () => void
  onCancel: () => void
}) {
  const [testName, setTestName] = useState(initial?.test_name ?? preset?.test_name ?? "")
  const [administeredOn, setAdministeredOn] = useState(initial?.administered_on ?? preset?.administered_on ?? todayISO())
  const [agency, setAgency] = useState(initial?.agency ?? preset?.agency ?? "")
  const filled = initial === undefined && !!preset // 검사명, 실시일, 기관이 미리 채워졌는가. 그러면 처음 적을 칸은 척도 점수다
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
    if (initial === undefined || !window.confirm("이 외부 검사 결과를 삭제할까요? 복원할 수 없습니다.")) {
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
          <input list="external-tests" value={testName} required maxLength={100} placeholder="예: MMPI-A" autoFocus={inline && !filled} onChange={(e) => setTestName(e.target.value)} />
          <datalist id="external-tests">
            {EXTERNAL_TESTS.map((name) => <option key={name} value={name} />)}
          </datalist>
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
        <textarea value={scores} rows={4} placeholder={"한 줄에 하나, 척도와 점수를 띄어서\n예: D(우울) 71\nPt(강박) 68"} autoFocus={inline && filled} onChange={(e) => setScores(e.target.value)} />
      </label>
      <label>
        해석 요약
        <textarea value={summary} rows={5} maxLength={4000} placeholder="예: 우울과 강박 척도가 높고 자기 비난이 두드러짐. 센터에서 월 1회 심리치료 권고" onChange={(e) => setSummary(e.target.value)} />
      </label>
      {error && <p className="form-error">{error}</p>}
      {/* 창의 버튼은 오른쪽 아래에, 주된 버튼이 맨 끝 (F22-e). 삭제는 왼쪽 끝에 따로 둔다 */}
      <div className="note-form-buttons">
        {initial && <button type="button" className="line-button external-delete" onClick={handleDelete} disabled={saving}>삭제</button>}
        <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onCancel() }} disabled={saving}>취소</button>
        <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
      </div>
    </form>
  )
}

export default ExternalResultForm
