import { CONCERN_CHOICE_LABEL, concernChoice } from "../labels"
import type { ConcernGroup } from "../types"

// 학생정서행동특성검사 결과. 케이스의 위험도와 헷갈리지 않게 검사 이름을 앞에 붙인다
function ConcernTag({
  student,
}: {
  student: { concern_group: ConcernGroup | null; suicide_risk: boolean }
}) {
  const choice = concernChoice(student)
  if (choice === "none") {
    return null
  }
  return (
    <span className="concern-tag" data-concern={choice}>
      정서행동검사 {CONCERN_CHOICE_LABEL[choice]}
    </span>
  )
}

export default ConcernTag
