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

// 상담일지 한 건 (schemas/note.py의 NoteOut)
export type NoteOut = {
    id: number
    held_at: string     // "2026-07-22T15:00:00" - 한국 시간, 시간대 표시(Z) 없음
    content: string
    next_plan: string | null
}

// 다른 모양 안에 함께 살리는 학생 기본 정보 (schemas/student.py의 StudentBrief)
export type StudentBrief = {
    id: number
    display_code: string
    grade: number | null
}

// GET /api/cases/{id}의 응답 (schemas/case.py의 CaseDetail)
export type CaseDetail = {
    id: number
    status: CaseStatus
    risk_level: RiskLevel
    opened_at: string
    closed_at: string | null    // 아직 종결 안 했으면 null
    summary: string | null
    student: StudentBrief
    notes: NoteOut[]    // 최신순 (서버가 정렬해서 준다)
}

// POST /api/cases/{id}/notes로 보내는 모양 (schemas/note.py의 NoteCreate). 작성자는 서버가 토큰에서 정한다
export type NoteCreate = {
    held_at: string     // "2026-10-19T14:30" - datetime-local 칸의 값 그대로 (Z 없음 = 한국 시간)
    content: string
    next_plan: string | null
}

// GET /api/assessments의 한 줄 (schemas/assessment.py의 AssessmentListItem) — 검사 시작 화면에서 고르는 검사
export type AssessmentListItem = {
    id: string              // 예: "phq_a" — 검사를 시작할 때 이 값을 보낸다
    name: string            // 예: "PHQ-A"
    full_name: string | null
    topic: string | null    // 예: "우울"
    item_count: number      // 문항 수
    minutes: number | null  // 대략 걸리는 시간(분)
    has_crisis_item: boolean    // 위기 문항이 있는가
    builtin: boolean        // 기본 제공 검사인가 (아니면 내가 등록한 검사)
}

// 실시 방식 (schemas/run.py의 RunCreate.mode): A 종이 후 입력 · B 1:1 화면 · C 학급 (DEV_FLOW 결정 5)
export type RunMode = "paper" | "onscreen" | "class"

// POST /api/runs의 응답 (schemas/run.py의 RunOut). 점수 · 위기 여부는 여기 없다 — 상담사용 결과 주소에서만
export type RunOut = {
    id: number
    student_id: number
    assessment_id: string
    mode: RunMode
    started_at: string      // 한국 시간, 서버가 정한다
    finished_at: string | null  // 비어 있으면 아직 제출 전
}

// GET /api/runs/{id}/form의 응답 (schemas/run.py의 RunForm) — 학생 검사 화면용 문항
// 검사 이름 · 점수 구간 · 위기 규칙 · 위기 문항 표시는 서버가 일부러 보내지 않는다
export type RunForm = {
    run_id: number
    instruction: string     // 예: "지난 2주 동안, 다음과 같은 문제들로 인해 얼마나 자주 방해를 받았나요?"
    options: { value: number; label: string }[]  // 모든 문항이 같은 보기 (예: 0 "전혀 없음")
    items: { no: number; text: string }[]
    // 이미 저장한 답 (문항 번호순) — 새로고침 · 뒤로 가기 뒤에 이어서 열려고 (2-5 ②-b). 처음 열면 빈 목록
    answers: { no: number; value: number | null; skipped: boolean; note: string | null }[]
}

// PUT /api/runs/{id}/answers/{no}로 보내는 모양 (schemas/run.py의 AnswerIn)
// | : "이 모양 또는 저 모양" — 고른 보기(value)와 건너뛰기(skipped) 중 하나만 보낸다 (둘 다면 서버가 422)
export type AnswerIn =
    | { value: number; note: string }
    | { skipped: true; note: string }

// PATCH /api/notes/{id}로 보내는 모양 (schemas/note.py의 NoteUpdate). 보낸 칸만 바뀐다
// ?: 는 "안 보내도 됨". next_plan을 ""로 보내면 지워지고, null이면 그대로 둔다
export type NoteUpdate = {
    held_at?: string
    content?: string
    next_plan?: string | null
}
