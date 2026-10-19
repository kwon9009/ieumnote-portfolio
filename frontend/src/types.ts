// 백엔드 스키마(backend/app/schemas/*.py)와 같은 모양. 백엔드와 화면이 나눠 가진 계약서의 화면 쪽 사본
// 백엔드 스키마를 바꾸면 여기도 같이 바꾼다

// POST /api/auth/login의 응답 (schemas/auth.py의 TokenOut)
export type TokenOut = {
    access_token: string
    token_type: string
}

// GET /api/auth/me의 응답 (schemas/auth.py의 CounselorOut). 비밀번호 같은 민감한 정보는 제외
export type CounselorOut = {
    id: number
    email: string
    name: string
    role: string
}

// 위험도와 케이스 상태: 서버가 보내는 값은 이 중 하나 (backend/app/models.py 주석과 같음)
export type RiskLevel = "crisis" | "elevated" | "watch" | "none"
export type CaseStatus = "open" | "monitoring" | "closed"

// 학생 목록 한 줄에 붙는 '가장 최근 케이스' (schemas/student.py의 CaseSummary)
export type CaseSummary = {
    id: number
    status: CaseStatus
    risk_level: RiskLevel
    opened_at: string   // "2026-05-12T00:00:00" - JSON에는 날짜 타입이 없어서 글자로 온다.
}

// GET /api/students의 한 줄 (schemas/student.py의 StudentListItem)
export type StudentListItem = {
    id: number
    display_code: string
    grade: number | null
    latest_case: CaseSummary | null     // 케이스가 한 번도 없던 학생은 null
}
