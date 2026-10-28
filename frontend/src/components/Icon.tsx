import type { ReactNode } from "react"

import type { RiskLevel, ScheduleKind } from "../types"

// 아이콘 한 벌 (F4-4, 피드백 ⑨): 단색 SVG — 색은 부모 글자색(currentColor), 크기는 글자 크기(em). 늘 글자와 같이 쓰므로 낭독기에는 숨긴다(aria-hidden).
// 모양은 검사 모드 자물쇠(AssessTakePage)와 같은 꼴: viewBox 20, 선 1.6, 둥근 끝. 색 범례는 두지 않는다(결정 20) — 그림은 글자 옆에서 익힌다
type IconName = "person" | "guardian" | "sheet" | "meeting" | "late"

const SHAPES: Record<IconName, ReactNode> = {
  person: <><circle cx="10" cy="6.5" r="3" /><path d="M4 17.5 c0-3.4 2.7-5.6 6-5.6 s6 2.2 6 5.6" /></>, // 개인상담: 한 사람
  guardian: <><circle cx="7.5" cy="6" r="2.7" /><path d="M2.5 17.5 c0-3.2 2.2-5.4 5-5.4 s5 2.2 5 5.4" /><circle cx="15" cy="10.5" r="1.9" /><path d="M12.4 17.5 c0-2.1 1.2-3.4 2.6-3.4 s2.6 1.3 2.6 3.4" /></>, // 보호자 상담: 어른 + 아이
  sheet: <><path d="M5.5 2.5 h6.5 l3 3 v12 h-9.5 z" /><path d="M8 9 h5 M8 12 h5 M8 15 h3" /></>, // 재검사 · 학급 검사: 검사지
  meeting: <><circle cx="4.5" cy="7" r="1.9" /><circle cx="10" cy="5.5" r="1.9" /><circle cx="15.5" cy="7" r="1.9" /><path d="M2.5 12.5 h15 M5 12.5 v5 M15 12.5 v5" /></>, // 연계 회의: 탁자에 둘러앉은 셋
  late: <><path d="M10 3.5 v9" /><circle cx="10" cy="16" r="1.2" fill="currentColor" stroke="none" /></>, // 지난 일정(아직 예정): '!'
}

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" data-icon={name} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {SHAPES[name]}
    </svg>
  )
}

// 일정 종류 → 그림. 재검사와 학급 검사는 같은 검사지(앞의 학생 · 제목 글자로 갈린다), 기타는 그림 없이 같은 자리만 — 줄의 글자가 들쭉날쭉하지 않게
const KIND_ICON: Record<ScheduleKind, IconName | null> = {
  counseling: "person",
  guardian: "guardian",
  retest: "sheet",
  class_test: "sheet",
  meeting: "meeting",
  other: null,
}

export function KindIcon({ kind }: { kind: ScheduleKind }) {
  const name = KIND_ICON[kind] ?? null // 서버의 종류는 문자열 — 모르는 값도 빈자리로
  return name ? <Icon name={name} /> : <span className="icon-slot" aria-hidden="true" />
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
