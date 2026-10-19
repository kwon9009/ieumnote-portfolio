// 서버가 보내는 값(영어) -> 화면에 보일 문구(한국어). 학생 목록과 케이스 화면이 같이 쓴다
// Record<A, B> : A의 모든 값마다 B가 하나씩 - 하나라도 빠지면 TypeScript가 빨간 줄로 알려 준다
import type { CaseStatus, RiskLevel } from "./types"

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
