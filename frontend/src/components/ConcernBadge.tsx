import { CONCERN_BADGE, concernChoice } from "../labels"
import type { ConcernGroup } from "../types"

function ConcernBadge({ student }: { student: { concern_group: ConcernGroup | null; suicide_risk: boolean } }) {
  const choice = concernChoice(student)
  const label = CONCERN_BADGE[choice]
  return label === null ? null : <span className="badge-concern" data-concern={choice}>{label}</span>
}

export default ConcernBadge
