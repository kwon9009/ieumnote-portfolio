export const CASE_SHEET_TITLE = "상담 및 검사 기록"

// 서버가 보내는 값을 화면 문구로 바꾸는 표
import type { AgencyKind, AlertLevel, CaseStatus, ConcernGroup, ConsentBy, Formulation, LicenseSource, NoteKind, NoteMethod, RiskLevel, RunMode, ScheduleKind, ScheduleRelation, Speaker, StudentStatus, TranscriptStatus } from "./types"

export const AGENCY_KIND_LABEL: Record<AgencyKind, string> = {
    wee_center: "Wee센터",
    mental_health: "정신건강복지센터",
    youth_center: "청소년상담복지센터",
    hospital: "병원, 의원",
    protection: "경찰, 아동보호기관",
    other: "기타",
}

// 자주 쓰는 관계만 제안하고, 직접 적을 수도 있다
export const GUARDIAN_RELATIONS = ["어머니", "아버지", "조모", "조부", "이모", "고모", "삼촌", "외삼촌", "형제", "자매", "보호자"]

export const RISK_LABEL: Record<RiskLevel, string> = {
    crisis: "위기",
    elevated: "주의",
    watch: "관찰",
    none: "일반",
}

export const STATUS_LABEL: Record<CaseStatus, string> = {
    open: "상담 진행중", // 모니터링은 이전 데이터에만 있는 값이라 진행중으로 보여 준다
    monitoring: "상담 진행중",
    closed: "종결",
}

export const GENDER_LABEL = { M: "남", F: "여" } as const

// 학적 상태. 용어와 순서는 「학교생활기록 작성 및 관리지침」 별표 7을 따른다
export const STUDENT_STATUS_LABEL: Record<StudentStatus, string> = {
    enrolled: "재학",
    transferred: "전출",
    on_leave: "휴학",
    exempted: "면제",
    deferred: "유예",
    removed: "제적",
    withdrawn: "자퇴",
    expelled: "퇴학",
    graduated: "졸업",
}

export function isPast(student: { status?: StudentStatus }): boolean {
    return student.status !== undefined && student.status !== "enrolled"
}

export const FORMULATION_FIELDS: [keyof Formulation, string][] = [
    ["personal", "인적사항"], ["route", "상담 신청경위"], ["presenting", "주 호소 문제"], ["prior", "이전 상담 경험"], ["family", "가족관계"],
    ["impression", "인상 및 행동특성"], ["tests", "심리검사 주요해석"], ["strengths", "내담자 강점 및 자원"], ["goals", "상담목표와 전략"],
]

// 빈칸에 흐리게 보이는 예시
export const FORMULATION_EXAMPLE: Record<keyof Formulation, string> = {
    personal: "예: 2학년 남학생, 담임 의뢰",
    route: "예: 담임이 수업 중 엎드려 자는 날이 잦다며 의뢰",
    presenting: "예: 밤에 잠이 안 오고 아침에 일어나기 힘듦. 친구와 멀어졌다고 느낌",
    prior: "예: 없음. 또는 작년 Wee센터 3회",
    family: "예: 부모, 여동생과 함께 삶. 아버지는 주말에만 집에 옴",
    impression: "예: 말수가 적고 시선을 피하지만 질문에는 성실히 답함",
    tests: "예: PHQ-A 14점 중간 수준, 9번 문항 0점",
    strengths: "예: 그림을 좋아하고 미술 선생님과 가까움",
    goals: "예: 수면 습관 회복. 주 1회 6회기, 보호자 면담 1회",
}

export const MODE_LABEL: Record<RunMode, string> = {
    paper: "종이 실시",
    onscreen: "화면 실시",
    class: "학급 실시",
}

export const MODE_SHORT_LABEL: Record<RunMode, string> = {
    paper: "종이",
    onscreen: "화면",
    class: "학급",
}

// 위험도의 "위기"와 헷갈리지 않게 "위기 응답"으로 적는다
export const ALERT_LEVEL_LABEL: Record<AlertLevel, string> = {
    crisis: "위기 응답",
    check: "확인 권장",
}

export const NOTE_KIND_LABEL: Record<NoteKind, string> = {
    student: "학생 본인",
    guardian: "보호자",
    teacher: "교사",
    other: "기타",
}

export const NOTE_HEAD_LABEL: Record<NoteKind, string> = {
    student: "학생 회기",
    guardian: "보호자 상담",
    teacher: "교원 자문",
    other: "기타 기록",
}

// Wee 가이드 서식 4의 칸에 적는 말. 서버의 services/exports.py와 같아야 한다
export const FORM4_TARGET: Record<NoteKind, string> = { student: "본인", guardian: "보호자", teacher: "담임교사", other: "기타" }
export const FORM4_METHOD: Record<NoteMethod, string> = { in_person: "대면", phone: "비대면(전화)", online: "비대면(온라인)" }

export function autoLine(group: string, neisType: string): string {
    return ["개인상담", "집단상담", "교원 자문", "프로그램 운영"].includes(group) ? `${neisType} 관련 ${group}` : `${group} - ${neisType}`
}

// 화면 문구. 나이스에 올리는 값은 data/neis_types.json에 있다
export const NOTE_METHOD_LABEL: Record<NoteMethod, string> = {
    in_person: "대면",
    phone: "전화",
    online: "온라인",
}

export const SCHEDULE_KIND_LABEL: Record<ScheduleKind, string> = {
    student: "상담",
    program: "프로그램", // 학급 검사, 집단 프로그램
    admin: "행정 업무", // 나이스에 올리는 일정
    other: "기타", // 나이스에 올리지 않는 일정
}

export const RELATION_LABEL: Record<ScheduleRelation, string> = {
    student: "개인상담",
    guardian: "보호자 상담",
    teacher: "교사 자문",
    other: "기타 상담",
}

export function scheduleKindLabel(item: { kind: ScheduleKind; relation: ScheduleRelation | null }): string {
    return item.kind === "student" ? RELATION_LABEL[item.relation ?? "student"] : SCHEDULE_KIND_LABEL[item.kind] ?? item.kind
}

// 완료할 때 나이스에 올릴 내용을 함께 적는 유형
export const NEIS_SCHEDULE_KINDS: ScheduleKind[] = ["program", "admin"]

// 서버의 두 칸(concern_group, suicide_risk)을 화면에서는 하나로 고른다
export type ConcernChoice = "none" | "general" | "priority" | "suicide"

export function concernChoice(student: { concern_group: ConcernGroup | null; suicide_risk: boolean }): ConcernChoice {
    return student.suicide_risk ? "suicide" : (student.concern_group ?? "none")
}

export const CONCERN_CHOICE_LABEL: Record<ConcernChoice, string> = {
    none: "관심군 아님",
    general: "일반관리군",
    priority: "우선관리군",
    suicide: "우선관리군(자살위험)",
}

export const CONCERN_BADGE: Record<ConcernChoice, string | null> = {
    none: null,
    general: "일반관리군",
    priority: "우선관리군",
    suicide: "자살위험",
}

// 학생을 골라야 하는 유형. 서버의 schemas/schedule.py와 같은 규칙
export const STUDENT_KINDS: ScheduleKind[] = ["student"]

export type ConsentChoice = "none" | ConsentBy

export const CONSENT_CHOICE_LABEL: Record<ConsentChoice, string> = {
    none: "확인 전",
    student: "학생 본인",
    guardian: "보호자(법정대리인)",
}

// 준비 중인 기능의 이름. soon: 준비 중, next: 다음 단계
export type PlannedKey = "import_ai" | "test_consult" | "crisis_text"
export type PlannedStage = "soon" | "next"

export const PLANNED: { key: PlannedKey; name: string; line: string; stage: PlannedStage }[] = [
    { key: "test_consult", name: "검사 자문", line: "어떤 검사를 쓸지, 점수를 어떻게 읽을지 AI에게 물어봄 (답마다 근거 표시)", stage: "next" },
    { key: "import_ai", name: "파일에서 검사 가져오기", line: "한글, PDF, 스캔 검사지에서 문항을 읽어 등록기에 채움 (엑셀 양식 가져오기는 검사 관리에 있음)", stage: "next" },
    { key: "crisis_text", name: "위기 문장 감지", line: "학생이 덧붙인 말에서 위기 신호를 찾아 알림", stage: "next" },
]

export const REGISTRY_STATUS_LABEL: Record<string, string> = { draft: "초안", active: "사용 중", retired: "사용 중지" }
export const REGISTRY_VISIBILITY_LABEL: Record<string, string> = { private: "본인만", shared: "우리 학교" }
// 등록할 수 있는 검사의 출처. 출판사 검사는 외부 검사 결과로 기록한다
export const LICENSE_SOURCE_LABEL: Record<LicenseSource, string> = { own: "학교 자체 제작", public: "공개 척도", permitted: "저자나 출판사의 서면 허락" }
export const LICENSE_BASIS_LABEL: Record<LicenseSource, string> = { own: "메모 (선택)", public: "출처와 사용 조건", permitted: "허락 근거" }
export const LICENSE_BASIS_HINT: Record<LicenseSource, string> = {
    own: "예: 2026학년도 학급 정서 체크",
    public: "예: PHQ-9, Pfizer 공개, 허락 없이 사용 가능",
    permitted: "예: ○○○ 교수 2026-10-01 메일 허락, 교내 사용",
}

export const PLANNED_STAGE_LABEL: Record<PlannedStage, string> = {
    soon: "준비 중",
    next: "다음 단계",
}

// 자주 적는 검사 이름과 기관. 직접 적을 수도 있다
export const EXTERNAL_TESTS = ["MMPI-A", "JTCI", "TCI", "K-CBCL", "YSR", "SCT", "K-WISC-V", "Rorschach", "BAI", "BDI-II"]
export const EXTERNAL_AGENCIES = ["Wee센터", "정신건강복지센터", "청소년상담복지센터", "병원", "교내"]

export const SPEAKER_LABEL: Record<Speaker, string> = { counselor: "상담사", student: "학생", other: "그 밖" }
export const SPEAKER_SHORT: Record<Speaker, string> = { counselor: "상", student: "학", other: "밖" }
export const TRANSCRIPT_STATUS_LABEL: Record<TranscriptStatus, string> = { queued: "변환 대기", running: "변환 중", done: "검수 대기", failed: "변환 실패", confirmed: "확정" }
export const TRANSCRIPT_LINK_LABEL: Record<TranscriptStatus, string> = { queued: "축어록 변환 중", running: "축어록 변환 중", done: "축어록 검수", failed: "축어록 실패", confirmed: "축어록" }
