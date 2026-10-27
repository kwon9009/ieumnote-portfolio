// 서버가 보내는 값(영어) -> 화면에 보일 문구(한국어). 학생 목록 · 케이스 · 검사 결과 화면이 같이 쓴다
// Record<A, B> : A의 모든 값마다 B가 하나씩 - 하나라도 빠지면 TypeScript가 빨간 줄로 알려 준다
import type { AlertLevel, CaseStatus, ConcernGroup, ConsentBy, NoteKind, RiskLevel, RunMode, ScheduleKind } from "./types"

export const RISK_LABEL: Record<RiskLevel, string> = {
    crisis: "위기",
    elevated: "주의",
    watch: "관찰",
    none: "일반",
}

export const STATUS_LABEL: Record<CaseStatus, string> = {
    open: "진행 중",
    monitoring: "모니터링",
    closed: "종결",
}

// 검사 실시 방식 (결정 5) — 결과 화면의 한 줄 설명에 쓴다
export const MODE_LABEL: Record<RunMode, string> = {
    paper: "종이 실시",
    onscreen: "화면 실시",
    class: "학급 실시",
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

// 일지 구분 (models.py SessionNote.kind, 4-10) — 일지 칸의 고르기와 목록의 머리줄
export const NOTE_KIND_LABEL: Record<NoteKind, string> = {
    student: "학생 회기",
    guardian: "보호자 상담",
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

// 학생정서·행동특성검사 관심군 (4-9-d): 두 칸(concern_group · suicide_risk)을 화면에선 네 가지 중 하나로 고른다
export type ConcernChoice = "none" | "general" | "priority" | "suicide"

export function concernChoice(student: { concern_group: ConcernGroup | null; suicide_risk: boolean }): ConcernChoice {
    return student.suicide_risk ? "suicide" : (student.concern_group ?? "none")
}

export const CONCERN_CHOICE_LABEL: Record<ConcernChoice, string> = {
    none: "관심군 아님",
    general: "일반관리군",
    priority: "우선관리군",
    suicide: "우선관리군 · 자살위험",
}

// 표의 작은 뱃지 — 관심군이 아니면 뱃지도 없다
export const CONCERN_BADGE: Record<ConcernChoice, string | null> = {
    none: null,
    general: "일반관리군",
    priority: "우선관리군",
    suicide: "자살위험",
}

// 학생이 꼭 있어야 하는 일정 종류 — 서버도 같은 규칙 (schemas/schedule.py). 일정 추가 칸(학생 필수)과 월간 화면(날짜가 지났는데 '예정'이면 점토색)이 쓴다
export const STUDENT_KINDS: ScheduleKind[] = ["counseling", "guardian", "retest"]

// 상담 동의 (P5-6, 결정 22): '학생 정보' 칸의 고르기 — 확인 전 · 학생 본인 · 보호자(법정대리인)
export type ConsentChoice = "none" | ConsentBy

export const CONSENT_CHOICE_LABEL: Record<ConsentChoice, string> = {
    none: "확인 전",
    student: "학생 본인",
    guardian: "보호자(법정대리인)",
}
