import { useEffect, useState } from "react"
import { Link } from "react-router"

import { ApiError, getRoster, getStudents } from "../api"
import StudentTable from "../components/StudentTable"
import { studentLabel, studentMatches, todayISO } from "../format"
import type { RosterItem, StudentListItem } from "../types"

// 학생 목록 화면: 내 담당 학생을 위험도순으로(홈의 표와 같은 칸, 4-4) + 담당 없는 학생 + 전교생 찾기 + 학생 등록 (4-9-c)
// 담당 학생 = 내가 접수 · 검사 · 일정을 시작한 학생(결정 17). 담당 없는 학생(등록만 한 학생)은 표 아래에 늘 보인다 —
// 열어서 접수하거나 검사를 시작하면 내 학생이 된다. 다른 선생님의 학생은 찾을 때만, 이름만 보인다(열리지 않는다). (사용자 피드백 2026-10-26)
function StudentsPage() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // 내 담당. null = 아직 불러오는 중
  const [roster, setRoster] = useState<RosterItem[] | null>([]) // 올해 전교생 — 담당과 무관, 점수 없음. null = 못 불러옴(담당 표는 그대로 보인다)
  const [error, setError] = useState("") // 실패 이유 (없으면 빈 글자)
  const [query, setQuery] = useState("") // 이름 · 학년-반 찾기 칸

  // 화면이 처음 그려진 뒤 한 번: 내 담당과 전교생 명단을 같이 묻는다
  useEffect(() => {
    async function load() {
      try {
        const [mine, everyone] = await Promise.all([getStudents(), getRoster().catch(() => null)]) // 전교생은 못 받아도 담당 표는 보인다
        setStudents(mine)
        setRoster(everyone)
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [])

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const wanted = query.trim()
  const matches = students.filter((one) => studentMatches(one, wanted))
  const mineIds = new Set(students.map((one) => one.id))
  const everyone = roster ?? []
  // 표 아래 목록: 담당 없는 학생은 늘(등록한 학생이 바로 보이게), 다른 선생님의 학생은 찾을 때만
  const others = everyone.filter((one) => !mineIds.has(one.id) && studentMatches(one, wanted) && (wanted !== "" || one.counselor_name === null))

  return (
    <section className="students">
      <div className="students-head">
        <h2>학생 목록</h2>
        <span className="muted">담당 학생 {students.length}명 · 위험도순{roster !== null && ` · 전교생 ${roster.length}명`}</span>
        <Link className="students-register" to="/students/new">학생 등록</Link>
        {(students.length > 0 || everyone.length > 0) && (
          <input
            type="search"
            className="student-search"
            placeholder="이름 · 학년-반으로 찾기"
            aria-label="이름 · 학년-반으로 찾기"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        )}
      </div>
      {roster === null && <p className="form-error">전교생 명단을 불러오지 못했습니다.</p>}
      {students.length === 0 && wanted === "" && (
        <p className="muted">담당 학생이 없습니다. {others.length > 0 ? "아래 학생을 열어 접수하면 담당이 됩니다." : "학생 등록으로 명단을 넣어 주세요."}</p>
      )}
      {wanted !== "" && matches.length === 0 && others.length === 0 ? (
        <p className="muted">찾는 학생이 없습니다.</p>
      ) : (
        <>
          {matches.length > 0 && <StudentTable rows={matches} today={todayISO()} />}
          {others.length > 0 && (
            <div className="roster">
              <ul className="roster-list">
                {others.map((one) => (
                  <li key={one.id}>
                    {one.counselor_name === null
                      ? <><Link to={`/students/${one.id}`}>{studentLabel(one)}</Link><span className="muted"> · 담당 없음</span></> // 열어서 접수 · 검사를 시작하면 내 학생
                      : <><span className="roster-other">{studentLabel(one)}</span><span className="muted"> · {one.counselor_name} 선생님</span></>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  )
}

export default StudentsPage
