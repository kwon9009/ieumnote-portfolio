import { useEffect, useState } from "react"
import { useSearchParams } from "react-router"

import { ApiError, getStudents } from "../api"
import { studentMatches } from "../format"
import type { StudentListItem } from "../types"
import StudentLabel from "./StudentLabel"

// 학생 고르기 (F9-b-③): 학생별 상담기록 · 상담 사실 확인서가 같은 틀 — 내 담당 학생 가운데 찾기 칸으로 고르고, 고른 학생은 주소(?student=)에 남는다.
// 담당 학생 목록은 점수가 실려 열람 기록이 남는다(list_students) — 검사 시작 화면과 같다
const SHOWN = 12

function StudentPick({ onPick }: { onPick: (student: StudentListItem | null) => void }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const [students, setStudents] = useState<StudentListItem[] | null>(null)
  const [query, setQuery] = useState("")
  const [error, setError] = useState("")
  const wanted = Number(searchParams.get("student"))
  const picked = students?.find((one) => one.id === wanted) ?? null

  useEffect(() => {
    let stale = false
    getStudents()
      .then((rows) => { if (!stale) setStudents(rows) })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [])

  useEffect(() => {
    onPick(picked)
  }, [picked, onPick])

  function choose(student: StudentListItem | null) {
    const next = new URLSearchParams(searchParams)
    if (student === null) {
      next.delete("student")
    } else {
      next.set("student", String(student.id))
    }
    setSearchParams(next)
    setQuery("")
  }

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }
  if (picked !== null) {
    return (
      <div className="pick-chosen">
        <span className="pick-name"><StudentLabel student={picked} /></span>
        <button type="button" className="link-button" onClick={() => choose(null)}>변경</button>
      </div>
    )
  }
  // 이름이나 코드를 쳐야 목록이 나온다 (F22-e, 요구 사항 2026-11-13): 검사 시작의 학생 선택과 같은 방식. 처음부터 학생 이름을 늘어놓지 않는다
  const searching = query.trim() !== ""
  const matches = searching ? students.filter((one) => studentMatches(one, query)) : []
  return (
    <div className="pick">
      <input className="pick-search" placeholder="학생 이름이나 코드(2-1-07)" value={query} onChange={(e) => setQuery(e.target.value)} autoFocus />
      {students.length === 0 ? (
        <p className="muted">담당 학생이 없습니다.</p>
      ) : searching && (
        <ul className="pick-list">
          {matches.slice(0, SHOWN).map((one) => (
            <li key={one.id}><button type="button" className="link-button" onClick={() => choose(one)}><StudentLabel student={one} /></button></li>
          ))}
          {matches.length > SHOWN && <li className="muted">학생이 더 있습니다. 이름을 더 적어 주세요</li>}
          {matches.length === 0 && <li className="muted">맞는 학생이 없습니다.</li>}
        </ul>
      )}
    </div>
  )
}

export default StudentPick
