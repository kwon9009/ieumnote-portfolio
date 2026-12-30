import { useState, type SubmitEvent } from "react"

import { ApiError, createExternalResult, deleteExternalResult, updateExternalResult } from "../api"
import { confirmLeave, useDraft } from "../draft"
import { todayISO } from "../format"
import { EXTERNAL_AGENCIES, EXTERNAL_TESTS } from "../labels"
import type { ExternalPreset, ExternalResult, ExternalResultIn, ScaleScore } from "../types"

function scoresText(scores: ScaleScore[]): string {
  return scores.map((one) => `${one.scale} ${one.value}`.trim()).join("\n")
}

// "D(우울) 71"을 { scale: "D(우울)", value: "71" }로 바꾼다. 마지막 낱말이 점수다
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

// 문항을 전산에 넣을 수 없는 검사(MMPI-A 등)의 결과를 적고 고치는 양식. 척도 점수는 한 줄에 하나씩 적는다
function ExternalResultForm({
  titleId,
  studentId,
  initial,
  preset,
  inline,
  onSaved,
  onDeleted,
  onCancel,
}: {
  titleId: string
  studentId: number
  initial?: ExternalResult // 있으면 고치기
  preset?: ExternalPreset | null // 앞에서 적은 검사 이름, 실시일, 기관을 다음 학생에게 이어 준다
  inline?: boolean // 창(Modal)이 아니라 화면에 바로 놓을 때
  onSaved: (saved: ExternalResult) => void
  onDeleted?: () => void
  onCancel: () => void
}) {
  const [testName, setTestName] = useState(initial?.test_name ?? preset?.test_name ?? "")
  const [administeredOn, setAdministeredOn] = useState(
    initial?.administered_on ?? preset?.administered_on ?? todayISO(),
  )
  const [agency, setAgency] = useState(initial?.agency ?? preset?.agency ?? "")
  const filled = initial === undefined && !!preset // 앞 칸이 채워져 있으면 척도 점수부터 적는다
  const [scores, setScores] = useState(initial ? scoresText(initial.scores) : "")
  const [summary, setSummary] = useState(initial?.summary ?? "")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [touched, setTouched] = useState(false) // 고친 칸이 있는지. 닫을 때 묻는다
  useDraft(touched)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const parsed = parseScores(scores)
    if (parsed.error) {
      setError(parsed.error)
      return
    }
    const body: ExternalResultIn = {
      test_name: testName.trim(),
      administered_on: administeredOn,
      agency: agency.trim() || null,
      scores: parsed.scores,
      summary: summary.trim() || null,
    }
    setError("")
    setSaving(true)
    try {
      onSaved(
        initial
          ? await updateExternalResult(initial.id, body)
          : await createExternalResult(studentId, body),
      )
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  async function handleDelete() {
    if (
      initial === undefined ||
      !window.confirm("이 외부 검사 결과를 삭제할까요? 복원할 수 없습니다.")
    ) {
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
    <form
      className="note-form external-form"
      onSubmit={handleSubmit}
      onChange={() => setTouched(true)}
    >
      <h3 id={titleId}>{initial ? "외부 검사 결과 수정" : "외부 검사 결과 기록"}</h3>
      <div className="external-grid">
        <label>
          검사명
          <input
            list="external-tests"
            value={testName}
            required
            maxLength={100}
            placeholder="예: MMPI-A"
            autoFocus={inline && !filled}
            onChange={(e) => setTestName(e.target.value)}
          />
          <datalist id="external-tests">
            {EXTERNAL_TESTS.map((name) => (
              <option key={name} value={name} />
            ))}
          </datalist>
        </label>
        <label>
          실시일
          <input
            type="date"
            value={administeredOn}
            min="2000-01-01"
            max={todayISO()}
            required
            onChange={(e) => setAdministeredOn(e.target.value)}
          />
        </label>
        <label>
          실시 기관
          <input
            list="external-agencies"
            value={agency}
            maxLength={100}
            placeholder="예: ○○ Wee센터"
            onChange={(e) => setAgency(e.target.value)}
          />
          <datalist id="external-agencies">
            {EXTERNAL_AGENCIES.map((name) => (
              <option key={name} value={name} />
            ))}
          </datalist>
        </label>
      </div>
      <label>
        척도 점수
        <textarea
          value={scores}
          rows={4}
          placeholder={"한 줄에 하나, 척도와 점수를 띄어서\n예: D(우울) 71\nPt(강박) 68"}
          autoFocus={inline && filled}
          onChange={(e) => setScores(e.target.value)}
        />
      </label>
      <label>
        해석 요약
        <textarea
          value={summary}
          rows={5}
          maxLength={4000}
          placeholder="예: 우울과 강박 척도가 높고 자기 비난이 두드러짐. 센터에서 월 1회 심리치료 권고"
          onChange={(e) => setSummary(e.target.value)}
        />
      </label>
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        {initial && (
          <button
            type="button"
            className="line-button external-delete"
            onClick={handleDelete}
            disabled={saving}
          >
            삭제
          </button>
        )}
        <button
          type="button"
          className="line-button"
          onClick={() => {
            if (confirmLeave()) onCancel()
          }}
          disabled={saving}
        >
          취소
        </button>
        <button type="submit" className="fill-button" disabled={saving}>
          {saving ? "저장 중…" : "저장"}
        </button>
      </div>
    </form>
  )
}

export default ExternalResultForm
