// 케이스와 학생 화면을 인쇄한 서류의 제목 (CaseSheet). 직인을 넣어 인쇄한 기록의 서류 이름으로도 쓴다 (F25-q)
export const CASE_SHEET_TITLE = "상담 및 검사 기록"

// 서버가 보내는 값(영어) -> 화면에 보일 문구(한국어). 학생 목록 · 케이스 · 검사 결과 화면이 같이 쓴다
// Record<A, B> : A의 모든 값마다 B가 하나씩 - 하나라도 빠지면 TypeScript가 빨간 줄로 알려 준다
import type { AgencyKind, AlertLevel, CaseStatus, ConcernGroup, ConsentBy, Formulation, LicenseSource, NoteKind, NoteMethod, RiskLevel, RunMode, ScheduleKind, ScheduleRelation, Speaker, StudentStatus, TranscriptStatus } from "./types"

// 연계기관 종류 (schemas/student.py AgencyKind, F9-a2-② 결정 54) — 학생 정보 창의 연계기관 이력 고르기. 의뢰서 · 정행특 대장(F9-b)에 같은 이름으로
export const AGENCY_KIND_LABEL: Record<AgencyKind, string> = {
    wee_center: "Wee센터",
    mental_health: "정신건강복지센터",
    youth_center: "청소년상담복지센터",
    hospital: "병원, 의원",
    protection: "경찰, 아동보호기관",
    other: "기타",
}

// 보호자 관계 — 자주 쓰는 것만 제안(자유 글, 10자)
export const GUARDIAN_RELATIONS = ["어머니", "아버지", "조모", "조부", "이모", "고모", "삼촌", "외삼촌", "형제", "자매", "보호자"]

export const RISK_LABEL: Record<RiskLevel, string> = {
    crisis: "위기",
    elevated: "주의",
    watch: "관찰",
    none: "일반",
}

export const STATUS_LABEL: Record<CaseStatus, string> = {
    open: "상담 진행중",      // 결정 65: 다른 상담 도구처럼 진행중과 종결 둘뿐 — 모니터링 값은 옛 자료에만 남아 있고 화면은 진행중으로 보인다
    monitoring: "상담 진행중",
    closed: "종결",
}

export const GENDER_LABEL = { M: "남", F: "여" } as const

// 학적 상태 (F25-m, 결정 153): 학생 정보 창의 고르기, 목록과 머리의 이름 옆 글자. 서버의 복구 미리 보기(core/restore_changes.ENROLL_NAME)와 같은 글.
// 용어와 순서는 「학교생활기록 작성 및 관리지침」 별표 7(학적처리에 사용하는 용어)을 따른다. 휴학, 제적, 자퇴, 퇴학은 고등학교의 용어이고 의무교육인 중학교는 면제, 유예를 쓴다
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

// 지난 학생인가: 학적이 재학이 아닌 학생. 평소 목록과 반 명단에서 빠지고 '지난 학생'에서 찾는다
export function isPast(student: { status?: StudentStatus }): boolean {
    return student.status !== undefined && student.status !== "enrolled"
}

// 사례개념화 아홉 칸의 순서와 이름 (결정 65, 다른 상담 도구와 같다)
export const FORMULATION_FIELDS: [keyof Formulation, string][] = [
    ["personal", "인적사항"], ["route", "상담 신청경위"], ["presenting", "주 호소 문제"], ["prior", "이전 상담 경험"], ["family", "가족관계"],
    ["impression", "인상 및 행동특성"], ["tests", "심리검사 주요해석"], ["strengths", "내담자 강점 및 자원"], ["goals", "상담목표와 전략"],
]

// 사례개념화 칸의 예시 (결정 69): 빈칸만 두지 않고 어떤 글을 적는지 흐리게 보인다. 적기 시작하면 사라진다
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

// 위기 알림의 지금 상태 (2-4 ③). '위기 응답'은 위험도(RISK_LABEL)의 '위기'와 다른 말이라 알림엔 '위기' 한 낱말을 쓰지 않는다 (F4-4).
// 화면의 알림 단계 글자는 모두 여기서 — e2e/icons.mjs가 다른 곳에 글자를 직접 쓰면 잡는다. 알림 출처(문항 · 앞으로의 문장 감지)와 상관없이 같은 이름(P3 때 다시 볼 것)
export const ALERT_LEVEL_LABEL: Record<AlertLevel, string> = {
    crisis: "위기 응답",
    check: "확인 권장",
}

// 누구와 (models.py SessionNote.kind, 4-10 · F9-a) — 일지 칸의 고르기. 학생만 회기를 센다
export const NOTE_KIND_LABEL: Record<NoteKind, string> = {
    student: "학생 본인",
    guardian: "보호자",
    teacher: "교사",
    other: "기타",
}

// 일지 목록 머리줄의 이름 — 학생은 'N회기'로 대신하고, 그 밖은 이 글(나이스 중분류와 같은 말 — 월말에 나이스에서 찾을 때 헷갈리지 않게)
export const NOTE_HEAD_LABEL: Record<NoteKind, string> = {
    student: "학생 회기",
    guardian: "보호자 상담",
    teacher: "교원 자문",
    other: "기타 기록",
}

// 교육부 Wee 가이드 [서식 4] 상담 일지(예시)의 칸에 적는 말 (F22-j): 케이스 화면의 인쇄용 서류가 학생별 상담기록과 같은 말을 쓰게 한다.
// 서버가 학생별 상담기록에 적는 값과 같아야 한다(backend/app/services/exports.py의 FORM4_TARGET, METHOD_LABEL, auto_line). 어긋나면 e2e/print.mjs의 값 비교 검사가 잡는다
export const FORM4_TARGET: Record<NoteKind, string> = { student: "본인", guardian: "보호자", teacher: "담임교사", other: "기타" }
export const FORM4_METHOD: Record<NoteMethod, string> = { in_person: "대면", phone: "비대면(전화)", online: "비대면(온라인)" }

// 상담주제를 적지 않았을 때의 자동 문장: '학업 관련 개인상담'
export function autoLine(group: string, neisType: string): string {
    return ["개인상담", "집단상담", "교원 자문", "프로그램 운영"].includes(group) ? `${neisType} 관련 ${group}` : `${group} - ${neisType}`
}

// 방법 (models.py SessionNote.method, F9-a) — 나이스 상담매체의 화면 말. 나이스에 나가는 값(면담 · 전화상담 · 사이버상담)은 data/neis_types.json
export const NOTE_METHOD_LABEL: Record<NoteMethod, string> = {
    in_person: "대면",
    phone: "전화",
    online: "온라인",
}

// 일정 종류 (models.py ScheduleItem.kind) — 대시보드 '오늘 일정'
export const SCHEDULE_KIND_LABEL: Record<ScheduleKind, string> = {
    student: "상담",        // 내담자별 — 줄에는 관계 이름(RELATION_LABEL)으로 보인다
    program: "프로그램",    // 프로그램별 — 학급 검사 · 집단 프로그램
    admin: "행정 업무",     // 나이스에 올리는 학생 없는 일
    other: "기타",          // 나이스에 올리지 않는 일
}

// 내담자별 일정 줄의 이름 (결정 64): 관계에 따라 — 다른 상담 도구의 개인상담 · 학부모상담 · 교원자문과 같은 묶음
export const RELATION_LABEL: Record<ScheduleRelation, string> = {
    student: "개인상담",
    guardian: "보호자 상담",
    teacher: "교사 자문",
    other: "기타 상담",
}

// 일정 줄에 보일 종류 이름 — 내담자별은 관계로, 그 밖은 유형으로
export function scheduleKindLabel(item: { kind: ScheduleKind; relation: ScheduleRelation | null }): string {
    return item.kind === "student" ? RELATION_LABEL[item.relation ?? "student"] : SCHEDULE_KIND_LABEL[item.kind] ?? item.kind
}

// 완료할 때 나이스 한 줄을 적는 종류 (F9-a2-①a, 결정 40) — 학생 일정의 나이스 칸은 상담일지에, '기타'는 나이스에 안 올린다
export const NEIS_SCHEDULE_KINDS: ScheduleKind[] = ["program", "admin"]

// 학생정서·행동특성검사 관심군 (4-9-d): 두 칸(concern_group · suicide_risk)을 화면에선 네 가지 중 하나로 고른다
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

// 표의 작은 뱃지 — 관심군이 아니면 뱃지도 없다
export const CONCERN_BADGE: Record<ConcernChoice, string | null> = {
    none: null,
    general: "일반관리군",
    priority: "우선관리군",
    suicide: "자살위험",
}

// 학생이 꼭 있어야 하는 일정 종류 — 서버도 같은 규칙 (schemas/schedule.py). 일정 추가 칸(학생 필수)과 월간 화면(날짜가 지났는데 '예정'이면 점토색)이 쓴다
export const STUDENT_KINDS: ScheduleKind[] = ["student"]

// 상담 동의 (P5-6, 결정 22): '학생 정보' 칸의 고르기 — 확인 전 · 학생 본인 · 보호자(법정대리인)
export type ConsentChoice = "none" | ConsentBy

export const CONSENT_CHOICE_LABEL: Record<ConsentChoice, string> = {
    none: "확인 전",
    student: "학생 본인",
    guardian: "보호자(법정대리인)",
}

// 준비 중인 기능 (F1, 결정 27 — 피드백 ⑧): 아직 없는 기능도 '있다'고 보이게. 화면 제자리의 '준비 중' 뱃지(SoonTag)와 '준비 중인 기능' 화면이 같은 이름을 쓴다.
// soon = 준비 중(11월 계획, 결정 28), next = 다음 단계(모델 학습이 필요한 것). 기능이 생기면 여기서 빼고 그 자리의 뱃지도 지운다
// F21-b(결정 98): 문답형 진행(학생 앞의 AI)은 계획에서 뺐다. AI는 상담사 쪽에만 둔다(검사 자문). 학교별 프로필은 F16-b에서 학교 설정의 '이 PC의 학교'로 들어가 있어 뺐다
export type PlannedKey = "import_ai" | "test_consult" | "crisis_text"
export type PlannedStage = "soon" | "next"

export const PLANNED: { key: PlannedKey; name: string; line: string; stage: PlannedStage }[] = [
    { key: "test_consult", name: "검사 자문", line: "어떤 검사를 쓸지, 점수를 어떻게 읽을지 AI에게 물어봄 (답마다 근거 표시)", stage: "next" },
    { key: "import_ai", name: "파일에서 검사 가져오기", line: "한글, PDF, 스캔 검사지에서 문항을 읽어 등록기에 채움 (엑셀 양식 가져오기는 검사 관리에 있음)", stage: "next" },
    { key: "crisis_text", name: "위기 문장 감지", line: "학생이 덧붙인 말에서 위기 신호를 찾아 알림", stage: "next" },
]

// 검사 등록기 (F11): 등록 검사의 상태 · 공개 범위
export const REGISTRY_STATUS_LABEL: Record<string, string> = { draft: "초안", active: "사용 중", retired: "사용 중지" }
export const REGISTRY_VISIBILITY_LABEL: Record<string, string> = { private: "본인만", shared: "우리 학교" }
// 등록 검사의 출처 종류(결정 80) — 등록할 수 있는 검사는 이 셋뿐. 출판사 검사(MMPI · TCI 등)는 외부 검사 결과 기록으로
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

// 외부 검사 결과 양식의 보기 (F10): 자주 적는 검사 이름과 기관 — 골라도 되고 직접 적어도 된다(datalist)
export const EXTERNAL_TESTS = ["MMPI-A", "JTCI", "TCI", "K-CBCL", "YSR", "SCT", "K-WISC-V", "Rorschach", "BAI", "BDI-II"]   // HTP · KFD는 '그림검사 기록'(F18-d)으로
export const EXTERNAL_AGENCIES = ["Wee센터", "정신건강복지센터", "청소년상담복지센터", "병원", "교내"]

// 축어록 (F12, 결정 23): 발화자와 상태 글자. 케이스 화면의 일지 줄 링크는 상태에 따라 '축어록' · '축어록 변환 중' · '축어록 검수' · '축어록 실패'
export const SPEAKER_LABEL: Record<Speaker, string> = { counselor: "상담사", student: "학생", other: "그 밖" }
export const SPEAKER_SHORT: Record<Speaker, string> = { counselor: "상", student: "학", other: "밖" }
export const TRANSCRIPT_STATUS_LABEL: Record<TranscriptStatus, string> = { queued: "변환 대기", running: "변환 중", done: "검수 대기", failed: "변환 실패", confirmed: "확정" }
export const TRANSCRIPT_LINK_LABEL: Record<TranscriptStatus, string> = { queued: "축어록 변환 중", running: "축어록 변환 중", done: "축어록 검수", failed: "축어록 실패", confirmed: "축어록" }
