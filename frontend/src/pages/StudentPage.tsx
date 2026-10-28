import { useEffect, useState } from "react"
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router"

import { ApiError, getStudentRuns } from "../api"
import ConcernTag from "../components/ConcernTag"
import ConsentTag from "../components/ConsentTag"
import IntakeForm from "../components/IntakeForm"
import { RunTable } from "../components/RunHistory"
import StudentInfo from "../components/StudentInfo"
import type { StudentRuns } from "../types"

// 학생 화면 — 케이스가 한 번도 없던 학생: 검사 이력(상담 없이 검사만 하는 학생, 2-5 ①-b) + 접수 (4-5)
// 케이스가 있는 학생은 케이스 화면이 같은 표를 보여 주므로 그리로 보낸다 (학생 목록의 코드 링크와 같은 규칙; 종결한 케이스면 그 화면의 '다시 접수'로)
function StudentPage() {
  const { studentId = "" } = useParams() // 주소 /students/:studentId의 값 (글자)
  const navigate = useNavigate()
  const location = useLocation()
  const [data, setData] = useState<StudentRuns | null>(null) // null = 아직 불러오는 중
  const [editingStudent, setEditingStudent] = useState(false) // '학생 정보' 칸이 열려 있는가 (4-9-d)
  const [error, setError] = useState("")

  useEffect(() => {
    async function load() {
      try {
        setData(await getStudentRuns(studentId)) // 학생 기본 정보와 검사 이력이 한 번에 온다
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId])

  // 돌아가기: 들어온 곳으로(홈 · 학생 목록 · 결과 화면). 주소를 직접 쳐서 연 첫 페이지면 학생 목록으로 — 다른 화면의 '← 돌아가기'와 같은 규칙
  function goBack() {
    if (location.key === "default") {
      navigate("/students")
    } else {
      navigate(-1)
    }
  }

  if (error) {
    return (
      <section>
        <p className="form-error">{error}</p>
        <Link to="/students">← 학생 목록으로</Link>
      </section>
    )
  }
  if (data === null) {
    return <p className="muted">불러오는 중…</p>
  }
  if (data.student.case_id !== null) {
    return <Navigate to={`/cases/${data.student.case_id}${location.search}`} replace /> // replace : 뒤로 가기로 이 화면에 돌아오지 않게. 홈 일정의 ?schedule=&at= 는 그대로 넘긴다 (4-7)
  }

  return (
    <section className="case">
      <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>
      <div className="case-head">
        <h2>{data.student.name}</h2>
        <span className="muted student-seat">{data.student.display_code}</span>
        <ConcernTag student={data.student} />
        <ConsentTag student={data.student} />
        <button type="button" className="line-button student-info-button" aria-expanded={editingStudent} onClick={() => setEditingStudent((open) => !open)}>학생 정보</button>
        <Link className="fill-button start-assessment" to={`/assess?student=${data.student.id}`}>검사 시작</Link>
      </div>
      {editingStudent && (
        <StudentInfo
          studentId={data.student.id}
          onSaved={(saved) => { setData((current) => (current === null ? current : { ...current, student: { ...current.student, ...saved } })); setEditingStudent(false) }}
          onClose={() => setEditingStudent(false)}
        />
      )}
      {/* 접수: 상담을 시작하는 학생은 케이스를 연다 — 그때부터 상담일지 · 위험도가 케이스에 붙는다.
          접수한 뒤의 학생 화면은 거쳐 가는 단계라 방문 기록에서 치운다(replace) — 케이스 화면의 '← 돌아가기'가 들어온 곳(학생 목록 · 홈)으로 가게.
          주소를 직접 쳐서 연 첫 페이지면 그대로 둔다 (검사 시작 화면과 같은 규칙) */}
      <IntakeForm
        studentId={studentId}
        title="접수"
        onOpened={(caseId) => navigate(`/cases/${caseId}${location.search}`, { replace: location.key !== "default" })} // 홈 일정의 ?schedule=&at= 는 새 케이스로 따라간다 (4-7)
      />
      <RunTable runs={data.runs} />
    </section>
  )
}

export default StudentPage
