import { PLANNED, type PlannedKey } from "../labels"

// 준비 중 표시 (F1, 결정 27 — 피드백 ⑧): 그 기능이 들어갈 자리에 이름 + '준비 중'. 누를 수 없다(막다른 클릭 없음) — 전체 목록은 머리말 '준비 중인 기능'
function SoonTag({ name }: { name: PlannedKey }) {
  const planned = PLANNED.find((item) => item.key === name)
  return (
    <span className="soon-item" data-planned={name}>
      {planned?.name}
      <span className="badge-soon">준비 중</span>
    </span>
  )
}

export default SoonTag
