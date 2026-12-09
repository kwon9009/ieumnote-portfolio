import { useId, useState } from "react"

import type { AssessmentChoice as Choice } from "../types"

// 검사 고르기 (F25-h, 결정 147): 검사 시작과 학급 실시의 '2. 검사' 목록. 주제마다 묶어 보이고, 검사가 많아지면 찾기 칸이 생긴다.
// 따른 문서:
// - W3C WAI의 양식 안내(Grouping Controls): 라디오 버튼은 fieldset과 legend로 묶고('2. 검사'가 그 묶음이다), 그 안의 작은 묶음은 role="group"과 aria-labelledby로 이름을 붙인다
// - IBM Carbon dropdown: 긴 목록은 걸러서 좁힌다("Use filtering to narrow down a long list of options to find the option you want to select.")
// 고른 검사는 찾는 글과 맞지 않아도 목록에 남는다(무엇을 골랐는지 보이게). 한 줄의 꼴은 types.ts의 AssessmentChoice

// 묶음의 순서. 기본 제공 검사의 주제를 앞에 두고, 그 밖의 주제는 가나다순, 주제 없는 검사('기타')와 그림검사는 맨 끝이다
const FIRST_GROUPS = ["우울", "불안", "외상", "자살 위험"]
const LAST_GROUPS = ["기타", "그림검사"]
// 고를 것이 이만큼 되면 찾기 칸을 보인다. 기본 제공 여섯과 그림검사 둘뿐일 때는 한눈에 보이므로 두지 않는다
const SEARCH_FROM = 10

function rank(group: string): [number, string] {
  const first = FIRST_GROUPS.indexOf(group), last = LAST_GROUPS.indexOf(group)
  return first >= 0 ? [first, ""] : last >= 0 ? [1000 + last, ""] : [500, group]
}

function AssessmentChoices({ choices, value, onChange, name = "assessment" }: {
  choices: Choice[]
  value: string // 고른 것의 id. 아직 없으면 ""
  onChange: (id: string) => void
  name?: string
}) {
  const [query, setQuery] = useState("")
  const base = useId()
  const wanted = query.trim().toLowerCase()
  const matches = (one: Choice) => `${one.name} ${one.group} ${one.words ?? ""}`.toLowerCase().includes(wanted)
  const shown = wanted === "" ? choices : choices.filter((one) => one.id === value || matches(one))
  // 묶음마다 모은다. 묶음 안의 순서는 받은 순서 그대로다(서버가 기본 제공 검사를 먼저, 이름순으로 준다)
  const groups = new Map<string, Choice[]>()
  for (const one of shown) {
    groups.set(one.group, [...(groups.get(one.group) ?? []), one])
  }
  const ordered = [...groups.entries()].sort(([a], [b]) => {
    const [ra, ta] = rank(a), [rb, tb] = rank(b)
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
          <p className="choice-group-title" id={`${base}-${index}`}>{group}</p>
          {items.map((one) => (
            <label key={one.id} className="choice" data-selected={one.id === value}>
              <input type="radio" name={name} value={one.id} checked={one.id === value} onChange={() => onChange(one.id)} />
              <span className="choice-name">{one.name}</span>
              <span className="choice-meta">
                {one.meta}
                {/* 표시는 설명 글 끝에 붙어 같이 흐른다 (F22-f): 좁은 칸에서 표시만 따로 한 줄을 쓰지 않게 */}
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
