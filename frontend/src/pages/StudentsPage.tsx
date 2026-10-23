import { useEffect, useState } from "react"
import { Link } from "react-router"

import { ApiError, getStudents } from "../api"
import { dateText, todayISO } from "../format"
import { RISK_LABEL, STATUS_LABEL } from "../labels"
import type { StudentListItem } from "../types"

// 학생 목록 화면: 내 담당 학생을 위험도가 높은 순서로 보여 준다
function StudentsPage() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("") // 실패 이유 (없으면 빈 글자)

  // 화면이 처음 그려진 뒤 한 번: 서버에 목록을 묻는다
  useEffect(() => {
    async function loadStudents() {
      try {
        setStudents(await getStudents())
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    loadStudents()
  }, [])

    // 상태마다 그리는 것이 다르다: 실패 → 불러오는 중 → 성공(비었음 / 있음)
  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }
  if (students.length === 0) {
    return <p className="muted">담당 학생이 없습니다.</p>
  }

    return (
    <section>
      <h2>학생 목록</h2>
      <p className="muted">담당 학생 {students.length}명 · 위험도순</p>
      <table className="student-table">
        <thead>
          <tr>
            <th>학생</th>
            <th>위험도</th>
            <th>상태</th>
            <th>접수일</th>
          </tr>
        </thead>
        <tbody>
          {students.map((student) => (
            <StudentRow key={student.id} student={student} />
          ))}
        </tbody>
      </table>
    </section>
  )
}

// 표의 한 줄. 케이스가 있으면 학생 코드가 케이스 화면으로 가는 링크가 된다.
// 케이스가 없으면 학생 코드는 학생 화면(검사 이력)으로, 옆에서 바로 검사를 시작할 수 있다 — 상담 없이 검사만 하는 학생도 있으므로
function StudentRow({ student }: { student: StudentListItem }) {
  const latest = student.latest_case

  if (latest === null) {
    return (
      <tr>
        <td className="code">
          <Link to={`/students/${student.id}`}>{student.display_code}</Link>
        </td>
        <td colSpan={3} className="muted">
          케이스 없음 · <Link to={`/assess?student=${student.id}`}>검사 시작</Link>
        </td>
      </tr>
    )
  }

  return (
    <tr>
      <td className="code">
        <Link to={`/cases/${latest.id}`}>{student.display_code}</Link>
      </td>
      <td>
        <span className="risk" data-risk={latest.risk_level}>{RISK_LABEL[latest.risk_level]}</span>
      </td>
      <td>{STATUS_LABEL[latest.status]}</td>
      <td>{dateText(latest.opened_at, todayISO())}</td>
    </tr>
  )
}

export default StudentsPage
