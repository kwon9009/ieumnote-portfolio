import type { ScheduleKind, ScheduleRelation } from "../types"

// 글자 옆에 붙는 그림. 스크린 리더에는 숨긴다

// 일정 종류. 이모지는 index.css의 .kind-emoji에서 그린다
export function KindIcon({
  kind,
  relation,
  test,
}: {
  kind: ScheduleKind
  relation?: ScheduleRelation | null
  test?: boolean
}) {
  return (
    <span
      className="kind-emoji"
      data-kind={kind}
      data-relation={kind === "student" ? (relation ?? "student") : undefined}
      data-test={test ? "true" : undefined}
      aria-hidden="true"
    />
  )
}

// 휴지통. 버튼 이름은 aria-label로 적는다
export function TrashIcon() {
  return <span className="trash-icon" aria-hidden="true" />
}
