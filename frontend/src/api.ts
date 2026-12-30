// 서버 API 호출. 토큰 저장과 오류 처리도 여기서 한다
import type { BackupsOut, CounselorCreateIn, CounselorRow, RestoreOut, SchoolRow, SetupIn, SetupOut, SetupState, SystemState, AiSummaryOut, AssistantStatus, DraftIn, DraftOut,
    AlertAckOut, AlertListOut, AnswerIn, AssessmentListItem, BackupStatus, CaseDetail, CaseUpdate, CounselorOut, CsvResult, DashboardOut, MemoOut, MemoUpdate, NeisTypes, NoteCreate,
    NoteOut, NoteUpdate, PendingAlerts, RosterItem, RunDetail, RunForm, RunMode, RunOut, ScheduleCreate, ScheduleItemOut, ScheduleUpdate,
    StudentCreate, StudentDetail, StudentListItem, StudentRuns, StudentUpdate, TokenOut, LockOut,
    TranscriptOut, TranscriptPage,
    LogCreate, ScanResult, SheetLayout, InterviewSheetData, ExternalResult, ExternalResultIn, RunCodeOut, GoOut, HolidayOut, SessionBrief, SessionCreate, SessionOut,
    DrawingImageMeta, DrawingPart, DrawingRecord, DrawingRecordIn,
    NeisList, NeisQuery, LedgerOut, ResultsOut, SummaryOut, RecordOut, CertificateOut, FormKind, FormOut, FormSpec, SettingsOut, SchoolSettings, MySettings,
    RegistryIn, RegistryOut, RegistryList, ImportResult,
} from "./types"
import { getTestRun } from "./testMode"

export const TOKEN_KEY = "ieumnote.token"
export const EMAIL_KEY = "ieumnote.email" // 다시 로그인할 때 비밀번호만 묻기 위해 저장한다

export function getSavedEmail(): string | null {
    return localStorage.getItem(EMAIL_KEY)
}

// apiFetch가 401을 받으면 보내는 이벤트. SessionExpired.tsx가 그 자리에 로그인 창을 띄운다
export const SESSION_EXPIRED_EVENT = "ieumnote:session-expired"

// 잠금 버튼을 누르면 보내는 이벤트
export const LOCK_EVENT = "ieumnote:lock"

export function lockScreen(): void {
    window.dispatchEvent(new Event(LOCK_EVENT))
}

// PIN으로 잠금을 풀 때 서버에 보내는 토큰. 이 브라우저에만 있어서 다른 PC에서는 PIN만으로 들어올 수 없다
export const LOCK_KEY = "ieumnote.lock"
export const LOCK_TICKET_EVENT = "ieumnote:lock-ticket" // 잠금 토큰을 받았을 때 보내는 이벤트
export type LockTicket = { token: string; has_pin: boolean }

export function getLockTicket(): LockTicket | null {
    try {
        const raw = localStorage.getItem(LOCK_KEY)
        const parsed = raw ? JSON.parse(raw) : null
        return parsed && typeof parsed.token === "string" ? { token: parsed.token, has_pin: parsed.has_pin === true } : null
    } catch {
        return null
    }
}

export function clearLockTicket(): void {
    localStorage.removeItem(LOCK_KEY)
}

// 로그인 토큰을 지우고 서버에서 잠금 토큰을 받는다. 받지 못하면 비밀번호로만 풀 수 있다
export function lockNow(reason: "idle" | "lock"): void {
    const token = getToken()
    clearToken()
    clearLockTicket()
    if (!token) {
        return
    }
    fetch("/api/auth/lock", { method: "POST", keepalive: true, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: JSON.stringify({ reason }) })
        .then(async (res) => {
            if (!res.ok) {
                return
            }
            const data: LockOut = await res.json()
            localStorage.setItem(LOCK_KEY, JSON.stringify({ token: data.lock_token, has_pin: data.has_pin }))
            window.dispatchEvent(new Event(LOCK_TICKET_EVENT))
        })
        .catch(() => undefined)
}

// 423(횟수 초과)이면 잠금 토큰을 지워 비밀번호를 묻게 한다
export async function unlockWithPin(pin: string): Promise<void> {
    const ticket = getLockTicket()
    if (!ticket) {
        throw new ApiError(401, "잠금 표가 없습니다. 비밀번호로 로그인하세요.")
    }
    const res = await fetch("/api/auth/unlock", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lock_token: ticket.token, pin }) })
    if (!res.ok) {
        if (res.status === 423) {
            clearLockTicket()
        }
        throw await failure(res)
    }
    checkRestored(res)
    const data: TokenOut = await res.json()
    saveToken(data.access_token)
    clearLockTicket()
    expiredWhileLoading = false
}
// 서버가 응답마다 붙이는 마지막 복구 시각. 처음 받은 값을 요청에 실어 보낸다
// 그사이 DB를 백업으로 되돌렸으면 서버가 409로 거절해서, 복구 전에 연 화면이 저장되지 않는다
const RESTORED_HEADER = "X-Ieumnote-Restored"
export const RESTORED_EVENT = "ieumnote:restored"
let screenMark: string | null = null
let openedBeforeRestore = false

export function screenBeforeRestore(): boolean {
    return openedBeforeRestore
}

// 복구 전에 연 화면이면 true
function checkRestored(res: Response): boolean {
    const served = res.headers.get(RESTORED_HEADER) // 서버가 꺼져 있으면 헤더가 없다
    if (served !== null && screenMark === null) {
        screenMark = served
    } else if (served !== null && served !== screenMark && !openedBeforeRestore) {
        openedBeforeRestore = true
        window.dispatchEvent(new Event(RESTORED_EVENT))
    }
    return openedBeforeRestore
}

let expiredWhileLoading = false // 화면을 불러오다가 만료됐는지. 다시 로그인한 뒤 새로 불러와야 한다

export function expiredDuringLoad(): boolean {
    return expiredWhileLoading
}

export function resetExpired() {
    expiredWhileLoading = false
}

export function getToken(): string | null {
    return localStorage.getItem(TOKEN_KEY)
}

export function saveToken(token: string) {
    localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken() {
    localStorage.removeItem(TOKEN_KEY)
    expiredWhileLoading = false
}

export function clearSavedEmail() {
    localStorage.removeItem(EMAIL_KEY)
}

export class ApiError extends Error {
    status: number
    fields?: Record<string, string> // 칸별 오류 문구. 화면에서 칸 아래에 보여 준다

    constructor(status: number, message: string, fields?: Record<string, string>) {
        super(message)
        this.status = status
        this.fields = fields
    }
}

// FastAPI의 422 응답은 영어라 칸 이름으로 문구를 정한다
const FIELD_MESSAGE: Record<string, string> = {
    held_at: "상담 일시를 확인해 주세요.",
    content: "상담 내용을 입력해 주세요.",
    next_plan: "다음 계획을 확인해 주세요.",
    case_id: "상담 주소가 올바르지 않습니다.",
    assessment_id: "검사를 골라 주세요.",
    mode: "실시 방식을 골라 주세요.",
    summary: "요약은 500자까지 쓸 수 있습니다.",
    starts_at: "일시를 확인해 주세요.",
    kind: "일정 종류를 골라 주세요.",
    student_id: "학생을 골라 주세요.",
    title: "제목을 입력해 주세요.",
    note: "메모는 200자까지 쓸 수 있습니다.",
    name: "이름은 1~30자로 적어 주세요.",
    grade: "학년은 1~6 사이여야 합니다.",
    class_no: "반은 1~50 사이여야 합니다.",
    number: "번호는 1~99 사이여야 합니다.",
    school_year: "학년도는 네 자리 연도로 적어 주세요. (예: 2026)",
    birth_date: "생년월일은 2013-04-02 처럼 적어 주세요.",
    file: "CSV 파일을 골라 주세요.",
    minutes: "걸린 시간은 1~600분 사이로 적어 주세요.",
    neis_line: "나이스 한 줄은 200자까지 쓸 수 있습니다.",
    neis_type: "상담구분을 목록에서 골라 주세요.",
    method: "방법을 골라 주세요.",
}

// 실패한 응답에서 화면에 보여 줄 문구를 꺼낸다
async function failure(res: Response): Promise<ApiError> {
    if (res.status === 502) {
        // 백엔드가 꺼져 있으면 Vite가 502로 응답한다
        return new ApiError(res.status, "서버에 연결할 수 없습니다.")
    }
    try {
        const body = await res.json()
        if (typeof body.detail === "string") {
            return new ApiError(res.status, body.detail)
        }
        if (body.detail && typeof body.detail.message === "string" && Array.isArray(body.detail.problems)) {
            const fields: Record<string, string> = {}
            for (const problem of body.detail.problems) { // 한 칸에 문구가 둘이면 이어 붙인다
                fields[problem.field] = fields[problem.field] ? `${fields[problem.field]} ${problem.message}` : problem.message
            }
            return new ApiError(res.status, body.detail.message, fields)
        }
        if (Array.isArray(body.detail) && body.detail.length > 0) {
            const msg = body.detail[0].msg
            if (typeof msg === "string" && msg.startsWith("Value error, ")) {
                // 서버의 validator가 한국어로 적은 이유
                return new ApiError(res.status, msg.slice("Value error, ".length))
            }
            const loc = body.detail[0].loc // 예: ["body", "content"]
            const field = loc[loc.length - 1]
            return new ApiError(res.status, FIELD_MESSAGE[field] || "입력한 값을 확인해 주세요.")
        }
    } catch {
        // 본문이 JSON이 아니면 기본 문구를 쓴다
    }
    return new ApiError(res.status, `요청을 처리하지 못했습니다. (${res.status})`)
}


// OAuth2 형식이라 JSON이 아니라 폼으로 보낸다
export async function login(email: string, password: string): Promise<void> {
    const res = await fetch("/api/auth/login", {
        method: "POST",
        body: new URLSearchParams({ username: email, password }),
    })
    if (!res.ok) {
        throw await failure(res)
    }
    checkRestored(res)
    const data: TokenOut = await res.json()
    saveToken(data.access_token)
    localStorage.setItem(EMAIL_KEY, email)
    clearLockTicket()
    expiredWhileLoading = false
}

// 체험판 로그인. 꺼져 있던 서버를 깨우는 요청을 먼저 하나만 보낸다
let waking: Promise<void> | null = null

export function wakeServer(): Promise<void> {
    // 실패하면 다음에 다시 보낸다
    waking ??= fetch("/api/health").then(() => undefined, () => { waking = null })
    return waking
}

export async function enterTrial(): Promise<void> {
    await wakeServer()
    const res = await fetch("/api/auth/trial", { method: "POST" })
    if (!res.ok) {
        throw await failure(res)
    }
    const data: TokenOut = await res.json()
    saveToken(data.access_token)
    clearLockTicket()
    expiredWhileLoading = false
}

// 접속기록에 로그아웃을 남기고 토큰을 지운다. 화면을 떠나도 요청이 끝나도록 keepalive를 쓴다
export function logout(reason?: "idle" | "lock"): void {
    const token = getToken()
    if (token) {
        fetch("/api/auth/logout", {
            method: "POST",
            keepalive: true,
            headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
            body: JSON.stringify({ reason: reason ?? null }),
        }).catch(() => undefined)
    }
    clearToken()
}

// 토큰의 발급 시각과 만료 시각(ms). 서명은 서버가 확인한다
function tokenPayload(token: string): Record<string, unknown> | null {
    try {
        const part = token.split(".")[1] // JWT는 헤더.내용.서명이고, 내용은 base64url
        return JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(part.length / 4) * 4, "=")))
    } catch {
        return null
    }
}

function tokenTimes(token: string): { iat: number; exp: number } | null {
    const payload = tokenPayload(token)
    if (!payload || typeof payload.iat !== "number" || typeof payload.exp !== "number") {
        return null
    }
    return { iat: payload.iat * 1000, exp: payload.exp * 1000 }
}

// 토큰의 상담사 번호. 검사 모드에서 같은 상담사가 다시 로그인했는지 볼 때 쓴다
export function tokenSubject(token: string | null): string | null {
    const sub = token ? tokenPayload(token)?.sub : null
    return typeof sub === "string" || typeof sub === "number" ? String(sub) : null
}

// 요청이 성공할 때마다 확인해서, 토큰 수명의 절반이 지났으면 새 토큰을 받는다
const REFRESH_RETRY_GAP_MS = 60_000 // 갱신에 실패하면 1분 뒤에 다시 시도한다
let lastRefreshTry = 0
let refreshing = false

function maybeRefresh(token: string) {
    const times = tokenTimes(token)
    const now = Date.now()
    if (times === null || now - times.iat < (times.exp - times.iat) / 2 || refreshing || now - lastRefreshTry < REFRESH_RETRY_GAP_MS) {
        return
    }
    lastRefreshTry = now
    refreshing = true
    // apiFetch를 쓰면 401일 때 로그인 창이 뜨므로 fetch를 쓴다
    fetch("/api/auth/refresh", { method: "POST", headers: { Authorization: `Bearer ${token}` } })
        .then(async (res) => {
            if (res.ok) {
                const data: TokenOut = await res.json()
                if (getToken() === token) { // 그사이 로그아웃했거나 다른 사람이 로그인했으면 덮어쓰지 않는다
                    saveToken(data.access_token)
                }
            }
        })
        .catch(() => { })
        .finally(() => { refreshing = false })
}

// 토큰을 붙여 요청하고, 401이면 로그인 창을 띄우는 이벤트를 보낸다
export async function apiFetch<T>(path: string, init: RequestInit = {}, options: { background?: boolean } = {}): Promise<T> {
    const headers = new Headers(init.headers)
    const token = getToken()
    if (token) {
        headers.set("Authorization", `Bearer ${token}`)
    }
    if (screenMark !== null) {
        headers.set(RESTORED_HEADER, screenMark)
    }

    const res = await fetch(path, { ...init, headers })

    if (checkRestored(res)) {
        // 학생 화면에는 처음 화면으로 가는 버튼이 없어 선생님을 부르라고 안내한다
        throw new ApiError(409, getTestRun() !== null ? "잠시 멈췄어요. 선생님을 불러 주세요." : "이음노트를 백업 시점으로 복원했습니다. 헤더의 '처음 화면으로'를 눌러 다시 여세요.")
    }
    if (res.status === 401) {
        // 로그인 화면으로 보내면 쓰던 글이 사라지므로, 지금 화면 위에 로그인 창을 띄운다
        if (getToken() === token) {
            if ((init.method ?? "GET").toUpperCase() === "GET" && !options.background) {
                expiredWhileLoading = true
            }
            window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
        }
        throw new ApiError(401, getTestRun() !== null ? "선생님 확인이 끝나면 한 번 더 눌러 주세요." : "로그인이 만료되었습니다. 로그인한 뒤 한 번 더 눌러 주세요.")
    }
    if (!res.ok) {
        throw await failure(res)
    }
    if (token && !options.background) {
        maybeRefresh(token) // 폴링은 세션을 늘리지 않는다
    }
    if (res.status === 204) {
        return undefined as T // 본문이 없는 응답(204)
    }
    return res.json()
}

export function getMe(): Promise<CounselorOut> {
    return apiFetch<CounselorOut>("/api/auth/me")
}

// 위험도가 높은 순
export function getStudents(): Promise<StudentListItem[]> {
    return apiFetch<StudentListItem[]>("/api/students")
}

// q는 이름의 일부나 자리("2-1-7"). year를 비우면 올해
export function getRoster(query: { q?: string; year?: number; past?: boolean } = {}): Promise<RosterItem[]> {
    const params = new URLSearchParams()
    if (query.q) {
        params.set("q", query.q)
    }
    if (query.year !== undefined) {
        params.set("year", String(query.year))
    }
    if (query.past) {
        params.set("past", "true") // 재학이 아닌 학생도 포함한다
    }
    const tail = params.toString()
    return apiFetch<RosterItem[]>(`/api/students/roster${tail ? `?${tail}` : ""}`)
}

// 명단에만 있던 같은 학생이면 내 담당으로 바뀐다. 그 자리에 다른 학생이 있으면 409
export function createStudent(body: StudentCreate): Promise<StudentDetail> {
    return apiFetch<StudentDetail>("/api/students", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    })
}

export function getStudent(studentId: number | string): Promise<StudentDetail> {
    return apiFetch<StudentDetail>(`/api/students/${studentId}`)
}

// 지금 학년도의 줄을 지우면 학생은 바로 앞 학년도의 자리로 돌아간다
export function deleteEnrollment(studentId: number | string, schoolYear: number): Promise<StudentDetail> {
    return apiFetch<StudentDetail>(`/api/students/${studentId}/enrollments/${schoolYear}`, { method: "DELETE" })
}

export function updateStudent(studentId: number | string, body: StudentUpdate): Promise<StudentDetail> {
    return apiFetch<StudentDetail>(`/api/students/${studentId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    })
}

// links: {줄 번호: 지난해 학생의 번호, 새 학생이면 null}
// graduate: 새 명단에 없는 지난해 최고 학년을 졸업으로 처리할지
export type CsvChoices = { links?: Record<number, number | null>; graduate?: boolean; graduatedOn?: string }

// dryRun이면 등록하지 않고 결과만 미리 본다
export function importStudentsCsv(file: File, dryRun: boolean, schoolYear: number, choices: CsvChoices = {}): Promise<CsvResult> {
    const form = new FormData()
    form.append("file", file)
    if (choices.links !== undefined) {
        form.append("links", JSON.stringify(choices.links))
    }
    const query = new URLSearchParams({ school_year: String(schoolYear) }) // 학년도 칸을 비운 줄에 적용한다
    if (dryRun) {
        query.set("dry_run", "1")
    }
    if (choices.graduate) {
        query.set("graduate", "1")
        if (choices.graduatedOn) {
            query.set("graduated_on", choices.graduatedOn)
        }
    }
    return apiFetch<CsvResult>(`/api/students/csv?${query}`, { method: "POST", body: form })
}

export function getCase(caseId: string): Promise<CaseDetail> {
    return apiFetch<CaseDetail>(`/api/cases/${caseId}`)
}

// 진행 중인 케이스가 있으면 409
export function openCase(studentId: number | string, summary: string | null): Promise<CaseDetail> {
    return apiFetch<CaseDetail>(`/api/students/${studentId}/cases`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ summary }),
    })
}

// 보낸 칸만 바뀐다
export function updateCase(caseId: number | string, changes: CaseUpdate): Promise<CaseDetail> {
    return apiFetch<CaseDetail>(`/api/cases/${caseId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
    })
}

// 예정 일정에 상담일지를 쓴다. 저장하면 일정이 완료된다
export function writeScheduleLog(itemId: number, log: LogCreate): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/schedule/${itemId}/log`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(log),
    })
}

export function createNote(caseId: string, note: NoteCreate): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/cases/${caseId}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(note),
    })
}

export function updateNote(noteId: number, changes: NoteUpdate): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/notes/${noteId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
    })
}

// 케이스가 없는 학생의 기록. 담당이 없던 학생이면 내 담당이 된다
export function createStudentNote(studentId: number | string, note: NoteCreate): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/students/${studentId}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(note),
    })
}

export function getStudentNotes(studentId: number | string): Promise<NoteOut[]> {
    return apiFetch<NoteOut[]>(`/api/students/${studentId}/notes`)
}

export function getAssessments(): Promise<AssessmentListItem[]> {
    return apiFetch<AssessmentListItem[]>("/api/assessments")
}

export function createExternalResult(studentId: number, body: ExternalResultIn): Promise<ExternalResult> {
    return apiFetch<ExternalResult>(`/api/students/${studentId}/external-results`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    })
}

export function updateExternalResult(resultId: number, body: ExternalResultIn): Promise<ExternalResult> {
    return apiFetch<ExternalResult>(`/api/external-results/${resultId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    })
}

export function deleteExternalResult(resultId: number): Promise<void> {
    return apiFetch<void>(`/api/external-results/${resultId}`, { method: "DELETE" })
}

export function createDrawingRecord(studentId: number, body: DrawingRecordIn): Promise<DrawingRecord> {
    return apiFetch<DrawingRecord>(`/api/students/${studentId}/drawing-records`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function updateDrawingRecord(recordId: number, body: DrawingRecordIn): Promise<DrawingRecord> {
    return apiFetch<DrawingRecord>(`/api/drawing-records/${recordId}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function deleteDrawingRecord(recordId: number): Promise<void> {
    return apiFetch<void>(`/api/drawing-records/${recordId}`, { method: "DELETE" })
}

export function addDrawingImage(recordId: number, part: DrawingPart, image: Blob, name: string): Promise<DrawingImageMeta> {
    const form = new FormData() // Content-Type은 브라우저가 정한다(경계 문자열이 필요하다)
    form.append("part", part)
    form.append("file", image, name)
    return apiFetch<DrawingImageMeta>(`/api/drawing-records/${recordId}/images`, { method: "POST", body: form })
}

export function deleteDrawingImage(imageId: number): Promise<void> {
    return apiFetch<void>(`/api/drawing-images/${imageId}`, { method: "DELETE" })
}

// <img>는 토큰 헤더를 보낼 수 없어 blob 주소로 바꾼다. 다 쓰면 URL.revokeObjectURL을 부른다
export async function fetchDrawingImage(imageId: number): Promise<string> {
    const token = getToken()
    const res = await fetch(`/api/drawing-images/${imageId}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!res.ok) {
        throw await failure(res)
    }
    return URL.createObjectURL(await res.blob())
}

// 인쇄용이 없는 검사면 404
export function getSheet(assessmentId: string): Promise<SheetLayout> {
    return apiFetch<SheetLayout>(`/api/assessments/${assessmentId}/sheet`)
}

export function getInterviewSheet(assessmentId: string): Promise<InterviewSheetData> {
    return apiFetch<InterviewSheetData>(`/api/assessments/${assessmentId}/interview-sheet`)
}

// 사진에서 읽은 답을 돌려준다. 저장은 하지 않는다
export function scanSheet(runId: string, file: Blob): Promise<ScanResult> {
    const form = new FormData()
    form.append("file", file, "sheet")
    return apiFetch<ScanResult>(`/api/runs/${runId}/scan`, { method: "POST", body: form })
}

// 실시일은 종이 입력에서만 보낸다
export function startRun(studentId: number, assessmentId: string, mode: RunMode, administeredOn?: string): Promise<RunOut> {
    return apiFetch<RunOut>("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ student_id: studentId, assessment_id: assessmentId, mode, ...(mode === "paper" && { administered_on: administeredOn }) }),
    })
}

// 이미 제출한 검사면 409
export function getRunForm(runId: string): Promise<RunForm> {
    return apiFetch<RunForm>(`/api/runs/${runId}/form`)
}

// 같은 문항을 다시 보내면 통째로 바뀌므로 덧붙인 말도 함께 보낸다
export function saveAnswer(runId: string, no: number, answer: AnswerIn): Promise<void> {
    return apiFetch<void>(`/api/runs/${runId}/answers/${no}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(answer),
    })
}

// 문항보다 먼저 묻는 질문의 답
export function saveGate(runId: string, value: number): Promise<void> {
    return apiFetch<void>(`/api/runs/${runId}/gate`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ value }),
    })
}

export function submitRun(runId: string): Promise<void> {
    return apiFetch<void>(`/api/runs/${runId}/submit`, { method: "POST" })
}

// 답이 하나라도 저장된 실시는 409
export function deleteRun(runId: number): Promise<void> {
    return apiFetch<void>(`/api/runs/${runId}`, { method: "DELETE" })
}

export function getRun(runId: string): Promise<RunDetail> {
    return apiFetch<RunDetail>(`/api/runs/${runId}`)
}

export function getStudentRuns(studentId: number | string): Promise<StudentRuns> {
    return apiFetch<StudentRuns>(`/api/students/${studentId}/runs`)
}

// 폐기 대기로 바뀌고, 지운 일지에서 되살릴 수 있다
export function discardNote(noteId: number): Promise<void> {
    return apiFetch<void>(`/api/notes/${noteId}`, { method: "DELETE" })
}

export function restoreNote(noteId: number): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/notes/${noteId}/restore`, { method: "POST" })
}

// 바뀌지 않는 목록이라 한 번만 받는다
let neisTypesCache: Promise<NeisTypes> | null = null

export function getNeisTypes(): Promise<NeisTypes> {
    if (neisTypesCache === null) {
        neisTypesCache = apiFetch<NeisTypes>("/api/notes/neis-types").catch((err) => {
            neisTypesCache = null
            throw err
        })
    }
    return neisTypesCache
}

export function getDashboard(): Promise<DashboardOut> {
    return apiFetch<DashboardOut>("/api/dashboard")
}

export function createMemo(content: string): Promise<MemoOut> {
    return apiFetch<MemoOut>("/api/memos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content }),
    })
}

export function updateMemo(memoId: number, changes: MemoUpdate): Promise<MemoOut> {
    return apiFetch<MemoOut>(`/api/memos/${memoId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
    })
}

export function deleteMemo(memoId: number): Promise<void> {
    return apiFetch<void>(`/api/memos/${memoId}`, { method: "DELETE" })
}

export function createSchedule(item: ScheduleCreate): Promise<ScheduleItemOut> {
    return apiFetch<ScheduleItemOut>("/api/schedule", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item),
    })
}

export function updateSchedule(itemId: number, changes: ScheduleUpdate): Promise<ScheduleItemOut> {
    return apiFetch<ScheduleItemOut>(`/api/schedule/${itemId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
    })
}

// 최대 두 달
export function getSchedule(from: string, to: string): Promise<ScheduleItemOut[]> {
    return apiFetch<ScheduleItemOut[]>(`/api/schedule?from=${from}&to=${to}`)
}

export function getHolidays(from: string, to: string): Promise<HolidayOut[]> {
    return apiFetch<HolidayOut[]>(`/api/holidays?from=${from}&to=${to}`)
}

// 오늘부터 가까운 순
export function getStudentSchedule(studentId: number | string): Promise<ScheduleItemOut[]> {
    return apiFetch<ScheduleItemOut[]>(`/api/students/${studentId}/schedule`)
}

// 이미 확인된 알림이면 처음 확인한 기록을 돌려받는다
export function ackAlert(alertId: number): Promise<AlertAckOut> {
    return apiFetch<AlertAckOut>(`/api/alerts/${alertId}/ack`, { method: "POST" })
}

// 처음에는 미확인 전부와 확인한 알림 20건, before를 보내면 그다음 20건
export function getAlerts(before?: number): Promise<AlertListOut> {
    return apiFetch<AlertListOut>(before === undefined ? "/api/alerts" : `/api/alerts?before=${before}`)
}

// 폴링용. 알림의 수와 번호만 받는다
export function getPendingAlerts(): Promise<PendingAlerts> {
    // 401이어도 로그인 창을 띄우지 않는다
    return apiFetch<PendingAlerts>("/api/alerts/pending", {}, { background: true })
}

export function getBackupStatus(): Promise<BackupStatus> {
    return apiFetch<BackupStatus>("/api/backup", {}, { background: true })
}

export function backupNow(): Promise<BackupStatus> {
    return apiFetch<BackupStatus>("/api/backup", { method: "POST" })
}

// 다른 기기에서 실시

export function createRunCode(runId: string): Promise<RunCodeOut> {
    return apiFetch<RunCodeOut>(`/api/runs/${runId}/code`, { method: "POST" })
}

export function getRunCode(runId: string): Promise<RunCodeOut> {
    return apiFetch<RunCodeOut>(`/api/runs/${runId}/code`, {}, { background: true })
}

// 학생 기기의 토큰. 탭을 닫으면 사라지도록 sessionStorage에 둔다
export const TAKE_KEY = "ieumnote.take"

export function getTakeToken(): string | null {
    return sessionStorage.getItem(TAKE_KEY)
}

export function clearTakeToken(): void {
    sessionStorage.removeItem(TAKE_KEY)
}

// 실시 코드면 토큰을 저장하고, 학급 세션 코드면 출석번호 목록을 돌려준다
export async function openCode(code: string): Promise<GoOut> {
    const res = await fetch("/api/go", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) })
    if (!res.ok) {
        throw await failure(res)
    }
    const body = (await res.json()) as GoOut
    if (body.kind === "run" && body.access_token !== null) {
        sessionStorage.setItem(TAKE_KEY, body.access_token)
    }
    return body
}

export async function joinClass(code: string, number: number): Promise<void> {
    const res = await fetch(`/api/class/${code}/join`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ number }) })
    if (!res.ok) {
        throw await failure(res)
    }
    const body = (await res.json()) as GoOut
    if (body.access_token !== null) {
        sessionStorage.setItem(TAKE_KEY, body.access_token)
    }
}

export function createClassSession(body: SessionCreate): Promise<SessionOut> {
    return apiFetch<SessionOut>("/api/class-sessions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function getClassSessions(): Promise<SessionBrief[]> {
    return apiFetch<SessionBrief[]>("/api/class-sessions")
}

export function getClassSession(sessionId: string): Promise<SessionOut> {
    return apiFetch<SessionOut>(`/api/class-sessions/${sessionId}`, {}, { background: true })
}

export function closeClassSession(sessionId: string): Promise<SessionOut> {
    return apiFetch<SessionOut>(`/api/class-sessions/${sessionId}/close`, { method: "POST" })
}

function neisParams(query: NeisQuery): string {
    const params = new URLSearchParams({ pending: query.pending ? "true" : "false" })
    if (query.start) params.set("start", query.start)
    if (query.end) params.set("end", query.end)
    return params.toString()
}

export function getNeisRows(query: NeisQuery): Promise<NeisList> {
    return apiFetch<NeisList>(`/api/exports/neis?${neisParams(query)}`)
}

// 파일 이름은 Content-Disposition에서 읽는다
async function apiDownload(path: string, init: RequestInit): Promise<void> {
    const headers = new Headers(init.headers)
    const token = getToken()
    if (token) {
        headers.set("Authorization", `Bearer ${token}`)
    }
    if (screenMark !== null) {
        headers.set(RESTORED_HEADER, screenMark)
    }
    const res = await fetch(path, { ...init, headers })
    if (checkRestored(res)) {
        throw new ApiError(409, "이음노트를 백업 시점으로 복원했습니다. 헤더의 '처음 화면으로'를 눌러 다시 여세요.")
    }
    if (res.status === 401) {
        if (getToken() === token) {
            window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
        }
        throw new ApiError(401, "로그인이 만료되었습니다. 로그인한 뒤 한 번 더 눌러 주세요.")
    }
    if (!res.ok) {
        throw await failure(res)
    }
    if (token) {
        maybeRefresh(token)
    }
    const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "download"
    const url = URL.createObjectURL(await res.blob())
    const link = document.createElement("a")
    link.href = url
    link.download = name
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
}

// 상담분류와 Wee 설치 여부, 소속은 서버가 설정에서 넣는다
export function downloadNeisFile(query: NeisQuery): Promise<void> {
    return apiDownload("/api/exports/neis/file", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ start: query.start || null, end: query.end || null, pending: query.pending }),
    })
}

export function markNeisUploaded(keys: string[], uploaded: boolean): Promise<{ updated: number }> {
    return apiFetch<{ updated: number }>("/api/exports/neis/uploaded", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ keys, uploaded }) })
}

export function getLedger(start: string, end: string): Promise<LedgerOut> {
    return apiFetch<LedgerOut>(`/api/exports/ledger?${new URLSearchParams({ start, end })}`)
}

export function downloadLedgerFile(start: string, end: string, hideNames: boolean): Promise<void> {
    return apiDownload("/api/exports/ledger/file", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ start, end, hide_names: hideNames }) })
}

export function submitLedger(until: string | null): Promise<{ ledger_until: string | null }> {
    return apiFetch<{ ledger_until: string | null }>("/api/exports/ledger/submitted", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ until }) })
}

export function getResults(start: string, end: string): Promise<ResultsOut> {
    return apiFetch<ResultsOut>(`/api/exports/results?${new URLSearchParams({ start, end })}`)
}

export function downloadResultsFile(start: string, end: string, hideNames: boolean): Promise<void> {
    return apiDownload("/api/exports/results/file", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ start, end, hide_names: hideNames }) })
}

export function getSummary(start: string, end: string): Promise<SummaryOut> {
    return apiFetch<SummaryOut>(`/api/exports/summary?${new URLSearchParams({ start, end })}`)
}

export function downloadSummaryFile(start: string, end: string): Promise<void> {
    return apiDownload("/api/exports/summary/file", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ start, end }) })
}

export function getRecord(studentId: number, start?: string, end?: string): Promise<RecordOut> {
    const params = new URLSearchParams()
    if (start) params.set("start", start)
    if (end) params.set("end", end)
    const query = params.toString()
    return apiFetch<RecordOut>(`/api/exports/record/${studentId}${query ? `?${query}` : ""}`)
}

export function getCertificate(studentId: number, start: string, end: string): Promise<CertificateOut> {
    return apiFetch<CertificateOut>(`/api/exports/certificate/${studentId}?${new URLSearchParams({ start, end })}`)
}

export function getForm(kind: FormKind): Promise<FormOut> {
    return apiFetch<FormOut>(`/api/exports/forms/${kind}`)
}

export function saveForm(kind: FormKind, spec: FormSpec): Promise<FormOut> {
    return apiFetch<FormOut>(`/api/exports/forms/${kind}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(spec) })
}

export function resetForm(kind: FormKind): Promise<FormOut> {
    return apiFetch<FormOut>(`/api/exports/forms/${kind}`, { method: "DELETE" })
}

export function getSettings(): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings")
}

export function saveSchoolSettings(body: Omit<SchoolSettings, "updated_at" | "updated_by" | "seal">): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings/school", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function saveMySettings(body: MySettings): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings/me", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function uploadSeal(image: Blob, name: string): Promise<SettingsOut> {
    const form = new FormData()
    form.append("file", image, name)
    return apiFetch<SettingsOut>("/api/settings/seal", { method: "PUT", body: form })
}

export function deleteSeal(): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings/seal", { method: "DELETE" })
}

export async function fetchSeal(): Promise<string> {
    const token = getToken()
    const res = await fetch("/api/settings/seal", { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!res.ok) {
        throw await failure(res)
    }
    return URL.createObjectURL(await res.blob())
}

// 인쇄 창을 열기 직전에 부른다. 기록이 남아야 직인을 찍는다
export function logSealUse(document: string): Promise<void> {
    return apiFetch<void>("/api/settings/seal/uses", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ document }) })
}

export function getRegistry(): Promise<RegistryList> {
    return apiFetch<RegistryList>("/api/assessments/registry")
}

export function getRegistryItem(assessmentId: string): Promise<RegistryOut> {
    return apiFetch<RegistryOut>(`/api/assessments/registry/${assessmentId}`)
}

export function createRegistry(body: RegistryIn): Promise<RegistryOut> {
    return apiFetch<RegistryOut>("/api/assessments/registry", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function updateRegistry(assessmentId: string, body: RegistryIn): Promise<RegistryOut> {
    return apiFetch<RegistryOut>(`/api/assessments/registry/${assessmentId}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function deleteRegistry(assessmentId: string): Promise<void> {
    return apiFetch<void>(`/api/assessments/registry/${assessmentId}`, { method: "DELETE" })
}

export function downloadAssessmentTemplate(): Promise<void> {
    return apiDownload("/api/assessments/import/template", { method: "GET" })
}

export function importAssessmentFile(file: File): Promise<ImportResult> {
    const form = new FormData()
    form.append("file", file)
    return apiFetch<ImportResult>("/api/assessments/import", { method: "POST", body: form })
}

// 학생 기기의 요청. 401이어도 상담사용 로그인 창을 띄우지 않는다
async function takeFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers)
    const token = getTakeToken()
    if (token) {
        headers.set("Authorization", `Bearer ${token}`)
    }
    const res = await fetch(path, { ...init, headers })
    if (!res.ok) {
        throw await failure(res)
    }
    if (res.status === 204) {
        return undefined as T
    }
    return res.json()
}

export function takeForm(): Promise<RunForm> {
    return takeFetch<RunForm>("/api/take/form")
}

export function takeAnswer(no: number, body: AnswerIn): Promise<void> {
    return takeFetch<void>(`/api/take/answers/${no}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function takeSubmit(): Promise<void> {
    return takeFetch<void>("/api/take/submit", { method: "POST" })
}

// 이 검사를 계속해도 되는지 확인한다. 코드를 다시 만들었거나 시간이 지났으면 401
export function takeStatus(): Promise<{ finished: boolean }> {
    return takeFetch<{ finished: boolean }>("/api/take/status")
}

export function getTranscriptPage(noteId: number | string): Promise<TranscriptPage> {
    return apiFetch<TranscriptPage>(`/api/notes/${noteId}/transcript`)
}

// 녹음 동의가 없으면 422, 음성 인식 엔진이 없으면 503
export function uploadTranscriptAudio(noteId: number | string, file: File): Promise<TranscriptOut> {
    const form = new FormData()
    form.append("file", file)
    return apiFetch<TranscriptOut>(`/api/notes/${noteId}/transcript`, { method: "POST", body: form })
}

// 한 줄이 발화 하나. "상담사:"나 "학생:"으로 시작하면 발화자로 읽는다
export function createTypedTranscript(noteId: number | string, text: string): Promise<TranscriptOut> {
    return apiFetch<TranscriptOut>(`/api/notes/${noteId}/transcript/typed`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) })
}

export function saveTranscript(transcriptId: number, segments: { text: string; speaker: string | null; done: boolean }[]): Promise<TranscriptOut> {
    return apiFetch<TranscriptOut>(`/api/transcripts/${transcriptId}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ segments }) })
}

export function confirmTranscript(transcriptId: number): Promise<TranscriptOut> {
    return apiFetch<TranscriptOut>(`/api/transcripts/${transcriptId}/confirm`, { method: "POST" })
}

export function retryTranscript(transcriptId: number): Promise<TranscriptOut> {
    return apiFetch<TranscriptOut>(`/api/transcripts/${transcriptId}/retry`, { method: "POST" })
}

export function deleteTranscriptAudio(transcriptId: number): Promise<void> {
    return apiFetch<void>(`/api/transcripts/${transcriptId}/audio`, { method: "DELETE" })
}

export function deleteTranscript(transcriptId: number): Promise<void> {
    return apiFetch<void>(`/api/transcripts/${transcriptId}`, { method: "DELETE" })
}

export async function fetchTranscriptAudio(transcriptId: number): Promise<string> {
    const token = getToken()
    const res = await fetch(`/api/transcripts/${transcriptId}/audio`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!res.ok) {
        throw await failure(res)
    }
    return URL.createObjectURL(await res.blob())
}

// 학생 이름은 서버가 가려서 모델에 보낸다. 결과는 저장하지 않는다
export function getAssistantStatus(): Promise<AssistantStatus> {
    return apiFetch<AssistantStatus>("/api/assistant/status")
}

export function draftNote(body: DraftIn): Promise<DraftOut> {
    return apiFetch<DraftOut>("/api/assistant/draft", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function summarizeTranscript(transcriptId: number): Promise<AiSummaryOut> {
    return apiFetch<AiSummaryOut>(`/api/transcripts/${transcriptId}/summary`, { method: "POST" })
}

export function getSetupState(): Promise<SetupState> {
    return fetch("/api/setup").then((res) => { if (!res.ok) throw new ApiError(res.status, "서버에 연결할 수 없습니다."); return res.json() })
}

export async function runSetup(body: SetupIn): Promise<SetupOut> {
    const res = await fetch("/api/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    if (!res.ok) {
        throw await failure(res)
    }
    return res.json()
}

export function listCounselors(): Promise<CounselorRow[]> {
    return apiFetch<CounselorRow[]>("/api/counselors")
}

export function addCounselor(body: CounselorCreateIn): Promise<CounselorRow> {
    return apiFetch<CounselorRow>("/api/counselors", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function resetCounselorPassword(counselorId: number, password: string): Promise<void> {
    return apiFetch<void>(`/api/counselors/${counselorId}/password`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) })
}

export function changeMyPassword(current: string, password: string): Promise<void> {
    return apiFetch<void>("/api/counselors/me/password", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current, password }) })
}

// current는 지금 PIN. 처음 정하거나 PIN을 잊었으면 계정 비밀번호
export function setMyPin(current: string, pin: string): Promise<void> {
    return apiFetch<void>("/api/counselors/me/pin", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current, pin }) })
}

export function removeMyPin(current: string): Promise<void> {
    return apiFetch<void>("/api/counselors/me/pin/remove", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current }) })
}

export function getSystemState(): Promise<SystemState> {
    return apiFetch<SystemState>("/api/system/state", {}, { background: true })
}

export function listSchools(): Promise<SchoolRow[]> {
    return apiFetch<SchoolRow[]>("/api/system/schools")
}

export function addSchool(name: string): Promise<SchoolRow> {
    return apiFetch<SchoolRow>("/api/system/schools", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) })
}

export function switchSchool(slug: string): Promise<{ restarting: boolean; slug: string; name: string }> {
    return apiFetch("/api/system/switch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ slug }) })
}

export function importSchool(name: string, code: string, file: File): Promise<{ slug: string; name: string; verified: boolean }> {
    const form = new FormData()
    form.append("name", name)
    form.append("code", code)
    form.append("file", file)
    return apiFetch("/api/system/import", { method: "POST", body: form })
}

export function showRecoveryCode(password: string): Promise<{ code: string }> {
    return apiFetch("/api/system/recovery", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) })
}

export function setLan(on: boolean): Promise<{ on: boolean; restarting: boolean }> {
    return apiFetch("/api/system/lan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on }) })
}

export function startSttDownload(model?: string): Promise<{ started: boolean }> {
    return apiFetch("/api/system/stt/download", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model: model ?? null }) })
}

export function startLlmDownload(key: string): Promise<{ started: boolean }> {
    return apiFetch("/api/system/llm/download", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) })
}

export function selectLlm(key: string): Promise<SystemState["ai"]> {
    return apiFetch("/api/system/llm/select", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) })
}

export function removeLlm(key: string): Promise<void> {
    return apiFetch<void>(`/api/system/llm/${key}`, { method: "DELETE" })
}

export function setEngine(on: boolean): Promise<SystemState["ai"]> {
    return apiFetch("/api/system/llm/engine", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on }) })
}

export function selectStt(model: string): Promise<SystemState["stt"]> {
    return apiFetch("/api/system/stt/select", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model }) })
}

export function removeStt(model: string): Promise<void> {
    return apiFetch<void>(`/api/system/stt/${model}`, { method: "DELETE" })
}

// 서버가 꺼졌다가(최대 10초) 다시 켜질 때까지(최대 2분) 기다린다
export async function waitForRestart(): Promise<void> {
    const up = async () => { try { return (await fetch("/api/health", { cache: "no-store" })).ok } catch { return false } }
    const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
    for (let i = 0; i < 20 && (await up()); i++) await sleep(500)
    for (let i = 0; i < 240; i++) {
        if (await up()) return
        await sleep(500)
    }
}

export function getBackups(): Promise<BackupsOut> {
    return apiFetch<BackupsOut>("/api/system/backups")
}

export function setBackupDrive(drive: string | null): Promise<{ folder: string; restarting: boolean }> {
    return apiFetch("/api/system/backup/folder", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ drive }) })
}

export function openBackupFolder(): Promise<void> {
    return apiFetch<void>("/api/system/backup/open", { method: "POST" })
}

export async function exportBackup(): Promise<string> {
    const res = await fetch("/api/system/backup/export", { headers: { Authorization: "Bearer " + (localStorage.getItem(TOKEN_KEY) ?? "") } })
    if (!res.ok) {
        throw await failure(res)
    }
    const found = (res.headers.get("Content-Disposition") ?? "").match(/filename\*=utf-8''([^;]+)/i)
    const name = found ? decodeURIComponent(found[1]) : "ieumnote-backup.inbak"
    const url = URL.createObjectURL(await res.blob())
    const anchor = document.createElement("a")
    anchor.href = url
    anchor.download = name
    anchor.click()
    URL.revokeObjectURL(url)
    return name
}

export function restoreFromBackup(file: File, email: string, password: string): Promise<RestoreOut> {
    const form = new FormData()
    form.append("file", file)
    form.append("email", email)
    form.append("password", password)
    return apiFetch<RestoreOut>("/api/system/restore", { method: "POST", body: form })
}
