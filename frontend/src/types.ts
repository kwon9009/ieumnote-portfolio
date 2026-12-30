// 백엔드 스키마(backend/app/schemas)와 같은 모양

export type TokenOut = {
    access_token: string
    token_type: string
}

export type CounselorOut = {
    id: number
    email: string
    name: string
    role: string
    has_pin: boolean
}

// 잠금 토큰. 같은 브라우저에서 PIN으로 풀 때 보낸다
export type LockOut = { lock_token: string; has_pin: boolean }

export type RiskLevel = "crisis" | "elevated" | "watch" | "none"
export type CaseStatus = "open" | "monitoring" | "closed"

export type CaseSummary = {
    id: number
    status: CaseStatus
    risk_level: RiskLevel
    opened_at: string // "2026-05-12T00:00:00"
}

// general: 일반관리군, priority: 우선관리군
export type ConcernGroup = "general" | "priority"
export type ConsentBy = "student" | "guardian" // 학생 본인 | 보호자

export type StudentListItem = {
    id: number
    display_code: string // 학년-반-번호. 예: "2-1-07"
    name: string
    grade: number
    school_year: number
    gender: "M" | "F" | null
    concern_group: ConcernGroup | null
    suicide_risk: boolean
    consent_at: string | null // null이면 확인 전
    under_14: boolean
    status: StudentStatus
    latest_case: CaseSummary | null // 케이스가 한 번도 없던 학생은 null
    latest_run: LatestRunOut | null
    last_note_at: string | null
    next_schedule_at: string | null
    enrollments: EnrollmentLine[] // 최근 학년도부터
}

// 학생 한 명에 학년도마다 한 줄
export type EnrollmentLine = {
    school_year: number
    display_code: string // 예: "1-3-04"
    status: StudentStatus
    ended_on: string | null // 전출일, 졸업일
}

export type NoteKind = "student" | "guardian" | "teacher" | "other"
export type NoteMethod = "in_person" | "phone" | "online"

// 서버의 data/neis_types.json
export type NeisTypes = {
    methods: Record<NoteMethod, string>
    kinds: Record<NoteKind, { category: string | null; group: string | null; types: string[] }>
    tree: Record<string, Record<string, string[]>> // 대분류 > 중분류 > 상담구분
    schedule_kinds: Partial<Record<ScheduleKind, { groups: string[]; default: string | null }>>
}

export type NoteOut = {
    id: number
    held_at: string // 한국 시간. 예: "2026-07-22T15:00:00"
    kind: NoteKind
    content: string
    next_plan: string | null
    method: NoteMethod
    minutes: number | null // 분
    neis_type: string | null
    neis_line: string | null // null이면 내보낼 때 자동으로 만든다
    pre_intake: boolean // 케이스 없이 적은 기록
    discarded_at: string | null // 지우지 않은 일지는 null
    schedule_id?: number | null
    case_id?: number | null
    transcript_status?: TranscriptStatus | null
}

export type TranscriptStatus = "queued" | "running" | "done" | "failed" | "confirmed"
export type Speaker = "counselor" | "student" | "other"
export type Segment = {
    no: number
    start: number | null // 초. 직접 입력한 발화는 null
    end: number | null
    speaker: Speaker | null
    text: string
    flag: boolean // 확신이 낮아 확인이 필요한 구간
    done: boolean // 상담사가 확인했는지
}
export type TranscriptOut = {
    id: number
    source: "audio" | "typed"
    status: TranscriptStatus
    progress: number
    error: string | null
    file_name: string | null
    audio_available: boolean
    audio_seconds: number | null
    audio_deleted_at: string | null
    segments: Segment[]
    flags_left: number
    model_name: string | null
    transcribed_at: string | null
    confirmed_at: string | null
}
export type TranscriptPage = {
    note: { id: number; held_at: string; kind: NoteKind; content: string; case_id: number | null; pre_intake: boolean }
    session: number | null // 학생 상담의 회기 번호
    student: StudentBrief
    recording_consent_at: string | null // 보호자 녹음 동의일. null이면 올릴 수 없다
    engine: { available: boolean; model: string; reason: string | null }
    transcript: TranscriptOut | null
}

// label은 내장 모델의 이름(경량, 균형, 고성능)
export type AssistantStatus = { available: boolean; model: string; reason: string | null; label: string | null }
// 셋 중 하나로 대상을 정한다
export type DraftIn = { student_id?: number; case_id?: number | string; note_id?: number; memo: string; kind: NoteKind; neis_type: string | null }
export type DraftOut = { content: string; neis_line: string; sources: string[]; warnings: string[]; model: string; seconds: number }
export type AiSummaryOut = { summary: string; sources: string[]; warnings: string[]; model: string; seconds: number }

export type StudentStatus = "enrolled" | "transferred" | "on_leave" | "exempted" | "deferred" | "removed" | "withdrawn" | "expelled" | "graduated"

export type StudentBrief = {
    id: number
    display_code: string
    name: string
    grade: number
    concern_group: ConcernGroup | null
    suicide_risk: boolean
    consent_at: string | null
    under_14: boolean // 만 14세 미만이면 보호자의 동의가 필요하다
    status: StudentStatus
}

export type AgencyKind = "wee_center" | "mental_health" | "youth_center" | "hospital" | "protection" | "other"
export type Guardian = {
    relation: string
    name: string | null
    phone: string | null
}
export type Agency = {
    kind: AgencyKind
    name: string
    contact: string | null
    phone: string | null
    referred_on: string | null // 의뢰일. 예: "2026-06-30"
    note: string | null
}

export type StudentIntake = {
    concern_group?: ConcernGroup | null
    suicide_risk?: boolean
    consent_at?: string | null // 동의일과 동의자는 함께 보낸다
    consent_by?: ConsentBy | null
    phone?: string | null // 보낸 목록으로 바꾼다. 빈 목록이나 null이면 비운다
    guardians?: Guardian[]
    agencies?: Agency[]
    gender?: "M" | "F" | null
    memo?: string | null
    recording_consent_at?: string | null
    recording_consent_note?: string | null
}

// 보낸 칸만 바뀐다
export type StudentUpdate = StudentIntake & {
    name?: string
    grade?: number
    class_no?: number
    number?: number
    school_year?: number
    birth_date?: string | null
    status?: StudentStatus // 재학으로 바꾸면 ended_on을 비운다
    ended_on?: string | null
}

export type CaseUpdate = {
    risk_level?: RiskLevel
    status?: CaseStatus
    summary?: string
    formulation?: Formulation
}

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
    closed_at: string | null
    summary: string | null
    case_no: string | null // 예: "2026-001"
    formulation: Formulation | null
    student: StudentBrief
    notes: NoteOut[] // 최신순
    discarded_notes: NoteOut[] // 지운 일지(폐기 대기)
}

export type NoteCreate = {
    held_at: string // datetime-local의 값. 예: "2026-10-19T14:30"
    kind: NoteKind
    content: string
    next_plan: string | null
    method: NoteMethod
    minutes: number | null
    neis_type: string | null
    neis_line: string | null
}

// 검사 고르기 목록의 한 줄. 그림검사도 같은 모양으로 넣는다
export type AssessmentChoice = {
    id: string // 검사 id. 그림검사는 "drawing:htp"
    name: string
    group: string
    meta: string // 예: "9문항, 약 5분"
    crisis?: boolean
    words?: string // 이름과 주제 말고 더 찾아볼 글자(검사의 긴 이름)
}

export type AssessmentListItem = {
    id: string // 예: "phq_a"
    name: string // 예: "PHQ-A"
    full_name: string | null
    topic: string | null
    item_count: number
    minutes: number | null // 예상 소요 시간(분)
    has_crisis_item: boolean
    builtin: boolean
    printable: boolean
    interview: boolean // 상담사가 묻고 입력하는 면담형 검사
    interview_sheet: boolean
    supervised: boolean // 상담사 옆에서만 실시하는 검사
    source: string | null
    modes: ("onscreen" | "paper")[]
}


// 검사지의 배치표. 단위는 mm
export type SheetLayout = {
    assessment_id: string
    name: string
    title: string
    instruction: string
    footer: string // 출처와 검사지 버전
    page_width: number
    page_height: number
    // 귀퉁이 마커 네 개(6x6, 1이 검정)
    markers: { id: number; x: number; y: number; size: number; bits: number[][] }[]
    options: { value: number; label: string; x: number }[] // x는 동그라미의 중심
    bubble_radius: number
    text_x: number
    text_width: number
    header_top: number
    header_height: number
    row_height: number
    row_top: number
    items: { no: number; text: string; y: number }[] // y는 줄의 중심
    template_version: number
}

export type InterviewSheetData = {
    assessment_id: string
    title: string
    gate: string
    gate_options: string[]
    gate_note: string // 어느 답일 때 아래 문항에 답하는지
    // followup: 그 보기를 골랐을 때 덧붙여 적는 질문
    items: { no: number; text: string; options: { label: string; followup: string | null }[] }[]
    source: string
}

// read: 하나만 표시, blank: 표시 없음, unclear: 둘 이상 표시
export type ScanAnswer = { no: number; value: number | null; status: "read" | "blank" | "unclear"; fills: number[] }

export type ScanResult = {
    assessment_id: string
    answers: ScanAnswer[]
    image: string // 평평하게 편 검사지(JPEG, base64)
    width: number
    height: number
    marks: { no: number; value: number; x: number; y: number; r: number }[] // 동그라미의 위치(픽셀)
}

// 종이 입력, 1:1 화면, 학급
export type RunMode = "paper" | "onscreen" | "class"

export type RunOut = {
    id: number
    student_id: number
    assessment_id: string
    mode: RunMode
    started_at: string
    finished_at: string | null // null이면 제출 전
}

export type RunFormItem = {
    no: number
    text: string
    options?: { value: number; label: string }[] | null // 이 문항에만 쓰는 보기. 없으면 RunForm.options
    followup?: { values: number[]; label: string } | null // values 중 하나를 고르면 한 줄을 더 적는다
}

export type RunForm = {
    run_id: number
    instruction: string
    options: { value: number; label: string }[]
    items: RunFormItem[]
    // 이미 저장한 답. 새로고침한 뒤 이어서 답할 때 쓴다
    answers: { no: number; value: number | null; skipped: boolean; note: string | null }[]
    // 문항보다 먼저 묻는 질문
    gate?: { text: string; continue_values: number[]; value: number | null } | null
}


export type RunItemStatus = "answered" | "skipped" | "unanswered"

export type PastChoice = {
    value: number | null
    label: string | null // 예: "며칠 동안". 건너뛰었으면 null
    skipped: boolean
    at: string | null
}

export type RunItemOut = {
    no: number
    text: string
    crisis_item: boolean
    status: RunItemStatus
    value: number | null
    label: string | null
    score: number | null
    group: string | null // 여러 진술이 한 문항인 묶음(CATS-2 9번 등)
    counted: boolean // 점수가 총점에 들어갔는지
    risk: boolean // 위험 구분을 높이는 응답
    note: string | null
    answered_at: string | null
    history: PastChoice[] // 바뀌기 전 답(먼저 고른 것부터)
}

export type RunGate = {
    text: string
    status: "answered" | "unanswered"
    value: number | null
    label: string | null
    answered_at: string | null
    history: PastChoice[]
}

// crisis: 위기 응답, check: 위기 문항을 건너뛰었거나 답을 바꿈
export type AlertLevel = "crisis" | "check"

export type AlertOut = {
    id: number
    item_no: number | null
    source: string // "assessment_item"(위기 응답) | "crisis_item_skipped"(건너뜀)
    level: AlertLevel
    answer_changed: boolean
    detail: string // 알림을 만들 때의 답. 예: "PHQ-A 9번 문항, 며칠 동안 (1점)"
    created_at: string
    acknowledged_by: number | null
    acknowledged_by_name: string | null
    acknowledged_at: string | null
    // 이어서 할 면담 검사
    next_interview: { assessment_id: string; name: string; run_id: number | null; band_label: string | null; administered_on: string | null } | null
}

export type RunDetail = {
    id: number
    student: StudentBrief & { case_id: number | null }
    // cutoff: 절단점, scoring: 채점 방식
    assessment: { id: string; name: string; full_name: string | null; version: string; cutoff: number | null; scoring: "sum" | "category"; source: string | null }
    mode: RunMode
    started_at: string
    finished_at: string | null
    total_score: number | null // 제출 전이거나 계산할 수 없으면 null
    max_score: number | null
    total_prorated: boolean // 건너뛴 문항이 있어 비례 환산한 총점
    band_label: string | null // 예: "중간 수준"
    band_guidance: string | null // 예: "상담 개입 검토 (절단점 10 이상)"
    cutoff_note: string | null
    crisis_flag: boolean // 마지막 답을 기준으로 한 위기 여부
    items: RunItemOut[]
    gate: RunGate | null
    stopped: boolean // 먼저 묻는 질문에서 끝난 실시
    alerts: AlertOut[]
}


export type RunSummary = {
    id: number
    assessment: { id: string; name: string; full_name: string | null; version: string; cutoff: number | null; scoring: "sum" | "category"; source: string | null }
    mode: RunMode
    started_at: string
    finished_at: string | null
    total_score: number | null
    max_score: number | null
    total_prorated: boolean
    band_label: string | null
    crisis_flag: boolean
    alert_level: AlertLevel | null // 알림 가운데 가장 무거운 상태
    alert_items: number[] // 알림이 있는 문항 번호
    seen_count: number // 답했거나 건너뛴 문항 수
    item_count: number
}

export type ScaleScore = { scale: string; value: string }

export type ExternalResult = {
    id: number
    student_id: number
    test_name: string // 예: "MMPI-A"
    administered_on: string // 실시일. 예: "2026-09-01"
    agency: string | null
    scores: ScaleScore[]
    summary: string | null
    recorded_by_name: string | null
    created_at: string
}

// 외부 검사 결과를 이어서 적을 때 다음 학생에게 넘기는 값
export type ExternalPreset = Pick<ExternalResult, "test_name" | "administered_on" | "agency">

export type ExternalResultIn = {
    test_name: string
    administered_on: string
    agency: string | null
    scores: ScaleScore[]
    summary: string | null
}

export type DrawingKind = "htp" | "kfd"
export type DrawingLayout = "combined" | "separate" | "single" // 통합형(한 장), 개별형(장마다), 한 장
export type DrawingPart = "combined" | "house" | "tree" | "person1" | "person2" | "family"
export type DrawingImageMeta = { id: number; part: DrawingPart; content_type: string; size: number; created_at: string }
export type DrawingRecord = {
    id: number
    student_id: number
    kind: DrawingKind
    tested_on: string
    minutes: number | null
    layout: DrawingLayout
    inquiry: Partial<Record<DrawingPart, string>>
    observation: string | null
    opinion: string | null
    images: DrawingImageMeta[]
    recorded_by_name: string | null
    created_at: string
    updated_at: string | null
}
export type DrawingRecordIn = Pick<DrawingRecord, "kind" | "tested_on" | "minutes" | "layout" | "inquiry" | "observation" | "opinion">

export type StudentRuns = {
    student: StudentBrief & { case_id: number | null }
    runs: RunSummary[] // 최근에 시작한 것부터
    external_results: ExternalResult[]
    drawing_records: DrawingRecord[]
}

// value와 skipped 중 하나만 보낸다
export type AnswerIn =
    | { value: number; note: string }
    | { skipped: true; note: string }

// 보낸 칸만 바뀐다. null은 그대로 두고, 비우려면 ""을 보낸다
export type NoteUpdate = {
    held_at?: string
    kind?: NoteKind
    content?: string
    next_plan?: string | null
    method?: NoteMethod
    minutes?: number | null
    neis_type?: string | null
    neis_line?: string | null
}


export type LatestRunOut = {
    id: number
    assessment_name: string
    total_score: number | null
    max_score: number | null
    band_label: string | null
    started_at: string
    finished_at: string | null
}

export type DashboardStudentRow = StudentListItem

export type AlertRowOut = {
    id: number
    student_id: number
    display_code: string
    name: string
    case_id: number | null
    run_id: number | null
    item_no: number | null
    source: string
    level: AlertLevel
    answer_changed: boolean
    detail: string
    created_at: string
    acknowledged_by_name: string | null
    acknowledged_at: string | null
}

export type CrisisBanner = { alert: AlertRowOut; more: number }

export type ScheduleKind = "student" | "program" | "admin" | "other" // 내담자별, 프로그램별, 행정 업무, 기타
export type ScheduleRelation = "student" | "guardian" | "teacher" | "other"
export type ScheduleStatus = "planned" | "done" | "cancelled"

export type ScheduleCreate = {
    kind: ScheduleKind
    relation?: ScheduleRelation | null
    starts_at: string // 한국 시간. 예: "2026-10-25T14:00"
    minutes?: number | null
    student_id: number | null
    title: string | null
    assessment_id: string | null
    note: string | null
    log?: LogCreate | null // 함께 보내면 완료된 일정이 된다
}

export type LogCreate = {
    content: string
    next_plan?: string | null
    method?: NoteMethod
    minutes?: number | null
    neis_type?: string | null
    neis_line?: string | null
}

// 보낸 칸만 바뀐다
export type ScheduleUpdate = {
    status?: ScheduleStatus
    relation?: ScheduleRelation
    starts_at?: string
    note?: string
    neis_group?: string
    neis_type?: string
    minutes?: number | null
    headcount?: number | null
    neis_line?: string
}

export type ScheduleNeisFields = Pick<ScheduleUpdate, "neis_group" | "neis_type" | "minutes" | "headcount" | "neis_line">

export type ScheduleItemOut = {
    id: number
    kind: ScheduleKind
    relation: ScheduleRelation | null
    title: string | null
    student: StudentBrief | null
    assessment_name: string | null
    assessment_id: string | null
    starts_at: string
    ends_at: string | null
    note: string | null
    status: string // planned | done
    source: string // manual | retest_rule
    done_at: string | null
    // 학생이 없는 일정에만 있다
    neis_group: string | null
    neis_type: string | null
    minutes: number | null
    headcount: number | null
    neis_line: string | null
    note_id: number | null // null이면 아직 일지가 없는 일정
}

export type HolidayOut = {
    date: string
    name: string // 이름을 적지 않는 날(설날과 추석의 앞뒤)은 빈 글자
}

export type MemoOut = {
    id: number
    content: string
    done_at: string | null
    created_at: string
}

export type DashboardCounts = {
    suicide_outside: number // 진행 중인 케이스가 없는 자살위험 학생
    priority_outside: number // 진행 중인 케이스가 없는 우선관리군 학생
    unacked_alerts: number
    newest_unacked_id: number | null // 폴링한 값과 비교한다
}

export type DashboardOut = {
    today: string
    counts: DashboardCounts
    banner: CrisisBanner | null
    students: DashboardStudentRow[]
    alerts: AlertRowOut[] // 최근 20건
    overdue: ScheduleItemOut[] // 지났는데 아직 예정인 일정과 오늘 완료한 일정
    schedule: ScheduleItemOut[] // 오늘과 내일
    later: ScheduleItemOut[] // 모레부터
    memos: MemoOut[]
}

export type MemoUpdate = {
    content?: string
    done?: boolean
}


export type AlertAckOut = {
    id: number
    acknowledged_by: number
    acknowledged_by_name: string
    acknowledged_at: string
    already_acknowledged: boolean // 이미 확인된 알림이면 true
}

export type AlertListOut = {
    unacked: AlertRowOut[]
    acked: AlertRowOut[]
    more: boolean
}

// 폴링용. 학생 정보는 없다
export type PendingAlerts = {
    unacked: number
    crisis_unacked: number
    newest_crisis_id: number | null
    newest_unacked_id: number | null
    backup_attention: BackupAttention
}

// backup: 백업 확인 필요, db: DB 파일 이상
export type BackupAttention = "backup" | "db" | null

export type BackupStatus = {
    last_at: string | null // 예: "2026-10-30T09:02:13". 아직 없으면 null
    running: boolean
    failed_at: string | null
    failure: string | null // 실패한 이유와 할 일
    attention: BackupAttention
}

export type RosterItem = {
    id: number
    display_code: string
    name: string
    grade: number
    class_no: number
    counselor_name: string | null // null이면 담당 없음
    is_mine: boolean
    status: StudentStatus
}

export type StudentCreate = StudentIntake & {
    name: string
    grade: number
    class_no: number
    number: number
    school_year?: number
    birth_date?: string | null
}

export type StudentDetail = StudentBrief & {
    school_year: number
    class_no: number
    number: number
    birth_date: string | null
    consent_by: ConsentBy | null
    counselor_name: string | null
    is_mine: boolean
    phone: string | null
    guardians: Guardian[]
    agencies: Agency[]
    gender: "M" | "F" | null
    memo: string | null
    recording_consent_at: string | null
    recording_consent_note: string | null
    ended_on: string | null
    enrollments: EnrollmentLine[]
}

// conflicts: 등록하지 못한 줄과 이유
export type CsvConflict = {
    line: number; display_code: string; name: string; existing_name: string | null
    kind: "seat" | "previous_name" | "moved" | "occupied"; previous_code: string | null
}
// 같은 학생인지 상담사가 골라야 하는 줄
export type CsvCandidate = { id: number; name: string; display_code: string; status: StudentStatus; leaving: boolean }
export type CsvPending = { line: number; name: string; display_code: string; candidates: CsvCandidate[] }
export type CsvResult = {
    school_years: number[] // 등록되는 학년도
    added: number
    skipped: number // 이미 있는 학생
    conflicts: CsvConflict[]
    linked: number // 지난해 학생을 새 자리로 옮긴 수
    to_confirm: CsvPending[] // 미리 보기에서만 채운다
    graduating: { school_year: number; grade: number; count: number } | null
    graduated: number
}


// 상담사 화면이 3초마다 조회한다
export type RunCodeOut = {
    code: string
    expires_at: string
    opened_at: string | null
    finished_at: string | null
    seen_count: number
    item_count: number
}

// run이면 실시 토큰을 받고, class면 출석번호를 고른 뒤에 받는다
export type GoOut = {
    kind: "run" | "class"
    access_token: string | null
    token_type: string
    expires_at: string | null
    class_label: string | null // 예: "2학년 1반"
    assessment_name: string | null
    numbers: { number: number; status: "none" | "joined" | "done" }[] | null
}


// student_ids를 비우면 반 전체
export type SessionCreate = { assessment_id: string; grade: number; class_no: number; student_ids?: number[] }

export type SessionRow = {
    number: number
    name: string
    student_id: number
    run_id: number | null
    status: "none" | "joined" | "done" // 안 함 | 답하는 중 | 제출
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
    label: string
    expires_at: string
    closed_at: string | null
    item_count: number
    rows: SessionRow[]
    joined: number
    done: number
}

export type SessionBrief = { id: number; label: string; assessment_name: string; code: string; done: number; total: number }

export type NeisRow = {
    key: string // 예: "note:12", "schedule:7"
    held_at: string
    who: string
    student_label: string | null
    category: string | null
    group: string | null
    neis_type: string | null
    headcount: number | null
    school_year: number
    grade: number | null
    gender: string | null
    title: string | null // 예: "20261029_1". 파일을 만들면 정해지고 바뀌지 않는다
    line: string | null
    auto: boolean
    minutes: number | null
    method: string
    uploaded_at: string | null
    issues: string[] // 나이스에 올릴 수 없는 이유. 비어 있으면 올릴 수 있다
    case_id: number | null
    student_id: number | null
    note_id: number | null
    schedule_id: number | null
}
export type NeisList = { rows: NeisRow[]; ready: number; fill: number; uploaded: number }
export type SealMeta = { content_type: string; size: number; uploaded_at: string; uploaded_by: string | null }
export type SchoolSettings = { name: string; wee: string; second_term_from: string; periods: string[]; updated_at: string | null; updated_by: string | null; seal: SealMeta | null }
export type MySettings = { neis_category: string; neis_affiliation: string }
export type SettingsOut = { school: SchoolSettings; me: MySettings; options: { category: string[]; wee: string[]; affiliation: string[] } }

export type RegistryOption = { value: number; label: string }
// crisis_min: 위기 알림을 만드는 최소 응답 값
export type RegistryItemIn = { text: string; reverse: boolean; crisis_min: number | null }
export type RegistryBand = { min: number; max: number; label: string; guidance: string }
export type RegistryStatus = "draft" | "active" | "retired"
export type LicenseSource = "own" | "public" | "permitted" // 학교 자체 제작 | 공개 척도 | 서면 허락
export type RegistryIn = {
    name: string; full_name: string | null; topic: string | null; target: string | null; minutes: number | null; instruction: string
    scale: RegistryOption[]; items: RegistryItemIn[]; bands: RegistryBand[]; cutoff: number | null; cutoff_note: string | null
    missing: { method: "none" | "prorate"; max_missing: number | null; source: string }
    license: { source: LicenseSource | null; basis: string; confirmed: boolean }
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

export type LedgerRow = {
    no: number
    held_at: string
    minutes: number | null
    title: string | null
    student_id: number
    case_id: number | null
    case_no: string | null
    seat: string // 예: "2-1"
    student_name: string
    group: string | null
    neis_type: string | null
    opinion: string | null
    plan: string | null
    target: string
    method: string // 대면, 비대면(전화), 비대면(온라인)
}
export type LedgerOut = { rows: LedgerRow[]; title: string; ledger_until: string | null }

export type ResultRow = {
    no: number; run_id: number; administered_on: string; student_id: number; seat: string; student_name: string; assessment_name: string
    mode: string; total_score: number | null; prorated: boolean; band_label: string | null; crisis: boolean
}
export type ResultsOut = { rows: ResultRow[]; title: string; unfinished: number }
export type SummaryLine = { category: string | null; group: string | null; neis_type: string | null; count: number; headcount: number; minutes: number }
export type SummaryOut = {
    title: string; lines: SummaryLine[]; total: SummaryLine; student_sessions: number; guardian_sessions: number; students: number; uploaded: number; fill: number
    assessments: { name: string; count: number; crisis: number }[]; external: number; drawings: number
}

export type RecordStudent = {
    id: number
    name: string
    display_code: string
    seat: string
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
    session_no: number | null // 학생 상담만 케이스마다 1부터 센다
    held_at: string
    minutes: number | null
    kind: NoteKind
    target: string // 본인, 보호자, 담임교사, 기타
    method: string
    group: string | null
    neis_type: string | null
    topic: string | null
    content: string
    next_plan: string | null
    pre_intake: boolean
    author: string | null
}
export type RecordOut = { student: RecordStudent; cases: RecordCase[]; notes: RecordNote[]; start: string | null; end: string | null }
export type CertificateSession = { held_at: string; minutes: number | null; kind: NoteKind; target: string; neis_type: string | null }
export type CertificateOut = { student: RecordStudent; sessions: CertificateSession[]; counts: Record<string, number>; types: string[]; start: string; end: string }


export type FormKind = "ledger" | "record" | "certificate"
// source가 null이면 직접 적는 빈 칸, over는 윗줄 제목
export type FormField = { source: string | null; label: string; show: boolean; over: string | null }
// label이 null이면 제목을 인쇄하지 않는다
export type FormGroup = { key: string; label: string | null; fields: FormField[] }
export type FormSpec = { title: string; groups: FormGroup[]; texts: Record<string, string> }
export type FormSource = { label: string; about: string; group: string; wide: boolean }
export type FormOut = {
    kind: FormKind
    spec: FormSpec
    is_default: boolean // 고친 적이 없는 양식
    basis: string // 근거가 되는 서식
    updated_at: string | null
    updated_by: string | null
    sources: Record<string, FormSource>
    text_labels: Record<string, string>
}

export type SetupState = { needed: boolean; school: string }
export type SetupIn = { school_name: string; email: string; name: string; password: string }
export type SetupOut = { ok: boolean; recovery_code: string | null }
export type CounselorRow = { id: number; email: string; name: string; role: string; created_at: string | null }
export type CounselorCreateIn = { email: string; name: string; role: "counselor" | "admin"; password: string }

export type JobState = { running: boolean; progress: number | null; message: string; error: string; done: boolean; target: string }
export type SchoolRow = { slug: string; name: string; created_at: string; current: boolean }
export type ModelRow = { key: string; label: string; desc: string; size: number; ram: number; ready: boolean; selected: boolean; file?: string | null }
export type SystemState = {
    installed: boolean
    school: { slug: string; name: string; lan: boolean; port: number } | null
    lan_url: string | null
    ram_gb: number | null // GB
    stt: { model: string; ready: boolean; selected: string; models: ModelRow[]; job: JobState }
    ai: { bundled: boolean; running: boolean; loading: boolean; error: string; selected: string | null; engine_on: boolean; models: ModelRow[]; ready: boolean; model: string; reason: string | null; job: JobState }
}

export type BackupFileRow = { name: string; at: string; kind: string; size: number }
export type BackupsOut = { folder: string; default: boolean; drives: { drive: string; label: string }[]; files: BackupFileRow[] }
export type RestoreOut = { slug: string; name: string; restarting: boolean }

export type PrintSpan = { start: string; end: string } | null
