import { useId, useState } from "react"

import type { AssessmentChoice as Choice } from "../types"

// 기본 제공 검사의 주제를 앞에 두고 나머지는 가나다순. 주제가 없는 검사와 그림검사는 맨 뒤
const FIRST_GROUPS = ["우울", "불안", "외상", "자살 위험"]
const LAST_GROUPS = ["기타", "그림검사"]
// 검사가 이보다 적으면 찾기 칸을 보여 주지 않는다
const SEARCH_FROM = 10

function rank(group: string): [number, string] {
  const first = FIRST_GROUPS.indexOf(group)
  const last = LAST_GROUPS.indexOf(group)
  return first >= 0 ? [first, ""] : last >= 0 ? [1000 + last, ""] : [500, group]
}

// 검사 시작과 학급 검사에서 검사를 고르는 목록. 주제별로 묶고, 검사가 많아지면 찾기 칸을 보여 준다
// 고른 검사는 검색어와 맞지 않아도 목록에 남긴다
function AssessmentChoices({
  choices,
  value,
  onChange,
  name = "assessment",
}: {
  choices: Choice[]
  value: string // 고른 검사의 id. 없으면 빈 문자열
  onChange: (id: string) => void
  name?: string
}) {
  const [query, setQuery] = useState("")
  const base = useId()
  const wanted = query.trim().toLowerCase()
  const matches = (one: Choice) =>
    `${one.name} ${one.group} ${one.words ?? ""}`.toLowerCase().includes(wanted)
  const shown = wanted === "" ? choices : choices.filter((one) => one.id === value || matches(one))
  // 묶음 안에서는 서버가 준 순서(기본 제공 검사 먼저, 이름순)를 따른다
  const groups = new Map<string, Choice[]>()
  for (const one of shown) {
    groups.set(one.group, [...(groups.get(one.group) ?? []), one])
  }
  const ordered = [...groups.entries()].sort(([a], [b]) => {
    const [ra, ta] = rank(a)
    const [rb, tb] = rank(b)
    return ra - rb || ta.localeCompare(tb, "ko")
  })

  return (
    <>
      {choices.length >= SEARCH_FROM && (
        <input
          type="search"
          className="student-search choice-search"
          placeholder="검사 이름 또는 주제 검색"
          aria-label="검사 이름 또는 주제 검색"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      )}
      {wanted !== "" && !choices.some(matches) && <p className="muted">찾는 검사가 없습니다.</p>}
      {ordered.map(([group, items], index) => (
        <div key={group} className="choice-group" role="group" aria-labelledby={`${base}-${index}`}>
          <p className="choice-group-title" id={`${base}-${index}`}>
            {group}
          </p>
          {items.map((one) => (
            <label key={one.id} className="choice" data-selected={one.id === value}>
              <input
                type="radio"
                name={name}
                value={one.id}
                checked={one.id === value}
                onChange={() => onChange(one.id)}
              />
              <span className="choice-name">{one.name}</span>
              <span className="choice-meta">
                {one.meta}
                {one.crisis && <span className="badge-crisis">위기 문항 포함</span>}
              </span>
            </label>
          ))}
        </div>
      ))}
    </>
  )
}

export default AssessmentChoices
