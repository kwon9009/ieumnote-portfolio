import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router"

import { ApiError, getStudentRuns } from "../api"
import { RunTable } from "../components/RunHistory"
import type { StudentRuns } from "../types"

// 학생 화면 — 케이스 없는 학생의 검사 이력 (상담 없이 검사만 하는 학생, 2-5 ①-b)
// 케이스가 있는 학생은 케이스 화면에 같은 표가 있다. 학생 목록에서 케이스 없는 학생의 코드를 누르면 여기로 온다
function StudentPage() {
  const { studentId = "" } = useParams() // 주소 /students/:studentId의 값 (글자)
  const navigate = useNavigate()
  const location = useLocation()
  const [data, setData] = useState<StudentRuns | null>(null) // null = 아직 불러오는 중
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

  return (
    <section className="case">
      <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>
      <div className="case-head">
        <h2>{data.student.display_code}</h2>
        {data.student.grade !== null && <span className="muted">{data.student.grade}학년</span>}
        <Link className="start-assessment" to={`/assess?student=${data.student.id}`}>검사 시작</Link>
      </div>
      <RunTable runs={data.runs} />
    </section>
  )
}

export default StudentPage
