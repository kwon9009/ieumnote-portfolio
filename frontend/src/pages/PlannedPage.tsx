import { PLANNED, PLANNED_STAGE_LABEL } from "../labels"

// 아직 만들지 않은 기능의 목록(labels.ts의 PLANNED)
function PlannedPage() {
  return (
    <section className="planned">
      <h2>준비 중인 기능</h2>
      <ul className="planned-list">
        {PLANNED.map((item) => (
          <li key={item.key} data-planned={item.key}>
            <span className="planned-name">{item.name}</span>
            <span className="planned-line">{item.line}</span>
            <span className="badge-soon" data-stage={item.stage}>
              {PLANNED_STAGE_LABEL[item.stage]}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default PlannedPage
