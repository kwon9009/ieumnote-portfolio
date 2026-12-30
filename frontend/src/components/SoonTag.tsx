import { PLANNED, type PlannedKey } from "../labels"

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
