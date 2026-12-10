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
    has_pin: boolean    // 잠금 해제 PIN을 정해 두었나 (F20-b) — 설정의 'PIN' 칸
}

// 잠글 때 서버가 주는 잠금 표 (schemas/auth.py의 LockOut, F20-b, 결정 96) — 같은 브라우저가 PIN으로 풀 때 내민다
export type LockOut = { lock_token: string; has_pin: boolean }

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
// 학생정서·행동특성검사 관심군 (4-9-d): general = 일반관리군, priority = 우선관리군. 자살위험은 따로(suicide_risk)
export type ConcernGroup = "general" | "priority"
export type ConsentBy = "student" | "guardian"  // 상담 동의자 — 학생 본인 · 보호자(법정대리인) (P5-6)

export type StudentListItem = {
    id: number
    display_code: string                // '2-1-07' 학년-반-번호 — 서버가 자리에서 계산 (4-9)
    name: string
    grade: number
    school_year: number                 // 학년도 — 표의 '학년도' 칸 (F18-g)
    gender: "M" | "F" | null           // 성별 — 표의 '성별' 칸 (F18-g)
    concern_group: ConcernGroup | null  // 정서행동특성검사 관심군 — 표의 '정서행동특성검사' 칸
    suicide_risk: boolean               // 같은 검사의 자살위험 — 표의 '자살위험' 칸
    consent_at: string | null  // 상담 동의일 — null = 확인 전 (P5-6)
    under_14: boolean
    status: StudentStatus               // 학적 상태 (F25-m): 재학이 아니면 지난 학생. 목록의 탭과 이름 뒤의 글자가 쓴다
    latest_case: CaseSummary | null     // 케이스가 한 번도 없던 학생은 null
    latest_run: LatestRunOut | null     // 최근 검사 (4-4: 학생 목록도 홈과 같은 칸)
    last_note_at: string | null         // 가장 최근 상담일지의 상담 일시
    next_schedule_at: string | null     // 앞으로 가장 가까운 일정
    enrollments: EnrollmentLine[]       // 학적 이력, 늦은 학년도부터 (F25-o): 학생 목록의 '학년도 고르기'가 쓴다. 홈의 표에는 빈 목록이 온다
}

// 학적 이력의 한 줄 (schemas/student.py의 EnrollmentLine, F25-o 결정 155): 그 학년도의 자리와 학적. 학생 한 명에 학년도마다 한 줄
export type EnrollmentLine = {
    school_year: number
    display_code: string                // 그해의 자리 '1-3-04'
    status: StudentStatus               // 그해의 학적. 진급한 학생의 지난 줄은 재학으로 남는다
    ended_on: string | null             // 전출일, 졸업일처럼 그 줄에 적은 날
}

// 상담일지 한 건 (schemas/note.py의 NoteOut)
// 누구와 (4-10 · F9-a, 결정 18 · 38): 학생 · 보호자 · 담임/교사 · 기타 — 회기 번호는 학생만 센다. 나이스 중분류(개인상담 · 학부모상담 · 교원 자문)가 여기서 정해진다
export type NoteKind = "student" | "guardian" | "teacher" | "other"
// 방법 — 나이스 상담매체: 대면 · 전화 · 온라인 (F9-a)
export type NoteMethod = "in_person" | "phone" | "online"

// GET /api/notes/neis-types — 서버의 data/neis_types.json 그대로: 방법의 나이스 이름, '누구와'마다 대분류 · 중분류 · 상담구분 목록 (F9-a)
export type NeisTypes = {
    methods: Record<NoteMethod, string>
    kinds: Record<NoteKind, { category: string | null; group: string | null; types: string[] }>
    tree: Record<string, Record<string, string[]>>   // 대분류 › 중분류 › 상담구분 전체 (F9-a2-①a, 결정 55)
    schedule_kinds: Partial<Record<ScheduleKind, { groups: string[]; default: string | null }>>   // 학생 없는 일정 종류 → 고를 수 있는 중분류 · 기본 상담구분
}

export type NoteOut = {
    id: number
    held_at: string     // "2026-07-22T15:00:00" - 한국 시간, 시간대 표시(Z) 없음
    kind: NoteKind
    content: string
    next_plan: string | null
    method: NoteMethod          // 방법 (F9-a)
    minutes: number | null      // 걸린 시간(분) — null = 아직 안 채움
    neis_type: string | null    // 나이스 상담구분 — '누구와'의 목록에서. null = 아직 안 고름
    neis_line: string | null    // 나이스 한 줄(이름 없이) — null = 내보낼 때 자동 문장
    pre_intake: boolean         // 케이스 없이 적은 '기록 한 줄'인가 (F9-a2-①b, 결정 53) — 접수 뒤 케이스에 붙어도 '접수 전 기록'으로 보이고 회기를 세지 않는다
    discarded_at: string | null  // 지운 시각 — 살아 있는 일지는 null, 케이스의 지운 일지 목록에서만 값이 있다 (P5-5)
    schedule_id?: number | null     // 짝이 되는 일정 (결정 64) — 이행 전 일지는 비어 있을 수 있다
    case_id?: number | null         // 어느 상담에 붙었나 — 비어 있으면 접수 전 기록 (결정 65)
    transcript_status?: TranscriptStatus | null   // 회기의 축어록 상태 (F12) — null = 없음. 케이스 화면의 '축어록' 링크 글자
}

// 축어록 (F12, 결정 23 — schemas/transcript.py): 회기마다 하나. 음성 파일 → 이 PC 안에서 글 → 검수 → 확정(음성 삭제). 직접 입력도 된다
export type TranscriptStatus = "queued" | "running" | "done" | "failed" | "confirmed"
export type Speaker = "counselor" | "student" | "other"
export type Segment = {
    no: number
    start: number | null        // 초 — 직접 입력은 null
    end: number | null
    speaker: Speaker | null     // 검수 때 상담사가 붙인다
    text: string
    flag: boolean               // '확인 필요' — 엔진의 확신이 낮은 구간
    done: boolean               // 확인했음 — flag인 구간이 다 done이어야 확정
}
export type TranscriptOut = {
    id: number
    source: "audio" | "typed"
    status: TranscriptStatus
    progress: number
    error: string | null
    file_name: string | null
    audio_available: boolean    // 음성이 아직 있어 들을 수 있는가
    audio_seconds: number | null
    audio_deleted_at: string | null
    segments: Segment[]
    flags_left: number
    model_name: string | null
    transcribed_at: string | null
    confirmed_at: string | null
}
export type TranscriptPage = {
    note: { id: number; held_at: string; kind: NoteKind; content: string; case_id: number | null; pre_intake: boolean }   // content: AI 요약을 덧붙일 때(F13)
    session: number | null      // N회기 (학생 회기만)
    student: StudentBrief
    recording_consent_at: string | null   // 보호자 녹음 동의일 — 없으면 올릴 수 없다
    engine: { available: boolean; model: string; reason: string | null }
    transcript: TranscriptOut | null
}

// AI 도우미 (F13, 결정 83 — schemas/assistant.py): 이 PC의 모델이 쓴 초안 · 요약. 저장되지 않는다 — 상담사가 검토해 칸에 넣을 때 상담일지로 저장된다
export type AssistantStatus = { available: boolean; model: string; reason: string | null; label: string | null }   // label: 내장 엔진 모델의 구분(경량 · 균형 · 고성능), 바깥 서버 모델이면 null (F20-a)
export type DraftIn = { student_id?: number; case_id?: number | string; note_id?: number; memo: string; kind: NoteKind; neis_type: string | null }   // 학생 · 케이스 · 일지 중 하나로 누구의 초안인지
export type DraftOut = { content: string; neis_line: string; sources: string[]; warnings: string[]; model: string; seconds: number }   // 다음 계획은 모델이 쓰지 않는다(상담사 몫)
export type AiSummaryOut = { summary: string; sources: string[]; warnings: string[]; model: string; seconds: number }

// 학적 상태 (schemas/student.py의 StudentStatus, F25-m 결정 153): 재학, 전출, 휴학, 면제, 유예, 제적, 자퇴, 퇴학, 졸업. 재학이 아닌 학생이 '지난 학생'이다.
// 값은 서버의 학적 이력에서 지금 학년도의 줄에 있다. 화면의 글은 labels.STUDENT_STATUS_LABEL
export type StudentStatus = "enrolled" | "transferred" | "on_leave" | "exempted" | "deferred" | "removed" | "withdrawn" | "expelled" | "graduated"

// 다른 모양 안에 함께 살리는 학생 기본 정보 (schemas/student.py의 StudentBrief)
export type StudentBrief = {
    id: number
    display_code: string                // '2-1-07'
    name: string                        // 화면은 늘 '강하루 2-1-07' 한 묶음 (format.studentLabel)
    grade: number
    concern_group: ConcernGroup | null  // 정서행동특성검사 관심군 — 케이스 위험도와 출처가 다른 별도 칸 (4-9-d)
    suicide_risk: boolean
    consent_at: string | null           // 상담 동의일 — null = 확인 전, 머리의 '상담 동의 확인 전' 태그 (P5-6)
    under_14: boolean                   // 생년월일 기준 오늘 만 14세 미만 — 보호자 동의만, 태그는 '보호자 동의 확인 전'
    status: StudentStatus               // 학적 상태 (F25-m): 재학이 아니면 머리의 이름 옆에 '전출' 같은 글자가 붙는다
}

// 연락처 묶음 (schemas/student.py의 Guardian · Agency, F9-a2-② 결정 54) — 전부 서버의 암호 칸. 상담확인서 · 의뢰서 · 위기 명단 · 정행특 대장(F9-b)의 재료
export type AgencyKind = "wee_center" | "mental_health" | "youth_center" | "hospital" | "protection" | "other"
export type Guardian = {
    relation: string            // 어머니 · 아버지 · 조모 … (자유 글, 10자)
    name: string | null
    phone: string | null
}
export type Agency = {
    kind: AgencyKind
    name: string                // 기관명
    contact: string | null      // 담당자
    phone: string | null
    referred_on: string | null  // "2026-06-30" 의뢰일
    note: string | null
}

// 등록과 고치기가 함께 받는 칸 (schemas/student.py의 IntakeFields, F18-g 결정 93): 전부 선택. 안 보낸 칸은 그대로(고치기) · 비어 있음(등록).
// concern_group의 null = 비우기, consent_at · consent_by는 둘 다 null일 때만 '확인 전'(하나만 null이면 422)
export type StudentIntake = {
    concern_group?: ConcernGroup | null
    suicide_risk?: boolean
    consent_at?: string | null   // 동의일 · 동의자는 함께 — 둘 다 null이면 '확인 전' (P5-6)
    consent_by?: ConsentBy | null
    phone?: string | null        // 연락처 묶음 (F9-a2-②): ""·null = 비우기. 목록은 보낸 그대로 저장(빈 목록 = 비우기)
    guardians?: Guardian[]
    agencies?: Agency[]
    gender?: "M" | "F" | null
    memo?: string | null
    recording_consent_at?: string | null   // 보호자 녹음 동의일 (F12) — null = 확인 전
    recording_consent_note?: string | null // 목적 · 활용 범위 · 보관 기간 한 줄
}

// 학생 고치기 (schemas/student.py의 StudentUpdate, 4-9-b · d · P5-6): 보낸 칸만 바뀐다. birth_date의 null = 비우기
export type StudentUpdate = StudentIntake & {
    name?: string
    grade?: number
    class_no?: number
    number?: number
    school_year?: number
    birth_date?: string | null
    status?: StudentStatus          // 학적 (F25-m): 지금 학년도의 학적 줄에 적힌다. 재학으로 보내면 끝난 날은 비워진다
    ended_on?: string | null        // 전출일, 졸업일처럼 학적이 바뀐 날. null = 비우기
}

// GET /api/cases/{id}의 응답 (schemas/case.py의 CaseDetail)
// PATCH /api/cases/{id}로 보내는 모양 (schemas/case.py의 CaseUpdate, 4-5). 보낸 칸만 바뀐다. summary ""는 비우기
export type CaseUpdate = {
    risk_level?: RiskLevel
    status?: CaseStatus
    summary?: string
    formulation?: Formulation   // 사례개념화 — 보낸 묶음을 통째로 (결정 65)
}

// 사례개념화 아홉 칸 (결정 65, 다른 상담 도구와 같다). 비운 칸은 null
export type Formulation = {
    personal: string | null
    route: string | null
    presenting: string | null
    prior: string | null
    family: string | null
    impression: string | null
    tests: string | null
    strengths: string | null
    goals: string | null
}

export type CaseDetail = {
    id: number
    status: CaseStatus
    risk_level: RiskLevel
    opened_at: string
    closed_at: string | null    // 아직 종결 안 했으면 null
    summary: string | null
    case_no: string | null      // 고유번호 '2026-001' (결정 65)
    formulation: Formulation | null
    student: StudentBrief
    notes: NoteOut[]    // 최신순 (서버가 정렬해서 준다) — 살아 있는 일지만
    discarded_notes: NoteOut[]  // 지운 일지(폐기 대기) — 최근에 지운 것이 위, 되살릴 수 있다 (P5-5)
}

// POST /api/cases/{id}/notes로 보내는 모양 (schemas/note.py의 NoteCreate). 작성자는 서버가 토큰에서 정한다
export type NoteCreate = {
    held_at: string     // "2026-10-19T14:30" - datetime-local 칸의 값 그대로 (Z 없음 = 한국 시간)
    kind: NoteKind
    content: string
    next_plan: string | null
    method: NoteMethod
    minutes: number | null
    neis_type: string | null    // 목록에 없는 값 · 다른 '누구와'의 값은 서버가 422
    neis_line: string | null
}

// 검사 고르기 목록의 한 줄 (F25-h, components/AssessmentChoices.tsx). 서버의 검사와 그림검사를 같은 꼴로 담는다
export type AssessmentChoice = {
    id: string              // 라디오의 값. 서버의 검사 id이거나 그림검사("drawing:htp")
    name: string
    group: string           // 묶음의 이름: 검사의 주제(우울, 불안), 주제가 없으면 '기타', 그림검사는 '그림검사'
    meta: string            // 이름 옆의 작은 글자: "9문항, 약 5분"
    crisis?: boolean        // 위기 문항이 있는 검사인가
    words?: string          // 찾기 칸이 이름과 주제 말고 더 보는 글(검사의 긴 이름)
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
    printable: boolean      // 인쇄용 검사지가 있는가 (F8) — 종이 실시를 고르면 '검사지 인쇄'
    interview: boolean      // 상담사가 묻고 바로 입력하는 면담형 검사인가 (F23-a, P4 Screener)
    interview_sheet: boolean  // 손으로 적는 면담 검사지를 뽑을 수 있는가 (F23-b). 종이 실시를 고르면 '검사지 인쇄'
    supervised: boolean     // 상담사 옆에서만 실시하는 검사인가 (F23-e, P4 Screener): 다른 기기 줄이 흐려지고 학급 실시 목록에서 빠진다
    source: string | null   // 출처 · 사용 조건 한 줄 (F18-b) — 고른 검사 아래 작은 글자
    modes: ("onscreen" | "paper")[]   // 허용 실시 방식 (F18-c, 결정 89): 종이(면담)만인 검사는 화면 · 다른 기기 줄이 흐려지고 학급 실시 목록에서 빠진다
}

// ── 종이 검사지 (F8, schemas/paper.py) ──

// GET /api/assessments/{id}/sheet — 인쇄 배치표. 숫자는 모두 mm. 화면은 이대로 그리고, 서버는 찍은 사진을 이대로 읽는다
export type SheetLayout = {
    assessment_id: string
    name: string
    title: string
    instruction: string
    footer: string          // 출처 + 검사지 버전
    page_width: number
    page_height: number
    markers: { id: number; x: number; y: number; size: number; bits: number[][] }[]  // 귀퉁이 표식 넷 (6×6, 1 = 검정)
    options: { value: number; label: string; x: number }[]  // 보기와 그 동그라미 열의 가운데 x
    bubble_radius: number
    text_x: number
    text_width: number
    header_top: number      // 보기 이름 줄(값 + 이름)의 위쪽 (F18-e)
    header_height: number
    row_height: number      // 문항 줄 높이 — 문항이 길면 높다. 한 검사지 안에선 모두 같다 (F18-e)
    row_top: number         // 첫 문항 줄의 위쪽 — 지시문 · 보기 이름이 길면 내려간다 (F18-d · e)
    items: { no: number; text: string; y: number }[]  // 문항과 그 줄의 가운데 y
    template_version: number
}

// GET /api/assessments/{id}/interview-sheet: 면담 검사지 (F23-b, F23-e). 학생이 직접 답하거나 상담사가 묻고 적는 종이. 화면은 이대로 그려 인쇄한다
export type InterviewSheetData = {
    assessment_id: string
    title: string
    gate: string            // 번호 없이 먼저 묻는 질문
    gate_options: string[]
    gate_note: string       // 먼저 묻는 질문 아래 한 줄: 어느 답일 때 아래 문항에 답하는가
    // followup: 그 보기를 골랐을 때 덧붙여 적는 말의 물음. 검사지는 그 문항 아래에 적는 줄을 둔다
    items: { no: number; text: string; options: { label: string; followup: string | null }[] }[]
    source: string          // 출처와 저작권 줄
}

// POST /api/runs/{id}/scan — 찍은 검사지를 읽은 결과. read = 하나만 표시 / blank = 표시 없음 / unclear = 둘 이상 (뒤의 둘은 값 없음, 상담사가 본다)
export type ScanAnswer = { no: number; value: number | null; status: "read" | "blank" | "unclear"; fills: number[] }

export type ScanResult = {
    assessment_id: string
    answers: ScanAnswer[]
    image: string           // 평면으로 편 검사지 JPEG(base64) — 읽은 답 옆에 나란히
    width: number
    height: number
    marks: { no: number; value: number; x: number; y: number; r: number }[]  // 편 사진 위 동그라미 자리(픽셀)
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

// 입력 화면과 학생 화면의 문항 한 줄 (schemas/run.py의 FormItem). options와 followup은 문항마다 보기가 다른 검사(P4 Screener, F23-a, F23-e)에서만 온다.
// 없는 문항은 그 칸이 오지 않는다. 형에는 null도 적어 둔다 (F23-h): 서버가 빈 칸을 null로 채워 보내도 화면이 '있음'으로 읽지 않게, 쓰는 곳마다 컴파일러가 확인하게 한다
export type RunFormItem = {
    no: number
    text: string
    options?: { value: number; label: string }[] | null    // 이 문항만의 보기. 없으면 공통 보기(RunForm.options)
    followup?: { values: number[]; label: string } | null  // 이 값들 가운데 하나를 고르면 물음(label) 아래에 한 줄을 적는다
}

// GET /api/runs/{id}/form의 응답 (schemas/run.py의 RunForm) — 학생 검사 화면용 문항
// 검사 이름 · 점수 구간 · 위기 규칙 · 위기 문항 표시는 서버가 일부러 보내지 않는다
export type RunForm = {
    run_id: number
    instruction: string     // 예: "지난 2주 동안, 다음과 같은 문제들로 인해 얼마나 자주 방해를 받았나요?"
    options: { value: number; label: string }[]  // 모든 문항이 같은 보기 (예: 0 "전혀 없음")
    items: RunFormItem[]
    // 이미 저장한 답 (문항 번호순) — 새로고침 · 뒤로 가기 뒤에 이어서 열려고 (2-5 ②-b). 처음 열면 빈 목록
    answers: { no: number; value: number | null; skipped: boolean; note: string | null }[]
    // 먼저 묻는 질문 (F23-e, P4 Screener): 문항보다 먼저 묻는다(학생 화면과 종이 응답 입력 화면). 공통 보기로 답하고, continue_values가 아니면 문항을 묻지 않고 제출한다.
    // value는 이미 저장한 답이다. 그런 질문이 있는 검사에만 온다
    gate?: { text: string; continue_values: number[]; value: number | null } | null
}

// ── 상담사용 결과: GET /api/runs/{id} (schemas/run.py의 RunDetail) — 점수 · 위기 알림이 들어 있어 학생 화면에는 쓰지 않는다 ──

// 문항 한 줄의 상태: 답함 · 건너뜀 · 아직 안 봄(제출 전)
export type RunItemStatus = "answered" | "skipped" | "unanswered"

// 바뀌기 전 답 하나 (schemas/run.py의 PastChoiceOut) — 종이 검사지의 '지운 흔적'
export type PastChoice = {
    value: number | null
    label: string | null    // 예: "며칠 동안". 건너뛰었으면 null
    skipped: boolean
    at: string | null       // 그 답을 골랐던 시각
}

// 결과의 문항 한 줄 (schemas/run.py의 RunItemOut)
export type RunItemOut = {
    no: number
    text: string
    crisis_item: boolean    // 위기 문항인가 (예: PHQ-A 9번)
    status: RunItemStatus
    value: number | null
    label: string | null    // 고른 보기 이름
    score: number | null    // 이 문항의 점수 (채점 엔진과 같은 계산)
    group: string | null    // 묶음 이름 (F19-b): 원판에서 한 문항 안의 여러 진술(CATS-2 9번 등), 같은 이름끼리 가장 높은 점수 하나만 총점에
    counted: boolean        // 이 줄의 점수가 총점에 들어갔는가. 묶음에서는 한 줄만 참, 나머지는 괄호로 보인다
    risk: boolean           // 위험 구분 채점(F23-a)에서 구분을 올리는 응답인가 (원판 양식의 음영 칸)
    note: string | null     // 학생이 덧붙인 한 줄
    answered_at: string | null
    history: PastChoice[]   // 바뀌기 전 답들 (먼저 고른 것부터)
}

// 결과의 먼저 묻는 질문 한 줄 (schemas/run.py의 RunGateOut, F23-e): 번호가 없고 문항 줄들 위에 놓인다
export type RunGate = {
    text: string
    status: "answered" | "unanswered"
    value: number | null
    label: string | null    // 예: "아니요"
    answered_at: string | null
    history: PastChoice[]
}

// 위기 알림의 지금 상태: crisis = 위기 응답이 그대로 / check = 확인 권장 (위기 문항을 건너뛰었거나, 위기 답을 낮춤)
export type AlertLevel = "crisis" | "check"

// 이 검사에서 나온 위기 알림 한 건과 지금 상태 (schemas/run.py의 AlertOut)
export type AlertOut = {
    id: number
    item_no: number | null
    source: string          // "assessment_item"(위기 응답) | "crisis_item_skipped"(위기 문항 건너뜀)
    level: AlertLevel
    answer_changed: boolean
    detail: string          // 예: "PHQ-A 9번 문항 · 며칠 동안 (1점)" — 알림을 만든 순간의 답
    created_at: string
    acknowledged_by: number | null  // 확인한 상담사 번호 (확인 처리 4-2)
    acknowledged_by_name: string | null // 확인한 상담사 이름
    acknowledged_at: string | null
    // 이 알림 뒤에 이어서 할 면담 검사 (F23-c, P4 Screener). 위기 응답이 그대로인 알림에만 있다.
    // run_id: 이 검사 뒤에 그 학생에게 이미 채점까지 한 면담(가장 최근 것). 없으면 null.
    // 결과 화면은 이 값을 쓰지 않는다 (F24-a, 결정 136: 알림 줄에서 면담으로 가는 버튼을 뺐다). 서버는 그대로 싣는다
    next_interview: { assessment_id: string; name: string; run_id: number | null; band_label: string | null; administered_on: string | null } | null
}

export type RunDetail = {
    id: number
    student: StudentBrief & { case_id: number | null }  // case_id: 머리의 학생 코드 → 케이스 링크 (4-4)
    assessment: { id: string; name: string; full_name: string | null; version: string; cutoff: number | null; scoring: "sum" | "category"; source: string | null }  // cutoff: 절단점(추이 그래프의 기준선, 4-3). scoring: 채점 방식(F23-a)
    mode: RunMode
    started_at: string
    finished_at: string | null  // 비어 있으면 제출 전 — 지금까지의 답만
    total_score: number | null  // 제출 전이거나 산출 불가면 null
    max_score: number | null   // 위험 구분 채점(F23-a)은 점수 범위가 없다
    total_prorated: boolean     // 건너뛴 문항이 있어 비례 환산한 총점인가 — 화면에 '환산'을 꼭 표시
    band_label: string | null   // 예: "중간 수준"
    band_guidance: string | null    // 예: "상담 개입 검토 (절단점 10 이상)"
    cutoff_note: string | null
    crisis_flag: boolean        // 최종 답 기준 위기 여부
    items: RunItemOut[]
    // 먼저 묻는 질문과 그 응답 (F23-e, P4 Screener). 그런 질문이 없는 검사와, 그 응답을 저장하기 전에 채점한 실시는 null
    gate: RunGate | null
    stopped: boolean            // 먼저 묻는 질문에서 마친 실시인가. 참이면 문항을 묻지 않았고 band_label은 구분이 아니라 그 응답을 적은 말이다
    alerts: AlertOut[]
}

// ── 학생별 검사 이력: GET /api/students/{id}/runs (schemas/run.py의 StudentRuns) ──

// 검사 이력의 한 줄 (schemas/run.py의 RunSummary) — 결과(RunDetail)의 요약. 문항별 응답은 결과 화면에서
export type RunSummary = {
    id: number
    assessment: { id: string; name: string; full_name: string | null; version: string; cutoff: number | null; scoring: "sum" | "category"; source: string | null }  // cutoff: 절단점(추이 그래프의 기준선, 4-3). scoring: 채점 방식(F23-a)
    mode: RunMode
    started_at: string
    finished_at: string | null  // 비어 있으면 제출 전
    total_score: number | null
    max_score: number | null   // 위험 구분 채점(F23-a)은 점수 범위가 없다
    total_prorated: boolean
    band_label: string | null
    crisis_flag: boolean
    alert_level: AlertLevel | null  // 알림들의 지금 상태 중 가장 무거운 것. 알림이 없으면 null
    alert_items: number[]       // 알림이 있는 문항 번호 (예: [9])
    seen_count: number          // 답했거나 건너뛴 문항 수 — 제출 전이면 어디까지 했는지
    item_count: number
}

// 외부 검사 결과 (F10, schemas/external.py) — 밖에서 실시한 검사의 결과만. 점수는 척도와 값(글자)의 목록
export type ScaleScore = { scale: string; value: string }

export type ExternalResult = {
    id: number
    student_id: number
    test_name: string       // 예: "MMPI-A"
    administered_on: string // 실시일 "2026-09-01"
    agency: string | null   // 실시 기관
    scores: ScaleScore[]
    summary: string | null  // 해석 요약
    recorded_by_name: string | null
    created_at: string
}

// 외부 검사 결과 화면에서 다음 학생에게 이어 주는 값 (F25-g): 앞에 적은 검사명, 실시일, 기관
export type ExternalPreset = Pick<ExternalResult, "test_name" | "administered_on" | "agency">

// 새로 적기 · 고치기에 보내는 내용 (ExternalResultIn)
export type ExternalResultIn = {
    test_name: string
    administered_on: string
    agency: string | null
    scores: ScaleScore[]
    summary: string | null
}

// ── 그림검사 기록 (F18-d, 결정 90 — schemas/drawing.py): HTP · KFD는 채점할 문항이 없다. 그림(사진 · 스캔) · 사후질문의 질문과 답 · 관찰 · 소견. 그림은 정보만, 바이트는 fetchDrawingImage ──
export type DrawingKind = "htp" | "kfd"
export type DrawingLayout = "combined" | "separate" | "single"   // HTP: 통합형(한 장) · 개별형(장마다) / KFD: 한 장
export type DrawingPart = "combined" | "house" | "tree" | "person1" | "person2" | "family"   // 그림 한 장 · 사후질문 한 묶음이 가리키는 대상
export type DrawingImageMeta = { id: number; part: DrawingPart; content_type: string; size: number; created_at: string }
export type DrawingRecord = {
    id: number
    student_id: number
    kind: DrawingKind
    tested_on: string        // 실시일 "2026-11-02"
    minutes: number | null   // 걸린 시간(분)
    layout: DrawingLayout
    inquiry: Partial<Record<DrawingPart, string>>   // 그림 대상 → 질문과 답
    observation: string | null
    opinion: string | null
    images: DrawingImageMeta[]
    recorded_by_name: string | null
    created_at: string
    updated_at: string | null
}
export type DrawingRecordIn = Pick<DrawingRecord, "kind" | "tested_on" | "minutes" | "layout" | "inquiry" | "observation" | "opinion">

export type StudentRuns = {
    student: StudentBrief & { case_id: number | null }  // 가장 최근 케이스(종결 포함) — 있으면 학생 화면이 케이스 화면으로 보낸다 (4-5)
    runs: RunSummary[]          // 최근에 시작한 것부터
    external_results: ExternalResult[]  // 밖에서 실시한 검사의 결과 (F10), 최근 실시일 먼저
    drawing_records: DrawingRecord[]    // 그림검사 기록 (F18-d), 최근 실시일 먼저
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
    kind?: NoteKind
    content?: string
    next_plan?: string | null
    method?: NoteMethod
    minutes?: number | null     // null이면 그대로(한 번 적은 시간은 고치기만)
    neis_type?: string | null   // ""를 보내면 비워진다, null이면 그대로
    neis_line?: string | null   // ""를 보내면 비워진다, null이면 그대로
}

// ── 대시보드: GET /api/dashboard (schemas/dashboard.py) — 로그인하면 오늘 먼저 볼 것 한 묶음 ──

// 학생 표의 '최근 검사' — 가장 최근에 시작한 검사. 제출 전이면 점수가 null
export type LatestRunOut = {
    id: number
    assessment_name: string
    total_score: number | null
    max_score: number | null      // 정의가 불완전한 검사면 null
    band_label: string | null
    started_at: string
    finished_at: string | null
}

export type DashboardStudentRow = StudentListItem  // 홈의 담당 학생 표 = 학생 목록과 같은 줄 (4-4)

// 알림 한 줄 — 홈 알림 내역과 머리말 알림 창(F2)이 같은 줄 (schemas/alert.py AlertRowOut). level은 결과 화면과 같은 계산
export type AlertRowOut = {
    id: number
    student_id: number
    display_code: string
    name: string
    case_id: number | null          // 그 학생의 가장 최근 케이스 — 띠의 학생 코드 링크 (없으면 학생 화면)
    run_id: number | null
    item_no: number | null
    source: string
    level: AlertLevel
    answer_changed: boolean
    detail: string
    created_at: string
    acknowledged_by_name: string | null // 확인한 상담사 이름. 아직이면 null
    acknowledged_at: string | null
}

// 맨 위 붉은 띠: 아직 확인하지 않은 위기 알림 중 가장 최근 것 + 외 N건
export type CrisisBanner = { alert: AlertRowOut; more: number }

// 일정 종류 (models.py ScheduleItem.kind)
export type ScheduleKind = "student" | "program" | "admin" | "other"  // 유형 4 (결정 64, 다른 상담 도구와 같다): 내담자별 · 프로그램별 · 행정 업무 · 기타
export type ScheduleRelation = "student" | "guardian" | "teacher" | "other"  // 내담자별 일정의 관계 — 상담일지의 kind와 같은 값
export type ScheduleStatus = "planned" | "done" | "cancelled"

// POST /api/schedule로 보내는 모양 (schemas/schedule.py의 ScheduleCreate, 4-6). 학생이나 제목 중 하나는 있어야 한다
export type ScheduleCreate = {
    kind: ScheduleKind
    relation?: ScheduleRelation | null  // 내담자별이면 관계 (비우면 학생 본인)
    starts_at: string               // "2026-10-25T14:00" — 한국 시간, 시간대 표시 없이
    minutes?: number | null         // 길이(분) — 끝 시각, 프로그램별 · 행정 업무의 나이스 상담시간
    student_id: number | null
    title: string | null
    assessment_id: string | null
    note: string | null
    log?: LogCreate | null          // 일지를 함께 쓰면 — 저장과 함께 완료 (결정 64)
}

// 일정과 함께(또는 나중에, POST /api/schedule/{id}/log) 쓰는 상담일지 부분 (결정 64)
export type LogCreate = {
    content: string
    next_plan?: string | null
    method?: NoteMethod
    minutes?: number | null
    neis_type?: string | null
    neis_line?: string | null
}

// PATCH /api/schedule/{id}로 보내는 모양 (ScheduleUpdate). 보낸 칸만 바뀐다. note ""는 비우기
export type ScheduleUpdate = {
    status?: ScheduleStatus
    relation?: ScheduleRelation  // 내담자별 일정의 관계 (결정 64)
    starts_at?: string
    note?: string
    // 학생 없는 일정의 나이스 한 줄 (F9-a2-①a) — 중분류는 종류가 하나면 서버가 채운다. neis_type · neis_line ""는 비우기, minutes · headcount null은 비우기
    neis_group?: string
    neis_type?: string
    minutes?: number | null
    headcount?: number | null
    neis_line?: string
}

// 일정 '완료' 칸이 보내는 나이스 칸만 (ScheduleRow → 홈 · 월간 화면이 status: "done"과 함께 PATCH)
export type ScheduleNeisFields = Pick<ScheduleUpdate, "neis_group" | "neis_type" | "minutes" | "headcount" | "neis_line">

export type ScheduleItemOut = {
    id: number
    kind: ScheduleKind
    relation: ScheduleRelation | null  // 내담자별 일정의 관계 (결정 64)
    title: string | null            // 프로그램별 · 행정 업무 · 기타의 이름
    student: StudentBrief | null
    assessment_name: string | null
    assessment_id: string | null     // 재검사 줄의 '검사 시작' 링크 (4-7)
    starts_at: string
    ends_at: string | null
    note: string | null
    status: string                  // planned | done (취소한 것은 보내지 않는다)
    source: string                  // manual | retest_rule
    done_at: string | null          // 완료한 시각 — 일정 화면의 '지난 일정' 칸이 오늘 완료한 줄을 흐리게 남긴다(F1 ⑪ · 결정 60). 예정이면 null
    // 학생 없는 일정(학급 검사 · 연계 회의 · 행정 업무)의 나이스 한 줄 (F9-a2-①a, 결정 40) — 완료할 때 적는다. 학생 일정 · 기타는 늘 null
    neis_group: string | null       // 나이스 중분류
    neis_type: string | null        // 나이스 상담구분
    minutes: number | null          // 걸린 시간(분)
    headcount: number | null        // 상담인원(명)
    neis_line: string | null        // 나이스 상담내용 한 줄
    note_id: number | null          // 짝이 되는 상담일지 (결정 64) — 없으면 아직 안 쓴 일정
}

// 달력에 표시할 공휴일 하루 (F25-c, 결정 144). 서버가 규정의 규칙과 data/holidays.json으로 계산해 준다
export type HolidayOut = {
    date: string                    // 2026-10-03
    name: string                    // 개천절, 대체 휴일. 빈 글자면 이름 없이 쉬는 날로만 표시한다(설날과 추석의 앞뒤 날)
}

export type MemoOut = {
    id: number
    content: string
    done_at: string | null          // null = 아직 안 함
    created_at: string
}

export type DashboardCounts = {
    suicide_outside: number         // 진행 중 케이스가 없는 내 학생 중 자살위험 — 표에서 진행 중 바로 뒤로 앞당긴 줄 (F4-2)
    priority_outside: number        // 같은 자리의 우선관리군(자살위험이 아닌)
    unacked_alerts: number         // 아직 확인하지 않은 알림 전체 수 ('미확인 N' 배지)
    newest_unacked_id: number | null // 가장 최근 미확인 알림 번호 (폴링 비교용)
}

export type DashboardOut = {
    today: string                   // "2026-10-22" (한국 날짜)
    counts: DashboardCounts
    banner: CrisisBanner | null
    students: DashboardStudentRow[]
    alerts: AlertRowOut[]     // 최근 것부터, 최대 20건 — 전체는 머리말 알림 창(F2)
    overdue: ScheduleItemOut[]      // 지난 일정 — 학생 일정만, 오늘 0시 전 · 2주 안 · 아직 예정(4-7) + 오늘 완료한 것(status done, 흐리게 — F1)
    schedule: ScheduleItemOut[]     // 오늘 · 내일, 시각순 — 홈은 오늘만 줄로, 내일은 수만 센다 (F1)
    later: ScheduleItemOut[]        // 모레부터 앞으로 잡힌 것 전부(취소 빼고), 시각순 — 홈은 '이번 주 남은 일정' 수만 센다 (F1)
    memos: MemoOut[]                // 아직 안 한 것부터
}

// PATCH /api/memos/{id}로 보내는 모양 (schemas/memo.py의 MemoUpdate). 보낸 칸만 바뀐다
export type MemoUpdate = {
    content?: string
    done?: boolean
}

// ── 위기 알림: POST /api/alerts/{id}/ack · GET /api/alerts/pending · GET /api/alerts (schemas/alert.py) ──

export type AlertAckOut = {
    id: number
    acknowledged_by: number
    acknowledged_by_name: string
    acknowledged_at: string
    already_acknowledged: boolean   // 이미 확인된 알림이었으면 true (사람 · 시각은 처음 것 그대로)
}

// 머리말 알림 창 (F2): 미확인 전부(처음 열 때만) + 확인한 알림 한 장(20건), '더 보기'는 before로 이어서
export type AlertListOut = {
    unacked: AlertRowOut[]
    acked: AlertRowOut[]
    more: boolean                   // 더 오래된 확인한 알림이 있나 — '더 보기'
}

// 새 알림 폴링: 수와 번호만 (내용은 대시보드를 다시 받을 때)
export type PendingAlerts = {
    unacked: number
    crisis_unacked: number
    newest_crisis_id: number | null
    newest_unacked_id: number | null
    backup_attention: BackupAttention // 헤더 이름 옆 표시(F5-2b, 결정 46) — 백업에 문제가 있을 때만
}

// 백업 표시 (schemas/backup.py의 attention): backup = 백업 확인 필요 · db = 기록 파일(DB) 이상 · null = 없음
export type BackupAttention = "backup" | "db" | null

// GET · POST /api/backup의 응답 (schemas/backup.py의 BackupStatusOut, F5-2) — 경로 · 파일 이름 · 키는 오지 않는다
export type BackupStatus = {
    last_at: string | null      // 마지막 백업 시각 "2026-10-30T09:02:13"(한국 시간) — 없으면 아직 백업이 없거나, 지금 백업 폴더를 볼 수 없다(그때는 failure에 까닭)
    running: boolean            // 백업 중(서버가 막 켜져 첫 시도가 끝나기 전도)
    failed_at: string | null    // 마지막 백업 뒤에 실패했으면 그 시각
    failure: string | null      // 그 까닭과 할 일 한 줄(상담사용 — 서버가 정한 글 그대로)
    attention: BackupAttention
}

// 전교생 명단의 한 줄 (schemas/student.py의 RosterItem, 4-9-b) — 누구인지 · 자리 · 담당만. 관심군 · 위험 · 동의는 오지 않는다(열람 기록 없는 명단, F4-1).
// 학급 실시의 반 명단, 등록 화면의 자리 확인(F18-g)에 쓴다
export type RosterItem = {
    id: number
    display_code: string            // '2-1-07'
    name: string
    grade: number
    class_no: number                // 학년 · 반으로 거를 때
    counselor_name: string | null   // 담당 상담사 이름(내 이름). null = 담당 없음(명단에만 있다) — 등록하거나 접수 · 검사 · 일정을 시작하면 내 학생 (결정 17 · 93). 다른 계정의 학생은 오지 않는다 (F25-j)
    is_mine: boolean
    status: StudentStatus           // 학적 (F25-m): 명단은 재학 중인 학생만 오지만, 지난 학생까지 받으면(past) '전출' 같은 값이 온다
}

// 학생 한 명 등록 (schemas/student.py의 StudentCreate, F18-g): 이름 · 자리는 꼭, 학생 정보의 칸(StudentIntake)은 선택. 학년도는 등록 화면에서 고른 값(비우면 올해), 생년월일은 선택
export type StudentCreate = StudentIntake & {
    name: string
    grade: number
    class_no: number
    number: number
    school_year?: number
    birth_date?: string | null       // "2013-04-02"
}

// 등록 · 고치기 응답 (schemas/student.py의 StudentDetail)
export type StudentDetail = StudentBrief & {
    school_year: number
    class_no: number
    number: number
    birth_date: string | null
    consent_by: ConsentBy | null        // 동의자 (P5-6) — 동의일은 StudentBrief.consent_at
    counselor_name: string | null
    is_mine: boolean
    phone: string | null                // 연락처 묶음 (F9-a2-②) — 비어 있으면 null · 빈 목록
    guardians: Guardian[]
    agencies: Agency[]
    gender: "M" | "F" | null     // 성별 (결정 65)
    memo: string | null             // 학생 메모
    recording_consent_at: string | null    // 보호자 녹음 동의일 (F12, 가이드 p.18) — null = 확인 전
    recording_consent_note: string | null
    ended_on: string | null         // 전출일, 졸업일처럼 학적이 바뀐 날 (F25-m). 재학이면 늘 null, 날짜를 모르면 비어 있을 수 있다
    enrollments: EnrollmentLine[]   // 학적 이력, 늦은 학년도부터 (F25-o): 학생 정보 창이 두 줄 이상일 때 보여 주고, 잘못 생긴 줄을 지운다
}

// CSV 일괄 등록 결과 (schemas/student.py의 CsvResult). conflicts = 넣지 않고 알리는 줄. kind가 까닭이다 (F25-n):
// seat 이미 있는 자리인데 이름이 다르다(다른 계정의 학생이 앉은 자리면 existing_name이 null), previous_name 지난해 자리(previous_code)의 학생 이름(existing_name)이 다르다,
// moved 그 학생이 이미 다른 자리(previous_code)로 이어져 있다, occupied 새 자리에 같은 이름으로 등록한 학생이 있어 잇지 못한다
export type CsvConflict = {
    line: number; display_code: string; name: string; existing_name: string | null
    kind: "seat" | "previous_name" | "moved" | "occupied"; previous_code: string | null
}
// 같은 학생인지 상담사가 고르는 줄과 그 후보 (F25-n): 이전 자리로 잇지 못했는데 이름이 같은 지난해 학생이 있다. leaving = 새 명단에 없어 졸업으로 바뀔 학생이기도 하다
export type CsvCandidate = { id: number; name: string; display_code: string; status: StudentStatus; leaving: boolean }
export type CsvPending = { line: number; name: string; display_code: string; candidates: CsvCandidate[] }
export type CsvResult = {
    school_years: number[]          // 줄들이 실제로 들어가는 학년도, 작은 것부터. 학년도 칸에 다른 해를 적은 명단이면 화면에서 고른 해와 다르다 (F25-n)
    added: number
    skipped: number                 // 같은 자리 · 같은 이름 — 이미 있는 학생
    conflicts: CsvConflict[]
    linked: number                  // 지난해 학생과 이어 새 자리로 옮긴 줄 (F25-n, 결정 154). 학생은 같은 학생으로 남고 기록이 이어진다
    to_confirm: CsvPending[]        // 세어 보기에서만: 같은 학생인지 골라야 하는 줄
    graduating: { school_year: number; grade: number; count: number } | null   // 세어 보기에서만: 새 명단에 없는 지난해 맨 위 학년의 학생 수
    graduated: number               // 올릴 때 졸업으로 적은 학생 수
}

// ── 다른 기기에서 실시 (F6, schemas/remote.py) ──

// GET · POST /api/runs/{id}/code — 코드와 진행 상태 (상담사 화면이 3초마다 받는다)
export type RunCodeOut = {
    code: string            // 6자리
    expires_at: string      // 한국 시간. 지나면 못 연다
    opened_at: string | null    // 학생 기기가 연 시각
    finished_at: string | null  // 제출했으면 그 시각
    seen_count: number
    item_count: number
}

// POST /api/go — run: 학생 기기의 실시 토큰 / class: 학급 세션(F7) — 번호를 고른 뒤 토큰을 받는다
export type GoOut = {
    kind: "run" | "class"
    access_token: string | null
    token_type: string
    expires_at: string | null
    class_label: string | null      // "2학년 1반"
    assessment_name: string | null
    numbers: { number: number; status: "none" | "joined" | "done" }[] | null  // 출석번호와 상태 — 이름은 없다
}

// ── 학급 실시 (F7, schemas/classroom.py) ──

export type SessionCreate = { assessment_id: string; grade: number; class_no: number; student_ids?: number[] }   // student_ids: 반의 일부만 실시할 때 그 학생들 (F25-i). 비우면 반 전체

export type SessionRow = {
    number: number
    name: string
    student_id: number
    run_id: number | null
    status: "none" | "joined" | "done"   // 안 함, 답하는 중, 제출
    seen_count: number
    total_score: number | null
    band_label: string | null
}

export type SessionOut = {
    id: number
    code: string
    assessment_id: string
    assessment_name: string
    school_year: number
    grade: number
    class_no: number
    label: string           // "2학년 1반". 일부만 고른 세션이면 "2학년 1반 3명"
    expires_at: string
    closed_at: string | null
    item_count: number
    rows: SessionRow[]
    joined: number
    done: number
}

export type SessionBrief = { id: number; label: string; assessment_name: string; code: string; done: number; total: number }

// 실적 내보내기 (F9-b, 결정 56): 나이스 업로드 파일의 줄 — schemas/exports.py
export type NeisRow = {
    key: string                    // "note:12" · "schedule:7"
    held_at: string
    who: string                    // 학생 본인 · 보호자 · 교사 · 프로그램 · 행정 업무
    student_label: string | null   // '강하루 2-1-07' 또는 일정 제목 — 상담사 화면에만, 파일엔 없다
    category: string | null
    group: string | null
    neis_type: string | null
    headcount: number | null
    school_year: number
    grade: number | null
    gender: string | null
    title: string | null           // '20261029_1' — 파일을 한 번 만들면 고정
    line: string | null            // 적은 한 줄 또는 자동 문장
    auto: boolean
    minutes: number | null
    method: string
    uploaded_at: string | null
    issues: string[]               // 비어 있으면 올릴 줄, 아니면 채울 까닭(상담구분 · 걸린 시간 · 중분류 · 상담인원 · 한 줄에 이름)
    case_id: number | null
    student_id: number | null
    note_id: number | null
    schedule_id: number | null
}
export type NeisList = { rows: NeisRow[]; ready: number; fill: number; uploaded: number }
// 학교 설정 (F14-a, 결정 78) — schemas/settings.py. 학교 공용(이름 · Wee 설치 · 2학기 시작일 'MM-DD' · 교시 시각) + 내 나이스 값(상담분류 · 상담사소속) + 보기(가이드 p.129)
// 직인 그림의 사실 (F25-q, 결정 157): 종류, 크기(바이트), 올린 때와 사람. 그림 바이트는 fetchSeal이 따로 받는다. 올린 그림이 없으면 학교 설정의 seal이 null이다
export type SealMeta = { content_type: string; size: number; uploaded_at: string; uploaded_by: string | null }
export type SchoolSettings = { name: string; wee: string; second_term_from: string; periods: string[]; updated_at: string | null; updated_by: string | null; seal: SealMeta | null }
export type MySettings = { neis_category: string; neis_affiliation: string }
export type SettingsOut = { school: SchoolSettings; me: MySettings; options: { category: string[]; wee: string[]; affiliation: string[] } }

// 검사 등록기 (F11, 결정 79) — schemas/registry.py. 양식 값(기본 정보 · 보기 · 문항 · 채점 · 사용권 · 공개 범위 · 상태)과 목록, 엑셀 가져오기 결과
export type RegistryOption = { value: number; label: string }
export type RegistryItemIn = { text: string; reverse: boolean; crisis_min: number | null }   // crisis_min: 위기 문항이면 알림을 내는 최소 응답 값, 아니면 null
export type RegistryBand = { min: number; max: number; label: string; guidance: string }
export type RegistryStatus = "draft" | "active" | "retired"
export type LicenseSource = "own" | "public" | "permitted"   // 학교 자체 제작 · 공개 척도 · 저자 · 출판사 서면 허락 — 등록할 수 있는 검사는 이 셋뿐(결정 80)
export type RegistryIn = {
    name: string; full_name: string | null; topic: string | null; target: string | null; minutes: number | null; instruction: string
    scale: RegistryOption[]; items: RegistryItemIn[]; bands: RegistryBand[]; cutoff: number | null; cutoff_note: string | null
    missing: { method: "none" | "prorate"; max_missing: number | null; source: string }
    license: { source: LicenseSource | null; basis: string; confirmed: boolean }   // 출처 종류(결정 80) · 근거 · 확인
    visibility: "private" | "shared"; status: RegistryStatus
}
export type RegistryOut = Omit<RegistryIn, "items" | "visibility" | "status"> & {
    id: string; items: (RegistryItemIn & { no: number })[]; visibility: string; status: RegistryStatus; version: string
    owner_name: string | null; mine: boolean; run_count: number; locked: boolean; created_at: string
}
export type RegistryList = {
    builtin: { id: string; name: string; full_name: string | null; topic: string | null; target: string | null; item_count: number; has_crisis_item: boolean; printable: boolean; interview_sheet: boolean; status: string }[]
    registered: { id: string; name: string; topic: string | null; item_count: number; has_crisis_item: boolean; owner_name: string | null; mine: boolean; visibility: string; status: RegistryStatus; run_count: number; created_at: string }[]
}
export type ImportResult = { name: string | null; full_name: string | null; topic: string | null; target: string | null; minutes: number | null; instruction: string | null; scale: RegistryOption[]; items: RegistryItemIn[]; notes: string[] }
export type NeisQuery = { start?: string; end?: string; pending: boolean }

// 상담관리대장 (F9-b-②, 결정 41 · 56): 한국청소년정책연구원 양식의 줄 — schemas/exports.py LedgerRowOut
export type LedgerRow = {
    no: number
    held_at: string
    minutes: number | null
    title: string | null          // NEIS 상담제목 — 나이스 파일을 만들기 전엔 null
    student_id: number
    case_id: number | null
    case_no: string | null
    seat: string                  // 그날의 학년-반 '2-1' — 서식의 '(학교)-학년-반'
    student_name: string
    group: string | null
    neis_type: string | null
    opinion: string | null        // 상담의견 — 나이스 한 줄 또는 자동 문장
    plan: string | null           // 조치계획 — 다음 계획
    target: string                // 학생 · 보호자 — 양식의 '더 보일 수 있는 칸'(F9-b-④)
    method: string                // 대면 · 비대면(전화) · 비대면(온라인)
}
export type LedgerOut = { rows: LedgerRow[]; title: string; ledger_until: string | null }

// 검사 결과 파일 · 실적 집계 (F9-c, 결정 81)
export type ResultRow = {
    no: number; run_id: number; administered_on: string; student_id: number; seat: string; student_name: string; assessment_name: string
    mode: string; total_score: number | null; prorated: boolean; band_label: string | null; crisis: boolean
}
export type ResultsOut = { rows: ResultRow[]; title: string; unfinished: number }
export type SummaryLine = { category: string | null; group: string | null; neis_type: string | null; count: number; headcount: number; minutes: number }
export type SummaryOut = {
    title: string; lines: SummaryLine[]; total: SummaryLine; student_sessions: number; guardian_sessions: number; students: number; uploaded: number; fill: number
    assessments: { name: string; count: number; crisis: number }[]; external: number; drawings: number   // drawings: 그림검사 기록 수 (F18-d)
}

// 학생별 상담기록 · 상담 사실 확인서 (F9-b-③, 결정 76) — schemas/exports.py
export type RecordStudent = {
    id: number
    name: string
    display_code: string
    seat: string                  // '2-1'
    school_year: number
    gender: string | null
    birth_date: string | null
    counselor_name: string | null
}
export type RecordCase = {
    id: number
    case_no: string | null
    status: string
    opened_at: string
    closed_at: string | null
    summary: string | null
    formulation: Formulation | null
}
export type RecordNote = {
    id: number
    case_id: number | null
    session_no: number | null     // 학생 회기만, 케이스마다 1부터
    held_at: string
    minutes: number | null
    kind: NoteKind
    target: string                // 서식 4 상담대상: 본인 · 보호자 · 담임교사 · 기타
    method: string                // 서식 4 상담방법: 대면 · 비대면(전화) · 비대면(온라인)
    group: string | null
    neis_type: string | null      // 서식 4 '상담영역' 자리에 그대로(매핑하지 않음)
    topic: string | null
    content: string
    next_plan: string | null
    pre_intake: boolean
    author: string | null
}
export type RecordOut = { student: RecordStudent; cases: RecordCase[]; notes: RecordNote[]; start: string | null; end: string | null }
export type CertificateSession = { held_at: string; minutes: number | null; kind: NoteKind; target: string; neis_type: string | null }
export type CertificateOut = { student: RecordStudent; sessions: CertificateSession[]; counts: Record<string, number>; types: string[]; start: string; end: string }


// 문서 양식 (F9-b-④, 결정 77) — services/forms.py의 spec 모양. 대장 · 기록 · 확인서의 칸 이름 · 순서 · 보임 · 빈 칸 · 문구. 나이스 파일은 양식이 없다
export type FormKind = "ledger" | "record" | "certificate"
export type FormField = { source: string | null; label: string; show: boolean; over: string | null }   // source null = 직접 적는 빈 칸, over = 대장의 윗줄 묶음
export type FormGroup = { key: string; label: string | null; fields: FormField[] }                    // label null = 묶음 제목을 찍지 않는다
export type FormSpec = { title: string; groups: FormGroup[]; texts: Record<string, string> }
export type FormSource = { label: string; about: string; group: string; wide: boolean }                // 자료 칸 설명 — 편집 화면
export type FormOut = {
    kind: FormKind
    spec: FormSpec
    is_default: boolean           // 고친 줄이 없다 = 공식 양식 그대로
    basis: string                 // 공식 근거
    updated_at: string | null
    updated_by: string | null     // 마지막으로 고친 상담사
    sources: Record<string, FormSource>
    text_labels: Record<string, string>
}

// 첫 등록 · 상담사 계정 (F16, 결정 85 — schemas/accounts.py)
export type SetupState = { needed: boolean; school: string }
export type SetupIn = { school_name: string; email: string; name: string; password: string }
export type SetupOut = { ok: boolean; recovery_code: string | null }
export type CounselorRow = { id: number; email: string; name: string; role: string; created_at: string | null }
export type CounselorCreateIn = { email: string; name: string; role: "counselor" | "admin"; password: string }

// 이 PC의 이음노트 (F16-b, 결정 85 — schemas/system.py): 설치형에서 학교 바꾸기 · 받기 작업의 진행
export type JobState = { running: boolean; progress: number | null; message: string; error: string; done: boolean; target: string }
export type SchoolRow = { slug: string; name: string; created_at: string; current: boolean }
export type ModelRow = { key: string; label: string; desc: string; size: number; ram: number; ready: boolean; selected: boolean; file?: string | null }   // AI · 음성 인식 모델 한 줄 (F16-d)
export type SystemState = {
    installed: boolean
    school: { slug: string; name: string; lan: boolean; port: number } | null
    lan_url: string | null
    ram_gb: number | null   // 이음노트가 도는 PC의 램(GB) — 모델 표가 '램 부족'을 알린다 (F20-c)
    stt: { model: string; ready: boolean; selected: string; models: ModelRow[]; job: JobState }
    ai: { bundled: boolean; running: boolean; loading: boolean; error: string; selected: string | null; engine_on: boolean; models: ModelRow[]; ready: boolean; model: string; reason: string | null; job: JobState }
}

// 백업 · 복원 (F16-c, 결정 86)
export type BackupFileRow = { name: string; at: string; kind: string; size: number }
export type BackupsOut = { folder: string; default: boolean; drives: { drive: string; label: string }[]; files: BackupFileRow[] }
export type RestoreOut = { slug: string; name: string; restarting: boolean }

// 인쇄할 범위 (F22-j): 케이스와 학생 화면의 '인쇄' 버튼의 창에서 고른 기간. null이면 전체
export type PrintSpan = { start: string; end: string } | null
