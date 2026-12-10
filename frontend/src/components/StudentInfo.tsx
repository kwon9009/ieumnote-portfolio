import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, deleteEnrollment, getStudent, updateStudent } from "../api"
import { confirmLeave, useDraft } from "../draft"
import { dateWords, schoolYearOf, todayISO } from "../format"
import { STUDENT_STATUS_LABEL } from "../labels"
import type { EnrollmentLine, StudentDetail } from "../types"
import StudentFields, { checkStudentValues, emptyStudentValues, studentValues, toStudentBody, type StudentValues } from "./StudentFields"

// 학생 정보 창 (4-9-d): 등록 화면과 같은 칸 묶음(components/StudentFields — 이름 · 자리 · 생년월일 · 성별 · 정서행동특성검사 · 동의 · 연락처 묶음 · 메모)을 고친다
// — 이름 오타 · 반 이동 · 1년에 한 번 오는 관심군 명단 · 바뀐 보호자 연락처. 케이스 · 학생 머리의 '학생 정보'를 누르면 창으로 열린다 (결정 69).
// 저장은 고치기 주소(PATCH) 하나 — 자리를 옮길 때 그 자리에 누가 있으면 서버의 409 문구가 그대로.
// 학적(재학, 전출, 졸업 들)과 그 날짜도 여기서 고친다 (F25-m, 결정 153). 재학이 아닌 학생은 '지난 학생'이 되어 평소 목록과 반 명단에서 빠지고, 기록은 그대로 남는다.
// 학년도도 여기서 고친다 (F25-o, 결정 155): 큰 쪽으로 고쳐 저장하면 한 명을 새 학년도로 올리는 것이고, 앞 학년도의 자리는 학적 이력에 남는다.
// 학적 이력이 두 줄 이상이면 표로 보여 주고 줄마다 '삭제'를 둔다: 잘못 생긴 줄을 바로잡는 길이다. 지금 학년도의 줄을 지우면 학생이 바로 앞 학년도의 자리로 돌아간다
// (명단을 올리다 다른 학생과 잘못 이어진 것을 되돌릴 때). 지우기는 저장 버튼을 기다리지 않고 바로 서버로 간다(확인을 한 번 묻는다).
// 관심군을 머리의 고르기로 두지 않는 이유: 위험도(이 케이스를 보는 상담사의 판단) 옆에 나란히 서면 같은 것의 두 버전처럼 읽힌다 (사용자 피드백 2026-10-26)
function StudentInfo({ studentId, titleId, onSaved, onChanged, onClose }: {
  studentId: number
  titleId?: string // 창 제목의 id (결정 69 — 창으로 연다)
  onSaved: (saved: StudentDetail) => void // 서버가 돌려준 학생 — 부모가 머리의 이름 · 코드 · 관심군을 바꾼다
  onChanged?: (saved: StudentDetail) => void // 창은 그대로인데 서버의 학생이 바뀌었다 (F25-o): 학적 이력의 줄을 지워 자리가 돌아갔다. 부모가 머리의 코드를 바꾼다
  onClose: () => void
}) {
  const [loaded, setLoaded] = useState(false) // 서버에서 학생을 읽어 왔는가
  const [values, setValues] = useState<StudentValues>(emptyStudentValues)
  const [stored, setStored] = useState<{ year: number; lines: EnrollmentLine[] }>({ year: 0, lines: [] }) // 서버에 있는 학년도와 학적 이력(늦은 학년도부터) (F25-o)
  const [touched, setTouched] = useState(false) // 칸을 하나라도 바꿨는가 — 닫을 때 묻는다 (결정 69)
  useDraft(touched)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [removing, setRemoving] = useState(false) // 학적 이력의 줄을 지우는 중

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
    const problem = checkStudentValues(values) // 기관명 없는 연계기관은 보내기 전에 말한다(서버도 422)
    setError(problem)
    if (problem) {
      return
    }
    setSaving(true)
    try {
      // 학적은 이 창만 보낸다 (F25-m): 등록은 보내지 않는다(새 학생은 재학). 재학이면 날짜는 비운다. 학년도도 이 창만 보낸다 (F25-o)
      const enrollment = { status: values.status, ended_on: values.status === "enrolled" ? null : values.endedOn || null }
      onSaved(await updateStudent(studentId, { ...toStudentBody(values), school_year: Number(values.schoolYear), ...enrollment }))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  // 학적 이력의 한 줄 지우기 (F25-o). 지금 학년도의 줄이면 학생이 바로 앞 학년도의 자리로 돌아간다: 자리와 학적 칸만 서버의 값으로 바꾸고, 다른 칸에 치던 것은 그대로 둔다
  async function removeLine(one: EnrollmentLine) {
    const back = one.school_year === stored.year ? stored.lines.find((line) => line.school_year < one.school_year) : undefined // 늦은 학년도부터 온다: 처음 만나는 앞 학년도가 바로 앞이다
    const question = back !== undefined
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
        setValues((now) => ({ ...now, schoolYear: String(student.school_year), grade: String(student.grade), classNo: String(student.class_no), number: String(student.number),
                              status: student.status, endedOn: student.ended_on ?? "" }))
        onChanged?.(student)
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") // 돌아갈 자리에 다른 학생이 있으면 서버의 409 문구가 그대로
    } finally {
      setRemoving(false)
    }
  }

  if (!loaded) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  // 고를 수 있는 학년도 (F25-o): 학생의 학년도, 올해, 다음 해. 이력이 한 줄뿐인 학생은 지난해도 고를 수 있다(등록 화면과 같은 범위: 학년도를 잘못 넣은 것을 바로잡는다).
  // 이력이 두 줄 이상이면 앞 학년도는 고르지 못한다: 되돌리는 길은 아래 표의 '삭제'다(학년도만 작게 고치면 앞 학년도의 자리가 지금 자리로 덮인다)
  const thisYear = schoolYearOf(todayISO())
  const choices = stored.lines.length > 1 ? [stored.year, thisYear, thisYear + 1].filter((year) => year >= stored.year) : [stored.year, thisYear - 1, thisYear, thisYear + 1]
  const schoolYears = [...new Set(choices)].sort((a, b) => a - b)
  const movingUp = Number(values.schoolYear) > stored.year // 새 학년도로 올리는 중: 자리 칸을 새 자리로 고쳐야 한다
  const yearNote = movingUp
    ? <p className="seat-note" role="status">학년, 반, 번호를 {values.schoolYear}학년도의 자리로 수정해 주세요. {stored.year}학년도의 자리는 학적 이력에 남습니다.</p>
    : undefined

  return (
    <form className="note-form student-info" onSubmit={handleSubmit} onChange={() => setTouched(true)}>
      <h3 id={titleId}>학생 정보</h3>
      <StudentFields values={values} onChange={(patch) => setValues((current) => ({ ...current, ...patch }))} withStatus schoolYears={schoolYears} seatNote={yearNote} />
      {stored.lines.length > 1 && (
        <fieldset className="form-section enrollment-history">
          <legend>학적 이력</legend>
          <table className="student-table">
            <thead>
              <tr><th scope="col">학년도</th><th scope="col">학반번호</th><th scope="col">학적</th><th scope="col">관리</th></tr>
            </thead>
            <tbody>
              {stored.lines.map((one) => (
                <tr key={one.school_year}>
                  <td>{one.school_year}</td>
                  <td className="code">{one.display_code}</td>
                  <td>{STUDENT_STATUS_LABEL[one.status]}{one.ended_on !== null && ` (${dateWords(one.ended_on)})`}</td>
                  <td>
                    <button type="button" className="link-button" aria-label={`${one.school_year}학년도 학적 삭제`} onClick={() => removeLine(one)} disabled={saving || removing}>삭제</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </fieldset>
      )}
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onClose() }} disabled={saving}>취소</button>
        <button type="submit" className="fill-button" disabled={saving || removing}>{saving ? "저장 중…" : "저장"}</button>
      </div>
    </form>
  )
}

export default StudentInfo
