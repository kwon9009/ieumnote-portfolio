import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, createSchedule, getAssessments } from "../api"
import { SCHEDULE_KIND_LABEL } from "../labels"
import type { AssessmentListItem, ScheduleItemOut, ScheduleKind, StudentBrief } from "../types"
import { studentLabel } from "../format"

const KINDS: ScheduleKind[] = ["counseling", "guardian", "retest", "class_test", "meeting", "other"]
const TEST_KINDS: ScheduleKind[] = ["retest", "class_test"] // 검사를 고를 수 있는 종류
const STUDENT_KINDS: ScheduleKind[] = ["counseling", "guardian", "retest"] // 학생이 꼭 있어야 하는 종류 — 서버도 같은 규칙 (schemas/schedule.py)

// 기본 일시: 내일 14:00 — 일정은 보통 다음 날 이후에 잡는다 (이 PC의 시각 = 한국 시간, datetime-local 칸 모양 "2026-10-25T14:00")
function defaultStartsAt(): string {
  const d = new Date()
  d.setDate(d.getDate() + 1)
  const two = (n: number) => String(n).padStart(2, "0")
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T14:00`
}

// 일정 추가 칸 (4-6): 홈(학생을 고른다)과 케이스 화면(그 학생으로 고정)이 같이 쓴다
function ScheduleForm({ students = [], fixedStudent, onSaved, onCancel }: {
  students?: StudentBrief[] // 고를 수 있는 내 학생 (홈)
  fixedStudent?: StudentBrief // 케이스 화면: 이 학생의 일정
  onSaved: (item: ScheduleItemOut) => void
  onCancel: () => void
}) {
  const [kind, setKind] = useState<ScheduleKind>("counseling")
  const [startsAt, setStartsAt] = useState(defaultStartsAt())
  const [studentId, setStudentId] = useState(fixedStudent ? String(fixedStudent.id) : "") // "" = 학생 없는 일정
  const [title, setTitle] = useState("")
  const [assessmentId, setAssessmentId] = useState("")
  const [note, setNote] = useState("")
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null) // 재검사 · 학급 검사를 골랐을 때만 불러온다
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const withTest = TEST_KINDS.includes(kind)
  const needsStudent = STUDENT_KINDS.includes(kind)
  const needsTitle = !needsStudent && studentId === "" // 학생 없는 일정(학급 검사 · 회의 · 기타)은 제목으로 부른다
  // 학생 고르기는 코드순 — 홈 표의 위험도순은 코드로 찾을 때 뒤섞여 보인다 (찾기 칸이 없는 고르기 칸이라 순서가 유일한 길잡이)
  const options = [...students].sort((a, b) => a.display_code.localeCompare(b.display_code, "ko", { numeric: true }))

  useEffect(() => {
    if (withTest && assessments === null) {
      getAssessments().then(setAssessments).catch(() => setAssessments([]))
    }
  }, [withTest, assessments])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      const item = await createSchedule({
        kind,
        starts_at: startsAt,
        student_id: studentId === "" ? null : Number(studentId),
        title: needsTitle ? title.trim() : null,
        assessment_id: withTest && assessmentId !== "" ? assessmentId : null,
        note: note.trim() || null,
      })
      onSaved(item) // 성공하면 부모가 칸을 닫고 목록을 다시 받는다
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  return (
    <form className="note-form schedule-form" onSubmit={handleSubmit}>
      <h3>일정 추가</h3>
      <div className="schedule-form-row">
        <label>
          일시
          <input className="schedule-when" type="datetime-local" value={startsAt} onChange={(e) => setStartsAt(e.target.value)} required />
        </label>
        <label>
          종류
          <select className="schedule-kind" value={kind} onChange={(e) => setKind(e.target.value as ScheduleKind)}>
            {KINDS.map((k) => <option key={k} value={k}>{SCHEDULE_KIND_LABEL[k]}</option>)}
          </select>
        </label>
      </div>
      {fixedStudent ? (
        <p className="schedule-form-student">학생 · <b>{studentLabel(fixedStudent)}</b></p>
      ) : (
        <label>
          학생
          <select className="schedule-student" value={studentId} required={needsStudent} onChange={(e) => setStudentId(e.target.value)}>
            <option value="">— 없음 —</option>
            {options.map((s) => <option key={s.id} value={s.id}>{studentLabel(s)}</option>)}
          </select>
        </label>
      )}
      {needsTitle && (
        <label>
          제목
          <input className="schedule-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={100} required />
        </label>
      )}
      {withTest && (
        <label>
          검사 (선택)
          <select className="schedule-assessment" value={assessmentId} onChange={(e) => setAssessmentId(e.target.value)}>
            <option value="">— 없음 —</option>
            {(assessments ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </label>
      )}
      <label>
        메모 (선택)
        <input className="schedule-note-input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />
      </label>
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="submit" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
        <button type="button" className="secondary" onClick={onCancel} disabled={saving}>취소</button>
      </div>
    </form>
  )
}

export default ScheduleForm
