import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, getStudent, updateStudent } from "../api"
import { confirmLeave, useDraft } from "../draft"
import type { StudentDetail } from "../types"
import StudentFields, { checkStudentValues, emptyStudentValues, studentValues, toStudentBody, type StudentValues } from "./StudentFields"

// 학생 정보 창 (4-9-d): 등록 화면과 같은 칸 묶음(components/StudentFields — 이름 · 자리 · 생년월일 · 성별 · 정서행동특성검사 · 동의 · 연락처 묶음 · 메모)을 고친다
// — 이름 오타 · 반 이동 · 1년에 한 번 오는 관심군 명단 · 바뀐 보호자 연락처. 케이스 · 학생 머리의 '학생 정보'를 누르면 창으로 열린다 (결정 69).
// 저장은 고치기 주소(PATCH) 하나 — 자리를 옮길 때 그 자리에 누가 있으면 서버의 409 문구가 그대로.
// 관심군을 머리의 고르기로 두지 않는 이유: 위험도(이 케이스를 보는 상담사의 판단) 옆에 나란히 서면 같은 것의 두 버전처럼 읽힌다 (사용자 피드백 2026-10-26)
function StudentInfo({ studentId, titleId, onSaved, onClose }: {
  studentId: number
  titleId?: string // 창 제목의 id (결정 69 — 창으로 연다)
  onSaved: (saved: StudentDetail) => void // 서버가 돌려준 학생 — 부모가 머리의 이름 · 코드 · 관심군을 바꾼다
  onClose: () => void
}) {
  const [loaded, setLoaded] = useState(false) // 서버에서 학생을 읽어 왔는가
  const [values, setValues] = useState<StudentValues>(emptyStudentValues)
  const [touched, setTouched] = useState(false) // 칸을 하나라도 바꿨는가 — 닫을 때 묻는다 (결정 69)
  useDraft(touched)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    async function load() {
      try {
        setValues(studentValues(await getStudent(studentId)))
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
      onSaved(await updateStudent(studentId, toStudentBody(values)))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  if (!loaded) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  return (
    <form className="note-form student-info" onSubmit={handleSubmit} onChange={() => setTouched(true)}>
      <h3 id={titleId}>학생 정보</h3>
      <StudentFields values={values} onChange={(patch) => setValues((current) => ({ ...current, ...patch }))} />
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
        <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onClose() }} disabled={saving}>취소</button>
      </div>
    </form>
  )
}

export default StudentInfo
