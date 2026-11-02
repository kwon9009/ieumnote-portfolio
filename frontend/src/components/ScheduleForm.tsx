import { useEffect, useMemo, useState, type SubmitEvent } from "react"

import { ApiError, createSchedule, getAssessments } from "../api"
import { RELATION_LABEL, SCHEDULE_KIND_LABEL, STUDENT_KINDS } from "../labels"
import type { AssessmentListItem, ScheduleItemOut, ScheduleKind, ScheduleRelation, StudentBrief } from "../types"
import { scheduleRange, studentLabel, todayISO } from "../format"

const KINDS: ScheduleKind[] = ["student", "program", "admin", "other"]   // 유형 4 (결정 64)
const TEST_KINDS: ScheduleKind[] = ["student", "program"] // 검사를 고를 수 있는 유형(재검사 · 학급 검사)
const RELATIONS: ScheduleRelation[] = ["student", "guardian", "teacher", "other"]

// 기본 일시: 내일 14:00 — 일정은 보통 다음 날 이후에 잡는다 (이 PC의 시각 = 한국 시간, datetime-local 칸 모양 "2026-10-25T14:00")
function defaultStartsAt(): string {
  const d = new Date()
  d.setDate(d.getDate() + 1)
  const two = (n: number) => String(n).padStart(2, "0")
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T14:00`
}

// 교시 칩 (4-11, 다른 상담 도구 벤치마크 ④): 학교는 시각보다 교시로 말한다. 누르면 일시의 시각 부분만 바뀌고 저장은 시각뿐 — 기본 중등 시간표(45분 수업 · 10분 쉬는 시간 · 4교시 뒤 점심).
// 학교마다 달라 나중에 설정으로 — 지금은 상수 하나
const PERIODS: [string, string][] = [["1교시", "09:00"], ["2교시", "09:55"], ["3교시", "10:50"], ["4교시", "11:45"], ["5교시", "13:30"], ["6교시", "14:25"], ["7교시", "15:20"]]

// 일정 추가 칸 (4-6): 홈(학생을 고른다) · 케이스 화면(그 학생으로 고정) · 월간 화면(그 날짜로, 4-11)이 같이 쓴다
function ScheduleForm({ students = [], fixedStudent, initialStartsAt, onSaved, onCancel }: {
  students?: StudentBrief[] // 고를 수 있는 내 학생 (홈)
  fixedStudent?: StudentBrief // 케이스 화면: 이 학생의 일정
  initialStartsAt?: string // 월간 화면: 누른 날짜의 14:00 — 비우면 내일 14:00
  onSaved: (item: ScheduleItemOut) => void
  onCancel: () => void
}) {
  const [kind, setKind] = useState<ScheduleKind>("student")
  const [relation, setRelation] = useState<ScheduleRelation>("student")
  const [startsAt, setStartsAt] = useState(initialStartsAt ?? defaultStartsAt())
  const [studentId, setStudentId] = useState(fixedStudent ? String(fixedStudent.id) : "") // "" = 학생 없는 일정
  const [title, setTitle] = useState("")
  const [assessmentId, setAssessmentId] = useState("")
  const [note, setNote] = useState("")
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null) // 재검사 · 학급 검사를 골랐을 때만 불러온다
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const range = scheduleRange(todayISO()) // 앞뒤 1년 (결정 30) — 지난 날짜도 고를 수 있다
  const withTest = TEST_KINDS.includes(kind)
  const needsStudent = STUDENT_KINDS.includes(kind)
  const needsTitle = !needsStudent && studentId === "" // 학생 없는 일정(학급 검사 · 회의 · 기타)은 제목으로 부른다
  // 학생 고르기는 코드순 — 홈 표의 위험도순은 코드로 찾을 때 뒤섞여 보인다 (찾기 칸이 없는 고르기 칸이라 순서가 유일한 길잡이).
  // 정렬은 학생 목록이 바뀔 때만 — 담당 수백 명이면 메모 칸에 한 글자 칠 때마다 다시 줄 세우지 않게 (F4-2)
  const options = useMemo(() => [...students].sort((a, b) => a.display_code.localeCompare(b.display_code, "ko", { numeric: true })), [students])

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
        relation: kind === "student" ? relation : null,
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
        <div className="schedule-when-block">
          <label>
            일시
            <input className="schedule-when" type="datetime-local" value={startsAt} min={range.min} max={range.max} onChange={(e) => setStartsAt(e.target.value)} required />
          </label>
          <div className="period-chips" role="group" aria-label="교시">  {/* label 밖 — 입력칸 이름에 칩 글자가 섞이지 않게 */}
            {PERIODS.map(([label, clock]) => (
              <button
                type="button"
                key={label}
                className="chip period-chip"
                aria-pressed={startsAt.slice(11, 16) === clock}
                onClick={() => setStartsAt((current) => `${(current.length >= 10 ? current : defaultStartsAt()).slice(0, 10)}T${clock}`)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <label>
          종류
          <select className="schedule-kind" value={kind} onChange={(e) => setKind(e.target.value as ScheduleKind)}>
            {KINDS.map((k) => <option key={k} value={k}>{SCHEDULE_KIND_LABEL[k]}</option>)}
          </select>
        </label>
      </div>
      {needsStudent && (
        <fieldset className="note-kind">
          <legend>관계</legend>
          {RELATIONS.map((value) => (
            <label key={value}>
              <input type="radio" name="schedule-relation" value={value} checked={relation === value} onChange={() => setRelation(value)} />
              {RELATION_LABEL[value]}
            </label>
          ))}
        </fieldset>
      )}
      {fixedStudent ? (
        <p className="schedule-form-student">학생 <b>{studentLabel(fixedStudent)}</b></p>
      ) : (
        <label>
          학생
          <select className="schedule-student" value={studentId} required={needsStudent} onChange={(e) => setStudentId(e.target.value)}>
            <option value="">없음</option>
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
            <option value="">없음</option>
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
        <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
        <button type="button" className="line-button" onClick={onCancel} disabled={saving}>취소</button>
      </div>
    </form>
  )
}

export default ScheduleForm
