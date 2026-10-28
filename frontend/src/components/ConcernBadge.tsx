import { CONCERN_BADGE, concernChoice } from "../labels"
import type { ConcernGroup } from "../types"

// 정서행동특성검사 관심군 작은 뱃지 (4-9-d) — 담당 학생 표의 학생 칸과 학생 목록의 '담당 없음' 줄(F4-2-b)이 같이 쓴다. 관심군이 아니면 그리지 않는다
function ConcernBadge({ student }: { student: { concern_group: ConcernGroup | null; suicide_risk: boolean } }) {
  const choice = concernChoice(student)
  const label = CONCERN_BADGE[choice]
  return label === null ? null : <span className="badge-concern" data-concern={choice}>{label}</span>
}

export default ConcernBadge
