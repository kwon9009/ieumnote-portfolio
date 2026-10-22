// 서버가 보내는 값(영어) -> 화면에 보일 문구(한국어). 학생 목록 · 케이스 · 검사 결과 화면이 같이 쓴다
// Record<A, B> : A의 모든 값마다 B가 하나씩 - 하나라도 빠지면 TypeScript가 빨간 줄로 알려 준다
import type { AlertLevel, CaseStatus, RiskLevel, RunMode, ScheduleKind } from "./types"

export const RISK_LABEL: Record<RiskLevel, string> = {
    crisis: "위기",
    elevated: "주의",
    watch: "관찰",
    none: "정상",
}

export const STATUS_LABEL: Record<CaseStatus, string> = {
    open: "진행 중",
    monitoring: "모니터링",
    closed: "종결",
}

// 검사 실시 방식 (결정 5) — 결과 화면의 한 줄 설명에 쓴다
export const MODE_LABEL: Record<RunMode, string> = {
    paper: "종이로 실시",
    onscreen: "이 화면에서 직접",
    class: "학급 단위",
}

// 검사 이력 표의 좁은 '방식' 칸에 쓰는 짧은 이름
export const MODE_SHORT_LABEL: Record<RunMode, string> = {
    paper: "종이",
    onscreen: "화면",
    class: "학급",
}

// 위기 알림의 지금 상태 (2-4 ③)
export const ALERT_LEVEL_LABEL: Record<AlertLevel, string> = {
    crisis: "위기",
    check: "확인 권장",
}

// 일정 종류 (models.py ScheduleItem.kind) — 대시보드 '오늘 일정'
export const SCHEDULE_KIND_LABEL: Record<ScheduleKind, string> = {
    counseling: "개인상담",
    guardian: "보호자 상담",
    retest: "재검사",
    class_test: "학급 검사",
    meeting: "연계 회의",
    other: "기타",
}
