import { CONCERN_CHOICE_LABEL, concernChoice } from "../labels"
import type { ConcernGroup } from "../types"

// 정서행동특성검사 결과 태그 (4-9-d): 결과가 있을 때만 머리의 코드 옆에 작은 글자로 — 출처를 앞에 붙여 케이스 위험도와 다른 것임을 말한다.
// 고치는 자리는 '학생 정보' 칸(StudentInfo). 관심군이 아니면 아무것도 그리지 않는다
function ConcernTag({ student }: { student: { concern_group: ConcernGroup | null; suicide_risk: boolean } }) {
  const choice = concernChoice(student)
  if (choice === "none") {
    return null
  }
  return <span className="concern-tag" data-concern={choice}>정서행동검사 · {CONCERN_CHOICE_LABEL[choice]}</span>
}

export default ConcernTag
