import { PLANNED, PLANNED_STAGE_LABEL } from "../labels"

// 준비 중인 기능 (F1, 결정 27 — 피드백 ⑧): 아직 없는 기능도 '있다'고 보이게. 머리말 이름 옆 링크로만 온다(메뉴 4개 상한).
// 이름은 화면 제자리의 '준비 중' 뱃지와 같다(labels.PLANNED 한 곳). 한 줄 설명만 — 결정 15
function PlannedPage() {
  return (
    <section className="planned">
      <h2>준비 중인 기능</h2>
      <ul className="planned-list">
        {PLANNED.map((item) => (
          <li key={item.key} data-planned={item.key}>
            <span className="planned-name">{item.name}</span>
            <span className="planned-line">{item.line}</span>
            <span className="badge-soon" data-stage={item.stage}>{PLANNED_STAGE_LABEL[item.stage]}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default PlannedPage
