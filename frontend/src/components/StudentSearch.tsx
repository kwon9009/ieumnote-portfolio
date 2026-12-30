import { useEffect, useRef, useState, type KeyboardEvent } from "react"

import { studentMatches } from "../format"
import type { StudentStatus } from "../types"
import StudentLabel from "./StudentLabel"

type Brief = { id: number; name: string; display_code: string; status?: StudentStatus }
const SHOWN = 8

// 양식 안에서 학생을 찾아 고른다. 고르지 않고 저장하면 브라우저가 이 칸에서 알린다(setCustomValidity)
// 재학이 아니면 이름 뒤에 학적을 붙인다
function StudentSearch({
  students,
  value,
  onChange,
  focus = false,
}: {
  students: Brief[]
  value: string // 고른 학생의 id. 없으면 빈 문자열
  onChange: (id: string) => void
  focus?: boolean // 칸이 나타날 때 초점을 둔다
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
          <b className="pick-name">
            <StudentLabel student={picked} />
          </b>
          <button
            type="button"
            className="link-button"
            onClick={() => {
              onChange("")
              setQuery("")
            }}
          >
            변경
          </button>
        </span>
      </div>
    )
  }

  const searching = query.trim() !== ""
  const matches = searching ? students.filter((one) => studentMatches(one, query)) : []

  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      event.preventDefault() // Enter로 양식이 저장되지 않게 한다. 찾은 학생이 하나면 그 학생을 고른다
      if (matches.length === 1) {
        onChange(String(matches[0].id))
      }
    }
  }

  return (
    <div className="student-finder">
      <label>
        학생
        <input
          ref={box}
          className="pick-search schedule-student"
          placeholder="이름이나 코드(2-1-07)"
          value={query}
          autoComplete="off"
          autoFocus={focus}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKey}
        />
      </label>
      {searching && (
        <ul className="pick-list">
          {matches.slice(0, SHOWN).map((one) => (
            <li key={one.id}>
              <button
                type="button"
                className="link-button"
                onClick={() => onChange(String(one.id))}
              >
                <StudentLabel student={one} />
              </button>
            </li>
          ))}
          {matches.length > SHOWN && (
            <li className="muted">학생이 더 있습니다. 이름을 더 적어 주세요</li>
          )}
          {matches.length === 0 && <li className="muted">맞는 학생이 없습니다.</li>}
        </ul>
      )}
    </div>
  )
}

export default StudentSearch
