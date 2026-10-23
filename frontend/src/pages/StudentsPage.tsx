import { useEffect, useState } from "react"

import { ApiError, getStudents } from "../api"
import StudentTable from "../components/StudentTable"
import { todayISO } from "../format"
import type { StudentListItem } from "../types"

// 학생 목록 화면: 내 담당 학생을 위험도순으로 — 홈의 담당 학생 표와 같은 칸(4-4), 학생 코드로 찾기
function StudentsPage() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("") // 실패 이유 (없으면 빈 글자)
  const [query, setQuery] = useState("") // 학생 코드 찾기 칸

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

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const wanted = query.trim().toUpperCase()
  const matches = students.filter((one) => one.display_code.toUpperCase().includes(wanted)) // 학생 코드에 찾는 글자가 들어 있는 학생

  return (
    <section className="students">
      <div className="students-head">
        <h2>학생 목록</h2>
        <span className="muted">담당 학생 {students.length}명 · 위험도순</span>
        {students.length > 0 && (
          <input
            type="search"
            className="student-search"
            placeholder="학생 코드로 찾기 (예: 2-A)"
            aria-label="학생 코드로 찾기"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        )}
      </div>
      {students.length === 0 ? (
        <p className="muted">담당 학생이 없습니다.</p>
      ) : matches.length === 0 ? (
        <p className="muted">찾는 학생이 없습니다.</p>
      ) : (
        <StudentTable rows={matches} today={todayISO()} />
      )}
    </section>
  )
}

export default StudentsPage
