import { useEffect, useRef, useState, type KeyboardEvent } from "react"

import { studentMatches } from "../format"
import type { StudentStatus } from "../types"
import StudentLabel from "./StudentLabel"

// 양식 안에서 학생 고르기 (F22-f): 학생이 수백 명이면 선택 상자가 수백 줄이 되어 찾기 어렵다.
// 이름이나 코드를 쳐야 목록이 나온다(검사 시작과 서류의 학생 고르기와 같은 방식, 결정 105).
// 고르지 않고 저장을 누르면 브라우저가 이 칸에서 알린다(setCustomValidity). 찾은 학생이 하나뿐일 때 Enter를 누르면 그 학생을 고른다
type Brief = { id: number; name: string; display_code: string; status?: StudentStatus } // status: 지난 학생이면 이름 줄 뒤에 '전출' 같은 글자 (F25-m)
const SHOWN = 8

function StudentSearch({ students, value, onChange, focus = false }: {
  students: Brief[]
  value: string // 고른 학생의 id(글자). 안 골랐으면 빈 글자
  onChange: (id: string) => void
  focus?: boolean // 찾기 칸이 나타날 때 초점을 둔다 (F25-g): 외부 검사 결과 화면에서 저장한 뒤 바로 다음 학생을 치게
}) {
  const [query, setQuery] = useState("")
  const box = useRef<HTMLInputElement>(null)
  const picked = students.find((one) => String(one.id) === value) ?? null

  useEffect(() => {
    box.current?.setCustomValidity(picked === null ? "학생을 골라 주세요." : "")
  }, [picked])

  if (picked !== null) {
    return (
      <div className="student-finder">
        <span className="student-finder-label">학생</span>
        <span className="pick-chosen">
          <b className="pick-name"><StudentLabel student={picked} /></b>
          <button type="button" className="link-button" onClick={() => { onChange(""); setQuery("") }}>변경</button>
        </span>
      </div>
    )
  }

  const searching = query.trim() !== ""
  const matches = searching ? students.filter((one) => studentMatches(one, query)) : []

  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      event.preventDefault() // 양식이 저장되지 않게. 하나만 남았으면 그 학생을 고른다
      if (matches.length === 1) {
        onChange(String(matches[0].id))
      }
    }
  }

  return (
    <div className="student-finder">
      <label>
        학생
        <input ref={box} className="pick-search schedule-student" placeholder="이름이나 코드(2-1-07)" value={query} autoComplete="off" autoFocus={focus} onChange={(e) => setQuery(e.target.value)} onKeyDown={onKey} />
      </label>
      {searching && (
        <ul className="pick-list">
          {matches.slice(0, SHOWN).map((one) => (
            <li key={one.id}><button type="button" className="link-button" onClick={() => onChange(String(one.id))}><StudentLabel student={one} /></button></li>
          ))}
          {matches.length > SHOWN && <li className="muted">학생이 더 있습니다. 이름을 더 적어 주세요</li>}
          {matches.length === 0 && <li className="muted">맞는 학생이 없습니다.</li>}
        </ul>
      )}
    </div>
  )
}

export default StudentSearch
