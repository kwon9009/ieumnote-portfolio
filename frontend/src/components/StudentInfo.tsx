import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, deleteEnrollment, getStudent, updateStudent } from "../api"
import { confirmLeave, useDraft } from "../draft"
import { dateWords, schoolYearOf, todayISO } from "../format"
import { STUDENT_STATUS_LABEL } from "../labels"
import type { EnrollmentLine, StudentDetail } from "../types"
import StudentFields, {
  checkStudentValues,
  emptyStudentValues,
  studentValues,
  toStudentBody,
  type StudentValues,
} from "./StudentFields"

// 학생 정보를 고치는 창. 학년도를 올려 저장하면 앞 학년도의 자리가 학적 이력에 남는다
// 학적 이력의 삭제는 저장 버튼과 상관없이 바로 적용된다
function StudentInfo({
  studentId,
  titleId,
  onSaved,
  onChanged,
  onClose,
}: {
  studentId: number
  titleId?: string // 창 제목의 id
  onSaved: (saved: StudentDetail) => void
  onChanged?: (saved: StudentDetail) => void // 창은 열려 있는데 서버의 학생이 바뀌었을 때(학적 이력 삭제)
  onClose: () => void
}) {
  const [loaded, setLoaded] = useState(false)
  const [values, setValues] = useState<StudentValues>(emptyStudentValues)
  // 서버에 저장된 학년도와 학적 이력(최근 학년도부터)
  const [stored, setStored] = useState<{ year: number; lines: EnrollmentLine[] }>({
    year: 0,
    lines: [],
  })
  const [touched, setTouched] = useState(false) // 고친 칸이 있는지. 닫을 때 묻는다
  useDraft(touched)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [removing, setRemoving] = useState(false)

  useEffect(() => {
    async function load() {
      try {
        const student = await getStudent(studentId)
        setValues(studentValues(student))
        setStored({ year: student.school_year, lines: student.enrollments })
        setLoaded(true)
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const problem = checkStudentValues(values)
    setError(problem)
    if (problem) {
      return
    }
    setSaving(true)
    try {
      // 학년도와 학적은 이 창에서만 보낸다. 재학이면 날짜를 비운다
      const enrollment = {
        status: values.status,
        ended_on: values.status === "enrolled" ? null : values.endedOn || null,
      }
      onSaved(
        await updateStudent(studentId, {
          ...toStudentBody(values),
          school_year: Number(values.schoolYear),
          ...enrollment,
        }),
      )
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  // 지금 학년도의 줄을 지우면 앞 학년도의 자리로 돌아간다. 입력하던 다른 칸은 그대로 둔다
  async function removeLine(one: EnrollmentLine) {
    // 최근 학년도부터 오므로 처음 나오는 앞 학년도가 직전 학년도다
    const back =
      one.school_year === stored.year
        ? stored.lines.find((line) => line.school_year < one.school_year)
        : undefined
    const question =
      back !== undefined
        ? `${one.school_year}학년도 학적(${one.display_code})을 삭제하면 학생이 ${back.school_year}학년도 ${back.display_code} 자리로 돌아갑니다. 삭제할까요?`
        : `${one.school_year}학년도 학적(${one.display_code})을 삭제할까요? 상담 기록은 그대로 남습니다.`
    if (!window.confirm(question)) {
      return
    }
    setRemoving(true)
    setError("")
    try {
      const student = await deleteEnrollment(studentId, one.school_year)
      setStored({ year: student.school_year, lines: student.enrollments })
      if (back !== undefined) {
        setValues((now) => ({
          ...now,
          schoolYear: String(student.school_year),
          grade: String(student.grade),
          classNo: String(student.class_no),
          number: String(student.number),
          status: student.status,
          endedOn: student.ended_on ?? "",
        }))
        onChanged?.(student)
      }
    } catch (err) {
      // 돌아갈 자리에 다른 학생이 있으면 409
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setRemoving(false)
    }
  }

  if (!loaded) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  // 이력이 두 줄 이상이면 앞 학년도는 고를 수 없다. 되돌릴 때는 이력의 줄을 삭제한다
  const thisYear = schoolYearOf(todayISO())
  const choices =
    stored.lines.length > 1
      ? [stored.year, thisYear, thisYear + 1].filter((year) => year >= stored.year)
      : [stored.year, thisYear - 1, thisYear, thisYear + 1]
  const schoolYears = [...new Set(choices)].sort((a, b) => a - b)
  const movingUp = Number(values.schoolYear) > stored.year // 새 학년도로 올리면 자리도 새로 적어야 한다
  const yearNote = movingUp ? (
    <p className="seat-note" role="status">
      학년, 반, 번호를 {values.schoolYear}학년도의 자리로 수정해 주세요. {stored.year}학년도의
      자리는 학적 이력에 남습니다.
    </p>
  ) : undefined

  return (
    <form
      className="note-form student-info"
      onSubmit={handleSubmit}
      onChange={() => setTouched(true)}
    >
      <h3 id={titleId}>학생 정보</h3>
      <StudentFields
        values={values}
        onChange={(patch) => setValues((current) => ({ ...current, ...patch }))}
        withStatus
        schoolYears={schoolYears}
        seatNote={yearNote}
      />
      {stored.lines.length > 1 && (
        <fieldset className="form-section enrollment-history">
          <legend>학적 이력</legend>
          <table className="student-table">
            <thead>
              <tr>
                <th scope="col">학년도</th>
                <th scope="col">학반번호</th>
                <th scope="col">학적</th>
                <th scope="col">관리</th>
              </tr>
            </thead>
            <tbody>
              {stored.lines.map((one) => (
                <tr key={one.school_year}>
                  <td>{one.school_year}</td>
                  <td className="code">{one.display_code}</td>
                  <td>
                    {STUDENT_STATUS_LABEL[one.status]}
                    {one.ended_on !== null && ` (${dateWords(one.ended_on)})`}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="link-button"
                      aria-label={`${one.school_year}학년도 학적 삭제`}
                      onClick={() => removeLine(one)}
                      disabled={saving || removing}
                    >
                      삭제
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </fieldset>
      )}
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button
          type="button"
          className="line-button"
          onClick={() => {
            if (confirmLeave()) onClose()
          }}
          disabled={saving}
        >
          취소
        </button>
        <button type="submit" className="fill-button" disabled={saving || removing}>
          {saving ? "저장 중…" : "저장"}
        </button>
      </div>
    </form>
  )
}

export default StudentInfo
