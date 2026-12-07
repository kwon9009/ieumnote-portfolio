import type { RiskLevel, ScheduleKind, ScheduleRelation } from "../types"

// 그림 한 곳 (F4-4, 피드백 ⑨): 늘 글자와 같이 쓰므로 낭독기에는 숨긴다(aria-hidden). 색 범례는 두지 않는다(결정 20) — 그림은 글자 옆에서 익힌다

// 일정 종류 그림 (F4-4 사용자 리뷰: 선 그림 대신 화면 글꼴의 컬러 이모지 — 받아 올 그림 파일이 없다).
// 종류마다 이모지는 index.css의 .kind-emoji[data-kind] 한 곳에서 CSS로 그린다(::before) — 줄의 글자 내용엔 들어가지 않아 복사한 글 · 글로 찾는 도구가 그대로.
// 모르는 종류(기타)는 같은 폭의 빈자리 — 줄의 글자가 들쭉날쭉하지 않게
export function KindIcon({ kind, relation, test }: { kind: ScheduleKind; relation?: ScheduleRelation | null; test?: boolean }) {
  // 유형 4 + 관계 (결정 64): 내담자별은 관계로(학생 본인 · 보호자 · 교사), 검사가 붙은 일정과 프로그램 · 행정 업무는 검사지 — 모양은 index.css 한 곳
  return <span className="kind-emoji" data-kind={kind} data-relation={kind === "student" ? relation ?? "student" : undefined} data-test={test ? "true" : undefined} aria-hidden="true" />
}

// 홈 메모 줄의 삭제 버튼에 그리는 휴지통 그림 (F25-a, 결정 139): 글자 '지우기' 대신 이 그림만 둔다(버튼에 class="trash-only").
// 버튼의 이름은 aria-label이 말하고, 마우스를 올리면 title의 '삭제'가 뜬다. 다른 화면의 '삭제' 버튼은 글자 그대로다.
// 그림은 index.css의 .trash-icon 한 곳에서 CSS로 그린다(일정 종류 그림과 같다). 소스에는 이모지를 두지 않는다
export function TrashIcon() {
  return <span className="trash-icon" aria-hidden="true" />
}

// 위험도 게이지: 4칸 막대 중 위기 4 · 주의 3 · 관찰 2 · 일반 1칸이 선다(높이도 칸마다 커진다). 빈 칸은 바닥 눈금 — 색이 아니라 모양으로도 읽힌다
const GAUGE_BARS: Record<RiskLevel, number> = { crisis: 4, elevated: 3, watch: 2, none: 1 }
const BAR_HEIGHTS = [5, 8, 11, 14]

export function RiskGauge({ level }: { level: RiskLevel }) {
  const filled = GAUGE_BARS[level]
  return (
    <svg className="risk-gauge" data-bars={filled} viewBox="0 0 26 14" aria-hidden="true">
      {BAR_HEIGHTS.map((full, i) => {
        const height = i < filled ? full : 2
        return <rect key={full} x={i * 7} y={14 - height} width="5" height={height} rx="1" />
      })}
    </svg>
  )
}
