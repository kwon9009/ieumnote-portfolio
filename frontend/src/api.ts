// 서버(API)와 이야기하는 코드는 전부 이 파일에 모아둔다. (src/api.ts)
// 토큰을 넣어 두고 꺼내는 일, 실패 이유를 화면에 표시하는 일을 한 곳에서 한다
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

export const TOKEN_KEY = "ieumnote.token" // 브라우저 저장소(localStorage)에 토큰을 넣어 둘 이름 (자리 비움 잠금이 다른 창의 변화를 들을 때도 쓴다)
export const EMAIL_KEY = "ieumnote.email" // 마지막으로 로그인한 이메일 — 만료 뒤 다시 로그인할 때 비밀번호만 묻는다 (P5-3). 잠긴 창이 다른 창의 로그인을 따라갈 때도 쓴다 (4-8)

export function getSavedEmail(): string | null {
    return localStorage.getItem(EMAIL_KEY)
}

// 로그인 만료 알림 (P5-3): apiFetch가 401을 받으면 이 이름으로 알리고, components/SessionExpired.tsx가 듣고 그 자리에서 비밀번호를 다시 받는다
export const SESSION_EXPIRED_EVENT = "ieumnote:session-expired"

// 즉시 잠금 (F1, 피드백 ⑦): 머리말 '잠금' 단추가 이 이름으로 알리고, components/SessionExpired.tsx가 듣고 자리 비움 잠금과 같은 창을 바로 덮는다
export const LOCK_EVENT = "ieumnote:lock"

export function lockScreen(): void {
    window.dispatchEvent(new Event(LOCK_EVENT))
}

// 잠금 표 (F20-b, 결정 96): 잠글 때 서버가 준 표를 이 브라우저에 둔다 — 같은 브라우저가 PIN으로 풀 때 내민다. 다른 PC · 다른 브라우저엔 없으니 PIN만으로는 못 들어온다
export const LOCK_KEY = "ieumnote.lock"
export const LOCK_TICKET_EVENT = "ieumnote:lock-ticket" // 표가 도착하면(잠근 뒤 한 박자 늦게) 잠금 창이 PIN 칸으로 바꾸도록 알린다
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

// 잠금 (자리 비움 idle · 사이드바 '잠금' lock): 토큰을 바로 지우고(화면은 덮인다) 서버에 잠금 표를 청한다 — 접속기록엔 전처럼 로그아웃(idle · lock).
// 표를 못 받으면(서버가 꺼짐 · 토큰이 이미 만료) 그대로 비밀번호로만 풀린다. apiFetch를 거치지 않는다: 401이 만료 창을 또 띄울 까닭이 없다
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

// PIN으로 풀기: 맞으면 새 토큰이 저장되고 표는 지운다(서버도 그 표를 끝낸다). 423(너무 많이 틀림 · 끝난 표)이면 표를 지워 비밀번호 칸으로 넘어가게 한다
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
// 복구 표시 (F5-2c): 서버는 응답마다 마지막 복구 시각을 머리글로 붙인다. 이 화면은 처음 받은 값을 기억해 요청마다 같이 보낸다 —
// 그사이 DB를 백업 때로 되돌렸으면 값이 달라 서버가 거절한다(409, 아무것도 쓰지 않는다). 복구로 케이스 · 일지 번호가 다시 쓰여
// 그 전에 연 화면이 저장하면 다른 학생의 기록에 들어갈 수 있어서다. 다시 로그인해도(잠금을 풀어도) 화면은 그대로이므로 토큰이 아니라 화면을 본다.
// 알게 되면 RESTORED_EVENT로 알리고 헤더(AppLayout)가 한 줄을 띄운다. 페이지를 새로 불러오면 기억이 비어 새 값을 받는다
const RESTORED_HEADER = "X-Ieumnote-Restored"
export const RESTORED_EVENT = "ieumnote:restored"
let screenMark: string | null = null // 이 화면이 처음 받은 복구 표시
let openedBeforeRestore = false

export function screenBeforeRestore(): boolean {
    return openedBeforeRestore
}

// 응답의 복구 표시를 이 화면의 것과 맞춰 본다 — 처음이면 기억하고, 다르면 알린다. 이 화면이 복구 전에 연 것이면 true
function checkRestored(res: Response): boolean {
    const served = res.headers.get(RESTORED_HEADER) // 서버가 아닌 답(서버가 꺼져 Vite가 502)엔 없다
    if (served !== null && screenMark === null) {
        screenMark = served
    } else if (served !== null && served !== screenMark && !openedBeforeRestore) {
        openedBeforeRestore = true
        window.dispatchEvent(new Event(RESTORED_EVENT))
    }
    return openedBeforeRestore
}

let expiredWhileLoading = false // 만료가 '불러오기'(GET)에서 났는가 — 그 화면은 빈 채로 멈춰 있으니 다시 로그인한 뒤 새로 불러와야 한다

export function expiredDuringLoad(): boolean {
    return expiredWhileLoading
}

export function resetExpired() {
    expiredWhileLoading = false
}

export function getToken(): string | null {        // export : 외부에서 이 함수를 쓸 수 있게 내보낸다
    // 브라우저 저장소(localStorage)에서 토큰을 꺼낸다. 없으면 null을 반환
    return localStorage.getItem(TOKEN_KEY)
}

export function saveToken(token: string) {
    localStorage.setItem(TOKEN_KEY, token) // 브라우저 저장소(localStorage)에 토큰을 넣는다
}

export function clearToken() {
    localStorage.removeItem(TOKEN_KEY) // 브라우저 저장소(localStorage)에서 토큰을 지운다
    expiredWhileLoading = false // 로그아웃하면 '불러오다 만료된 화면'도 없다 — 다음 로그인에 묵은 표시가 남지 않게
}

export function clearSavedEmail() {
    localStorage.removeItem(EMAIL_KEY) // '다른 계정으로 로그인'할 때 — 로그인 화면에 떠난 사람의 이메일을 채우지 않게
}

// 서버가 실패로 답했을 때 던지는 오류. 상태 번호(401, 404, 422 ...)를 같이 들고 다닌다
export class ApiError extends Error {
    status: number  // 상태 번호(401, 404, 422 ...)를 들고 다니는 속성
    fields?: Record<string, string>  // 칸별 문장(검사 등록기의 422처럼 서버가 칸 이름과 함께 준 것) — 화면이 칸 아래에 띄운다. 없으면 message 한 줄

    constructor(status: number, message: string, fields?: Record<string, string>) {  // 생성자: 객체를 만들 때 호출되는 함수
        super(message)
        this.status = status
        this.fields = fields
    }
}

// 422(보낸 값이 스키마에 안 맞음)일 때: 문제가 된 칸 이름 -> 사람 말
// 서버는 detail에 [{ loc: ["body", "content"], msg: "String should have ..."}]처럼 칸 위치와 영어 이유를 목록으로 준다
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
    // 학생 등록 (4-9-b · c)
    name: "이름은 1~30자로 적어 주세요.",
    grade: "학년은 1~6 사이여야 합니다.",
    class_no: "반은 1~50 사이여야 합니다.",
    number: "번호는 1~99 사이여야 합니다.",
    school_year: "학년도는 네 자리 연도로 적어 주세요. (예: 2026)",
    birth_date: "생년월일은 2013-04-02 처럼 적어 주세요.",
    file: "CSV 파일을 골라 주세요.",
    // 일지의 나이스 묶음 (F9-a) — 접힌 채 저장해도 어느 칸인지 알게(NoteForm이 이 문장을 보고 묶음을 펼친다)
    minutes: "걸린 시간은 1~600분 사이로 적어 주세요.",
    neis_line: "나이스 한 줄은 200자까지 쓸 수 있습니다.",
    neis_type: "상담구분을 목록에서 골라 주세요.",
    method: "방법을 골라 주세요.",
}

// 실패한 응답에서 화면에 보여 줄 문구를 꺼낸다 — 칸별 문장이 함께 오면(검사 등록기의 422) fields에
async function failure(res: Response): Promise<ApiError> {
    if (res.status === 502) {
        return new ApiError(res.status, "서버에 연결할 수 없습니다.") // 백엔드가 꺼져 있으면 Vite가 502로 대신 답한다
    }
    try {
        const body = await res.json() // await : 비동기 함수가 끝날 때까지 기다린다 / res.json() : 응답 본문을 JSON으로 파싱
        if (typeof body.detail === "string") {      // detail : 서버가 정한 실패 이유 문구가 있으면 그대로 화면에 표시
            return new ApiError(res.status, body.detail) // 우리 서버가 정한 한국어 문구 (예: "이메일 또는 비밀번호가 올바르지 않습니다.")
        }
        if (body.detail && typeof body.detail.message === "string" && Array.isArray(body.detail.problems)) {   // 한 줄 + 칸별 목록
            const fields: Record<string, string> = {}
            for (const problem of body.detail.problems) {   // 한 칸에 문장이 둘이면 이어 붙인다 (예: 보기 둘 이상 + 보기 이름)
                fields[problem.field] = fields[problem.field] ? `${fields[problem.field]} ${problem.message}` : problem.message
            }
            return new ApiError(res.status, body.detail.message, fields)
        }
        if (Array.isArray(body.detail) && body.detail.length > 0) { // 422: 이유가 목록으로 온다
            const msg = body.detail[0].msg
            if (typeof msg === "string" && msg.startsWith("Value error, ")) {
                return new ApiError(res.status, msg.slice("Value error, ".length)) // 서버의 규칙 검사가 한국어로 적어 준 이유 (예: 일정의 '학생이나 제목 중 하나')
            }
            const loc = body.detail[0].loc // 예: ["body", "content"]
            const field = loc[loc.length - 1] // 맨 끝이 칸 이름: "content"
            return new ApiError(res.status, FIELD_MESSAGE[field] || "입력한 값을 확인해 주세요.")
        }
    } catch {
        // 본문이 JSON이 아니면 아래 기본 문구
    }
    return new ApiError(res.status, `요청을 처리하지 못했습니다. (${res.status})`)
}


// 로그인: 폼 형식으로 보내고(JSON이면 422), 성공하면 토큰을 저장한다.
export async function login(email: string, password: string): Promise<void> {
    const res = await fetch("/api/auth/login", {
        method: "POST",
        body: new URLSearchParams({ username: email, password }), // 폼 형식. 이메일은 username 칸에
    })
    if (!res.ok) {
        throw await failure(res) // 실패하면 화면에 보여 줄 문구를 담아 던진다
    }
    checkRestored(res) // 복구 전에 연 화면에서 다시 로그인했으면(잠금 풀기) 알린다 — 이 화면에선 여전히 저장할 수 없다
    const data: TokenOut = await res.json() // 성공하면 JSON을 파싱하고
    saveToken(data.access_token) // 토큰을 브라우저 저장소(localStorage)에 넣는다
    localStorage.setItem(EMAIL_KEY, email) // 만료 뒤 다시 로그인할 때 쓴다
    clearLockTicket() // 비밀번호로 풀었으면 잠금 표는 끝 (F20-b)
    expiredWhileLoading = false // 새로 로그인했으면 묵은 표시를 지운다 — 만료 창은 부르기 전에 값을 읽어 둔다(SessionExpired)
}

// 체험판 들어가기 (trial.ts): 비밀번호 없이 가상 상담사의 토큰을 받는다. 체험판이 아닌 서버에는 없는 주소다(404).
// 꺼져 있던 서버를 깨우는 요청을 먼저 하나만 보내고 그 답을 기다린다: 여러 요청이 한꺼번에 가면 서버가 여럿 켜져, 한쪽에 적은 내용이 다른 쪽에서 보이지 않을 수 있다
let waking: Promise<void> | null = null

export function wakeServer(): Promise<void> {
    waking ??= fetch("/api/health").then(() => undefined, () => { waking = null }) // 실패했으면 다음에 다시 깨운다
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

// 로그아웃 (P5-4): 서버 접속기록에 남기고 브라우저의 토큰을 지운다 — 로그아웃 단추 · 자리 비움 잠금(idle) · 즉시 잠금(lock) · '다른 계정으로 로그인'이 다 이걸 부른다.
// 기록 요청은 응답을 기다리지 않는 한 발(keepalive — 화면이 바로 로그인 화면으로 가도 요청은 간다). apiFetch를 거치지 않는다: 만료된 토큰이면 401이 만료 창을 띄울 텐데,
// 나가는 사람에게 띄울 까닭이 없다. 토큰이 없으면(이미 잠긴 뒤) 기록 없이 지우기만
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

// 토큰 안의 시각(찍은 때 iat · 만료 exp, 초 → 밀리초). 서명은 확인하지 않는다 — 확인은 서버가, 여기선 '절반이 지났나'만 본다
function tokenPayload(token: string): Record<string, unknown> | null {
    try {
        const part = token.split(".")[1] // JWT = 머리.내용.서명 — 내용은 base64url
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

// 토큰의 주인(상담사 번호) — 검사 모드 창이 '같은 상담사가 다시 들어왔나'를 볼 때 (F1 검토). 서명은 보지 않는다 — 판단은 서버가
export function tokenSubject(token: string | null): string | null {
    const sub = token ? tokenPayload(token)?.sub : null
    return typeof sub === "string" || typeof sub === "number" ? String(sub) : null
}

// 일하는 동안은 로그인이 끊기지 않게 (P5-3): 직접 조작으로 난 요청이 성공할 때마다 보고, 토큰 수명의 절반이 지났으면 새 토큰을 받아 둔다.
// 조작 없이 4~8시간이 지나면 만료된다(절반이 지난 뒤 조작이 있어야 새로 받으므로) — 그때는 SessionExpired가 비밀번호를 다시 받는다.
// 알림 폴링(background)은 세션을 늘리지 않는다 — 대시보드를 띄워 둔 채 자리를 비운 PC가 영원히 로그인 상태가 되지 않게.
// 서버는 비밀번호로 로그인한 지 SESSION_MAX_MINUTES(기본 24시간)가 지나면 갱신해 주지 않는다 — 그 뒤 첫 401에서 창이 뜬다
const REFRESH_RETRY_GAP_MS = 60_000 // 갱신이 실패해도(연결 끊김 등) 1분에 한 번만 다시 시도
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
    // apiFetch를 거치지 않는다 — 갱신이 401이면(그사이 만료) 조용히 두고, 다음 요청이 401을 받아 만료 창을 띄운다
    fetch("/api/auth/refresh", { method: "POST", headers: { Authorization: `Bearer ${token}` } })
        .then(async (res) => {
            if (res.ok) {
                const data: TokenOut = await res.json()
                if (getToken() === token) { // 그사이 로그아웃했거나 다른 사람이 로그인했으면 덮어쓰지 않는다
                    saveToken(data.access_token)
                }
            }
        })
        .catch(() => { /* 연결 문제 — 다음 요청 때 다시 */ })
        .finally(() => { refreshing = false })
}

// 모든 API 호출이 지나가는 문: 토큰을 붙여 보내고, 401이면 만료 창을 띄우라고 알린다 (로그인 요청만 예외 - 위의 login)
// <T> : 돌려받을 데이터의 모양. 부르는 쪽에서 정한다 (예: apiFetch<CounselorOut>("/api/auth/me") → CounselorOut 모양으로 돌려받는다)
// background : 화면이 뒤에서 혼자 부르는 요청(알림 폴링) — 이것이 401이어도 '불러오다 만료'로 치지 않는다 (다시 로그인한 뒤 화면을 새로 불러올 필요가 없다)
export async function apiFetch<T>(path: string, init: RequestInit = {}, options: { background?: boolean } = {}): Promise<T> {
    const headers = new Headers(init.headers) // 부르는 쪽이 준 헤더를 그대로 옮겨 담고
    const token = getToken() // 브라우저 저장소(localStorage)에서 토큰을 꺼낸다
    if (token) {
        headers.set("Authorization", `Bearer ${token}`) // 토큰이 있으면 헤더에 붙인다. Bearer : "이 토큰을 가진 사람"
    }
    if (screenMark !== null) {
        headers.set(RESTORED_HEADER, screenMark) // 이 화면이 처음 받은 복구 표시 — 그사이 복구했으면 서버가 409로 거절한다 (F5-2c)
    }

    const res = await fetch(path, { ...init, headers }) // init의 나머지(method, body 등)는 그대로, headers만 새로 만든 걸로 바꿔서 fetch

    if (checkRestored(res)) {
        // 복구 전에 연 화면 — 헤더(AppLayout)가 '처음 화면으로'를 띄운다. 학생 화면엔 헤더가 없으니 학생 말투로 선생님을 부르게
        throw new ApiError(409, getTestRun() !== null ? "잠시 멈췄어요. 선생님을 불러 주세요." : "이음노트를 백업 시점으로 복원했습니다. 헤더의 '처음 화면으로'를 눌러 다시 여세요.")
    }
    if (res.status === 401) {
        // 토큰이 가짜거나 만료됨(8시간) → 로그인 화면으로 보내지 않는다 — 보내면 페이지를 새로 불러와 쓰던 글이 사라진다 (P5-3).
        // 토큰도 지우지 않는다: 문지기(RequireLogin · TestModeGuard)가 지금 화면을 그대로 두고, SessionExpired가 그 위에서 비밀번호를 다시 받는다
        // 이 요청에 붙인 토큰이 아직 저장된 그 토큰일 때만 창을 띄운다 — 먼저 난 401로 이미 다시 로그인했으면(토큰이 바뀜) 늦게 온 401이 창을 또 띄우지 않게
        if (getToken() === token) {
            if ((init.method ?? "GET").toUpperCase() === "GET" && !options.background) {
                expiredWhileLoading = true // 화면을 불러오다 만료 — 다시 로그인한 뒤 새로 불러와야 한다
            }
            window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
        }
        // 부른 쪽이 이어서 진행하지 않도록 여기서 멈춘다. 문구는 단추 아래에 보인다 — 학생 화면은 학생 말투로
        throw new ApiError(401, getTestRun() !== null ? "선생님 확인이 끝나면 한 번 더 눌러 주세요." : "로그인이 만료되었습니다. 로그인한 뒤 한 번 더 눌러 주세요.")
    }
    if (!res.ok) {
        throw await failure(res) // 실패하면 화면에 보여 줄 문구를 담아 던진다
    }
    if (token && !options.background) {
        maybeRefresh(token) // 성공한 김에: 토큰 수명의 절반이 지났으면 새 토큰을 받아 둔다 (기다리지 않는다). 폴링은 세션을 늘리지 않는다
    }
    if (res.status === 204) {
        return undefined as T // 204 = 성공했지만 돌려줄 본문이 없음(지우기). 읽을 JSON이 없으니 여기서 끝낸다
    }
    return res.json() // 성공하면 JSON을 파싱해서 돌려준다. <T> 모양으로
}

// 지금 로그인한 상담사 (머리말의 이름에 쓴다)
export function getMe(): Promise<CounselorOut> {
    return apiFetch<CounselorOut>("/api/auth/me")
}

// 내 담당 학생 목록. 위험도가 높은 순서로 온다 (순서는 서버가 정한다)
export function getStudents(): Promise<StudentListItem[]> {
    return apiFetch<StudentListItem[]>("/api/students")
}

// 전교생 명단 (4-9-b): 한 학년도(비우면 올해) 전원, 담당과 무관 — 점수가 없어 열람 기록도 없다. q는 이름의 일부 또는 자리('2-1-7'), year는 학년도 (등록 화면의 자리 확인, F18-g)
export function getRoster(query: { q?: string; year?: number; past?: boolean } = {}): Promise<RosterItem[]> {
    const params = new URLSearchParams()
    if (query.q) {
        params.set("q", query.q)
    }
    if (query.year !== undefined) {
        params.set("year", String(query.year))
    }
    if (query.past) {
        params.set("past", "true") // 지난 학생(전출, 졸업처럼 재학이 아닌 학생)도 함께 (F25-m): 등록 화면의 자리 확인, 외부 검사 결과 화면
    }
    const tail = params.toString()
    return apiFetch<RosterItem[]>(`/api/students/roster${tail ? `?${tail}` : ""}`)
}

// 학생 한 명 등록 (4-9-b → F18-g, 결정 93): 201. 등록한 학생은 내 담당 — 바로 학생 목록에 보인다. 명단(CSV)에만 있던 같은 자리 · 같은 이름의 학생이면 그 학생이 내 담당이 된다.
// 그 자리의 이름이 다르거나 이미 누군가의 학생이면 서버가 409(누구인지 알려 준다)
export function createStudent(body: StudentCreate): Promise<StudentDetail> {
    return apiFetch<StudentDetail>("/api/students", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    })
}

// 학생 한 명 (4-9-d): '학생 정보' 칸을 채우려고 — 자리 · 생년월일 · 관심군까지. 내 학생 또는 담당 없는 학생만(남의 학생은 404)
export function getStudent(studentId: number | string): Promise<StudentDetail> {
    return apiFetch<StudentDetail>(`/api/students/${studentId}`)
}

// 학적 이력의 한 줄 지우기 (F25-o, 결정 155): 잘못 생긴 줄을 바로잡는다. 지금 학년도의 줄을 지우면 학생이 바로 앞 학년도의 자리로 돌아간다(그 자리에 다른 학생이 있으면 409)
export function deleteEnrollment(studentId: number | string, schoolYear: number): Promise<StudentDetail> {
    return apiFetch<StudentDetail>(`/api/students/${studentId}/enrollments/${schoolYear}`, { method: "DELETE" })
}

// 학생 고치기 (4-9-b · d · P5-6): 보낸 칸만 — 이름 · 자리 · 생년월일 · 관심군 · 상담 동의(동의일 · 동의자는 함께). 내 학생 또는 담당 없는 학생만(남의 학생은 404)
export function updateStudent(studentId: number | string, body: StudentUpdate): Promise<StudentDetail> {
    return apiFetch<StudentDetail>(`/api/students/${studentId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    })
}

// 명단을 올릴 때 함께 보내는 것 (F25-n): links는 '같은 학생인지 확인'에서 줄마다 고른 것(줄 번호: 지난해 학생의 번호, 새 학생이면 null),
// graduate는 새 명단에 없는 지난해 맨 위 학년을 졸업으로 처리할지, graduatedOn은 졸업일(비워도 된다)
export type CsvChoices = { links?: Record<number, number | null>; graduate?: boolean; graduatedOn?: string }

// 명단(CSV) 일괄 등록 (4-9-b): dryRun이면 세어 보기만(아무것도 넣지 않는다). 틀린 줄이 있으면 서버가 422로 줄 번호와 이유를 준다.
// 파일은 FormData로 — Content-Type은 브라우저가 경계 문자열과 함께 정하므로 직접 적지 않는다
export function importStudentsCsv(file: File, dryRun: boolean, schoolYear: number, choices: CsvChoices = {}): Promise<CsvResult> {
    const form = new FormData()
    form.append("file", file)
    if (choices.links !== undefined) {
        form.append("links", JSON.stringify(choices.links))
    }
    const query = new URLSearchParams({ school_year: String(schoolYear) }) // 화면에서 고른 학년도 — 학년도 칸을 비운 줄에 적용된다 (결정 61)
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

// 케이스 하나와 학생, 상담일지(최신순), 내 학생의 케이스가 아니면 서버가 404
export function getCase(caseId: string): Promise<CaseDetail> {
    return apiFetch<CaseDetail>(`/api/cases/${caseId}`)
}

// 접수(4-5): 이 학생의 새 케이스를 연다(201). 진행 중인 케이스가 있으면 서버가 409, 내 학생이 아니면 404
export function openCase(studentId: number | string, summary: string | null): Promise<CaseDetail> {
    return apiFetch<CaseDetail>(`/api/students/${studentId}/cases`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ summary }),
    })
}

// 케이스 고치기(4-5): 위험도 · 상태 · 요약 — 보낸 칸만 바뀐다. status: "closed"면 종결(종결 시각은 서버가). 종결한 케이스는 서버가 409
export function updateCase(caseId: number | string, changes: CaseUpdate): Promise<CaseDetail> {
    return apiFetch<CaseDetail>(`/api/cases/${caseId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
    })
}

// 상담일지 쓰기: JSON으로 보낸다(로그인만 폼 형식). 성공하면 서버가 만든 일지(201)를 돌려준다
// 예정 일정에 상담일지 쓰기 (결정 64) — 일시 · 관계는 일정 것, 저장하면 그 일정은 완료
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
        headers: { "Content-Type": "application/json" }, // "본문은 JSON입니다"라는 표시
        body: JSON.stringify(note), // JS 객체를 JSON으로 바꿔서 보낸다
    })
}

// 상담일지 고치기: 보낸 칸만 바뀐다. 성공하면 고쳐진 일지(200)를 돌려준다
export function updateNote(noteId: number, changes: NoteUpdate): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/notes/${noteId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
    })
}

// 케이스 없는 학생의 '기록 한 줄' (F9-a2-①b, 결정 53): 케이스를 만들지 않고 저장 — 담당 없는 학생이면 내가 담당이 된다. 진행 중 케이스가 있으면 서버가 409
export function createStudentNote(studentId: number | string, note: NoteCreate): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/students/${studentId}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(note),
    })
}

// 그 학생의 케이스 없이 적은 기록(살아 있는 것, 최근 것부터) — 학생 화면의 '기록' 목록. 서버가 열람 기록을 남긴다
export function getStudentNotes(studentId: number | string): Promise<NoteOut[]> {
    return apiFetch<NoteOut[]>(`/api/students/${studentId}/notes`)
}

// 내가 지금 쓸 수 있는 검사 목록 (검사 시작 화면). 기본 제공이 먼저, 이름순 (순서는 서버가 정한다)
export function getAssessments(): Promise<AssessmentListItem[]> {
    return apiFetch<AssessmentListItem[]>("/api/assessments")
}

// 검사 시작: 학생 · 검사 · 실시 방식을 보낸다(201). 시작 시각과 상담사는 서버가 정한다
// 외부 검사 결과 (F10): 적기(201) · 고치기 · 지우기(204). 내 학생 또는 담당 없는 학생만(적으면 내 학생이 된다). 목록은 getStudentRuns의 external_results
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

// 그림검사 기록 (F18-d, 결정 90): 적기(201) · 고치기 · 지우기(204, 그림도 함께) · 그림 붙이기(201 — 같은 자리면 바꿔 넣음) · 그림 떼기 · 그림 보기(blob 주소).
// 내 학생 또는 담당 없는 학생만(적으면 내 학생이 된다). 목록은 getStudentRuns의 drawing_records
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
    const form = new FormData()   // 파일은 FormData로 — Content-Type은 브라우저가 정한다
    form.append("part", part)
    form.append("file", image, name)
    return apiFetch<DrawingImageMeta>(`/api/drawing-records/${recordId}/images`, { method: "POST", body: form })
}

export function deleteDrawingImage(imageId: number): Promise<void> {
    return apiFetch<void>(`/api/drawing-images/${imageId}`, { method: "DELETE" })
}

// 그림 보기: <img>는 토큰 헤더를 못 보내므로 받아서 브라우저 안 주소(blob)로 — 쓰고 나면 URL.revokeObjectURL. 서버는 view_drawing_image를 기록한다
export async function fetchDrawingImage(imageId: number): Promise<string> {
    const token = getToken()
    const res = await fetch(`/api/drawing-images/${imageId}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!res.ok) {
        throw await failure(res)
    }
    return URL.createObjectURL(await res.blob())
}

// 인쇄용 검사지 배치표 (F8): 인쇄 화면이 이대로 그린다. 인쇄용이 없는 검사면 서버가 404
export function getSheet(assessmentId: string): Promise<SheetLayout> {
    return apiFetch<SheetLayout>(`/api/assessments/${assessmentId}/sheet`)
}

// 면담 검사지 (F23-b): 검사 시작 화면이 이대로 그려 인쇄한다. 면담 검사지가 없는 검사면 서버가 404
export function getInterviewSheet(assessmentId: string): Promise<InterviewSheetData> {
    return apiFetch<InterviewSheetData>(`/api/assessments/${assessmentId}/interview-sheet`)
}

// 찍은 검사지 읽기 (F8): 사진을 보내면 읽은 답을 돌려준다. 서버는 아무것도 저장하지 않는다 — 채점하기를 눌러야 평소처럼 저장된다. 못 읽으면 422(이유)
export function scanSheet(runId: string, file: Blob): Promise<ScanResult> {
    const form = new FormData()
    form.append("file", file, "sheet")
    return apiFetch<ScanResult>(`/api/runs/${runId}/scan`, { method: "POST", body: form })
}

// 종이 입력(paper)만 실시일(학생이 답한 날, "2026-10-20")을 같이 보낸다 — 화면 실시에 보내면 서버가 422
export function startRun(studentId: number, assessmentId: string, mode: RunMode, administeredOn?: string): Promise<RunOut> {
    return apiFetch<RunOut>("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ student_id: studentId, assessment_id: assessmentId, mode, ...(mode === "paper" && { administered_on: administeredOn }) }),
    })
}

// 학생 검사 화면용 문항(⑦): 안내문 · 보기 · 문항 글만 온다. 이미 제출한 검사면 서버가 409
export function getRunForm(runId: string): Promise<RunForm> {
    return apiFetch<RunForm>(`/api/runs/${runId}/form`)
}

// 문항 하나 저장(204): 고른 보기 또는 건너뛰기 + 한 줄. 같은 문항을 다시 보내면 서버가 통째로 바꾸므로 한 줄도 늘 같이 보낸다
export function saveAnswer(runId: string, no: number, answer: AnswerIn): Promise<void> {
    return apiFetch<void>(`/api/runs/${runId}/answers/${no}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(answer),
    })
}

// 제출(204): 채점은 서버가 한다. 점수도 위기 여부도 돌아오지 않는다 (학생 화면 무반응 원칙)
// 먼저 묻는 질문의 응답 저장(204) (F23-e): 번호 없이 문항보다 먼저 묻는 질문의 답. 다시 보내면 서버가 바꾸고 바뀌기 전 답을 기록에 남긴다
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

// 잘못 시작한 실시 지우기(4-2-c): 답이 하나도 저장되지 않은 실시만 — 아니면 서버가 409로 막는다. 내 학생 것이 아니면 404
export function deleteRun(runId: number): Promise<void> {
    return apiFetch<void>(`/api/runs/${runId}`, { method: "DELETE" })
}

// 상담사용 결과(④): 문항별 응답 · 점수 · 학생의 말 · 총점 · 위기 알림. 열 때마다 서버에 열람 기록이 남는다. 내 학생 것이 아니면 404
export function getRun(runId: string): Promise<RunDetail> {
    return apiFetch<RunDetail>(`/api/runs/${runId}`)
}

// 학생별 검사 이력: 학생 기본 정보 + 실시 목록(최근 것부터). 열 때마다 열람 기록이 남는다. 내 학생이 아니면 404
export function getStudentRuns(studentId: number | string): Promise<StudentRuns> {
    return apiFetch<StudentRuns>(`/api/students/${studentId}/runs`)
}

// 상담일지 지우기 = 폐기 대기로 (P5-5): 목록에서 빠지고 케이스의 '지운 일지'에 남는다. 성공하면 204 - 돌려받는 것이 없다
export function discardNote(noteId: number): Promise<void> {
    return apiFetch<void>(`/api/notes/${noteId}`, { method: "DELETE" })
}

// 지운 일지 되살리기 (P5-5) — 종결한 케이스 · 살아 있는 일지는 서버가 409
export function restoreNote(noteId: number): Promise<NoteOut> {
    return apiFetch<NoteOut>(`/api/notes/${noteId}/restore`, { method: "POST" })
}

// 나이스 분류 목록 (F9-a): 서버의 data/neis_types.json — 일지 칸의 상담구분 고르기. 한 번 받으면 기억한다(서버가 도는 동안 바뀌지 않는다), 실패하면 다음에 다시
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

// 대시보드(①): 띠 · 숫자 · 담당 학생 · 알림 내역 · 오늘 일정 · 메모를 한 번에. 열 때마다 열람 기록이 남는다
export function getDashboard(): Promise<DashboardOut> {
    return apiFetch<DashboardOut>("/api/dashboard")
}

// 메모 쓰기(201) · 고치기 · 지우기(204). 내 메모가 아니면 서버가 404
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

// 일정 (4-6): 잡기(201) · 고치기(완료 · 취소 · 시각 · 메모) · 학생의 다음 일정(예정인 것만, 가까운 순). 내 것이 아니면 서버가 404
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

// 기간 조회 (4-11): from 0시부터 to 23:59까지 내 일정, 취소 빼고, 시각순 — 월간 화면이 격자 첫 칸~마지막 칸으로 부른다 (두 달 상한, 서버 422)
export function getSchedule(from: string, to: string): Promise<ScheduleItemOut[]> {
    return apiFetch<ScheduleItemOut[]>(`/api/schedule?from=${from}&to=${to}`)
}

// 달력의 공휴일 (F25-c, 결정 144): 그 기간의 공휴일을 날짜순으로. 월간 화면이 일정과 같은 기간으로 부른다
export function getHolidays(from: string, to: string): Promise<HolidayOut[]> {
    return apiFetch<HolidayOut[]>(`/api/holidays?from=${from}&to=${to}`)
}

// 이 학생의 예정 일정 — 오늘 0시부터, 가까운 순 (케이스 화면의 '다음 일정')
export function getStudentSchedule(studentId: number | string): Promise<ScheduleItemOut[]> {
    return apiFetch<ScheduleItemOut[]>(`/api/students/${studentId}/schedule`)
}

// 위기 알림 확인 처리(4-2): 누가 · 언제 확인했는지 서버가 남긴다. 이미 확인된 알림이면 처음 것이 그대로 돌아온다
export function ackAlert(alertId: number): Promise<AlertAckOut> {
    return apiFetch<AlertAckOut>(`/api/alerts/${alertId}/ack`, { method: "POST" })
}

// 머리말 알림 창 (F2): 처음 열 때는 미확인 전부 + 확인한 알림 20건, '더 보기'는 before(앞 장의 마지막 번호)로 이어서. 부를 때마다 서버에 열람 기록 한 줄
export function getAlerts(before?: number): Promise<AlertListOut> {
    return apiFetch<AlertListOut>(before === undefined ? "/api/alerts" : `/api/alerts?before=${before}`)
}

// 새 알림 폴링: 수와 번호만 — 머리말이 몇 초마다 부른다(F2 — 어느 화면에서든 수가 보이게, 전엔 홈만) (열람 기록이 남지 않는 주소)
export function getPendingAlerts(): Promise<PendingAlerts> {
    return apiFetch<PendingAlerts>("/api/alerts/pending", {}, { background: true }) // 뒤에서 혼자 부르는 요청 — 401이어도 화면을 새로 불러오지 않는다
}

// 백업 상태 (F5-2b '관리' 창): 창을 열 때 한 번 — 마지막 백업 시각 · 실패 한 줄. 학생 정보가 없어 열람 기록은 남지 않는다
export function getBackupStatus(): Promise<BackupStatus> {
    return apiFetch<BackupStatus>("/api/backup", {}, { background: true }) // 헤더 창이 받는 값 — 401이어도 화면 전체를 새로 불러오지 않게
}

// 지금 백업 (F5-2b): 끝나면 새 상태. 실패 까닭은 서버가 한 줄(detail)로 — 접속기록에 누른 상담사 한 줄
export function backupNow(): Promise<BackupStatus> {
    return apiFetch<BackupStatus>("/api/backup", { method: "POST" })
}

// ── 다른 기기에서 실시 (F6, 결정 72) ──

// 상담사 쪽: 실시에 1회용 코드를 만든다(있으면 새것으로). 상태는 3초마다 background로 — 401이어도 만료 창을 띄우지 않는다
export function createRunCode(runId: string): Promise<RunCodeOut> {
    return apiFetch<RunCodeOut>(`/api/runs/${runId}/code`, { method: "POST" })
}

export function getRunCode(runId: string): Promise<RunCodeOut> {
    return apiFetch<RunCodeOut>(`/api/runs/${runId}/code`, {}, { background: true })
}

// 학생 기기 쪽: 토큰은 이 탭에만(sessionStorage) — 상담사 토큰(localStorage)과 다른 칸이고, 탭을 닫으면 사라진다
export const TAKE_KEY = "ieumnote.take"

export function getTakeToken(): string | null {
    return sessionStorage.getItem(TAKE_KEY)
}

export function clearTakeToken(): void {
    sessionStorage.removeItem(TAKE_KEY)
}

// 코드를 연다. 실시 코드면 토큰을 받아 두고(run), 학급 세션 코드면 번호 목록을 돌려준다(class, F7). 틀리면 404 · 이미 열렸으면 409 · 여러 번 틀리면 429 — 문구는 서버의 것 그대로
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

// 학급 실시(F7): 출석번호를 고르면 그 학생의 실시 토큰 — 이미 제출한 번호면 409, 명단에 없으면 404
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

// 상담사 쪽 학급 세션 (F7): 열기 · 열린 것 목록 · 현황(5초마다 background) · 닫기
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

// ── 실적 내보내기 (F9-b) ──
function neisParams(query: NeisQuery): string {
    const params = new URLSearchParams({ pending: query.pending ? "true" : "false" })
    if (query.start) params.set("start", query.start)
    if (query.end) params.set("end", query.end)
    return params.toString()
}

export function getNeisRows(query: NeisQuery): Promise<NeisList> {
    return apiFetch<NeisList>(`/api/exports/neis?${neisParams(query)}`)
}

// 파일 내려받기: apiFetch와 같은 문(토큰 · 만료 · 복구 표시)을 지나되 JSON이 아니라 파일(blob)을 받아 브라우저가 저장하게 한다. 파일 이름은 서버의 Content-Disposition에서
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

export function downloadNeisFile(query: NeisQuery): Promise<void> {   // 값 셋(상담분류 · Wee설치여부 · 상담사소속)은 서버가 학교 설정 · 내 나이스 값에서 (F14-a)
    return apiDownload("/api/exports/neis/file", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ start: query.start || null, end: query.end || null, pending: query.pending }),
    })
}

export function markNeisUploaded(keys: string[], uploaded: boolean): Promise<{ updated: number }> {
    return apiFetch<{ updated: number }>("/api/exports/neis/uploaded", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ keys, uploaded }) })
}

// 상담관리대장 (F9-b-②): 기간의 줄(열람 기록이 남는다) · 엑셀 · '결재 상신'(화면의 이름. 앞 이름은 '결재 올림')
export function getLedger(start: string, end: string): Promise<LedgerOut> {
    return apiFetch<LedgerOut>(`/api/exports/ledger?${new URLSearchParams({ start, end })}`)
}

export function downloadLedgerFile(start: string, end: string, hideNames: boolean): Promise<void> {
    return apiDownload("/api/exports/ledger/file", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ start, end, hide_names: hideNames }) })
}

export function submitLedger(until: string | null): Promise<{ ledger_until: string | null }> {
    return apiFetch<{ ledger_until: string | null }>("/api/exports/ledger/submitted", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ until }) })
}

// 검사 결과 파일 · 실적 집계 (F9-c)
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

// 학생별 상담기록 · 상담 사실 확인서 (F9-b-③): 상세 일지 · 외부 제출 문서라 열람 기록이 남는다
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

// 문서 양식 (F9-b-④): 고친 양식은 학교 공용 한 줄 — 저장 · 기본 양식으로
export function getForm(kind: FormKind): Promise<FormOut> {
    return apiFetch<FormOut>(`/api/exports/forms/${kind}`)
}

export function saveForm(kind: FormKind, spec: FormSpec): Promise<FormOut> {
    return apiFetch<FormOut>(`/api/exports/forms/${kind}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(spec) })
}

export function resetForm(kind: FormKind): Promise<FormOut> {
    return apiFetch<FormOut>(`/api/exports/forms/${kind}`, { method: "DELETE" })
}

// 학교 설정 (F14-a): 학교 공용 설정(이름 · Wee 설치 · 2학기 시작일 · 교시)과 내 나이스 값 — 저장은 각각, 응답은 둘 다
export function getSettings(): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings")
}

export function saveSchoolSettings(body: Omit<SchoolSettings, "updated_at" | "updated_by" | "seal">): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings/school", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function saveMySettings(body: MySettings): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings/me", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

// 직인 그림 (F25-q, 결정 157): 올리기(이미 있으면 바꿔 넣는다)와 지우기. 응답은 설정 전체이고 학교 설정의 seal에 그림의 사실이 실린다
export function uploadSeal(image: Blob, name: string): Promise<SettingsOut> {
    const form = new FormData()   // 파일은 FormData로 보낸다. Content-Type은 브라우저가 정한다
    form.append("file", image, name)
    return apiFetch<SettingsOut>("/api/settings/seal", { method: "PUT", body: form })
}

export function deleteSeal(): Promise<SettingsOut> {
    return apiFetch<SettingsOut>("/api/settings/seal", { method: "DELETE" })
}

// 직인 그림 받기: <img>는 토큰 헤더를 못 보내므로 받아서 브라우저 안 주소(blob)로 둔다. 다 쓰면 URL.revokeObjectURL
export async function fetchSeal(): Promise<string> {
    const token = getToken()
    const res = await fetch("/api/settings/seal", { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!res.ok) {
        throw await failure(res)
    }
    return URL.createObjectURL(await res.blob())
}

// 직인 그림을 넣어 인쇄한다는 기록(접속기록 print_seal, 덧붙임에 서류 이름). 인쇄 창을 열기 직전에 부르고, 이 요청이 끝난 뒤에만 직인을 종이에 찍는다
export function logSealUse(document: string): Promise<void> {
    return apiFetch<void>("/api/settings/seal/uses", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ document }) })
}

// 검사 등록기 (F11): 검사 관리 목록 · 등록 검사 하나 · 새로 · 고치기 · 초안 삭제(204) · 엑셀 양식 · 엑셀 가져오기(저장 없음)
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

// 학생 기기의 요청: 실시 토큰만 붙인다. 상담사용 apiFetch를 거치지 않는다 — 401이 와도 상담사 만료 창이 아니라 그 자리의 문구로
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

// 학생 기기가 이 검사를 아직 해도 되는지 묻는다 (F23-l). 안 되면 401이고 문구는 서버의 것이다:
// 코드를 다시 만들었거나, 시간이 지났거나, 상담사가 학급 세션을 닫았다
export function takeStatus(): Promise<{ finished: boolean }> {
    return takeFetch<{ finished: boolean }>("/api/take/status")
}

// ── 축어록 (F12, 결정 23) ──
// 화면 한 번에: 회기 · 학생 · 녹음 동의 · 엔진 상태 · 축어록(없으면 null). 변환 중엔 3초마다 다시 부른다
export function getTranscriptPage(noteId: number | string): Promise<TranscriptPage> {
    return apiFetch<TranscriptPage>(`/api/notes/${noteId}/transcript`)
}

// 음성 파일 올리기 → 202 queued(서버가 뒤에서 변환). 동의 없으면 422, 엔진 없으면 503
export function uploadTranscriptAudio(noteId: number | string, file: File): Promise<TranscriptOut> {
    const form = new FormData()
    form.append("file", file)
    return apiFetch<TranscriptOut>(`/api/notes/${noteId}/transcript`, { method: "POST", body: form })
}

// 직접 입력 — 줄마다 발화 하나('상담사:' · '학생:' 머리는 발화자로)
export function createTypedTranscript(noteId: number | string, text: string): Promise<TranscriptOut> {
    return apiFetch<TranscriptOut>(`/api/notes/${noteId}/transcript/typed`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) })
}

// 검수 저장 — 발화 수는 그대로, 글 · 발화자 · 확인 표시만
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

// 음성 듣기: <audio>는 토큰 헤더를 못 보내므로 받아서 브라우저 안 주소(blob)로 — 쓰고 나면 URL.revokeObjectURL. 서버는 play_audio를 기록한다
export async function fetchTranscriptAudio(transcriptId: number): Promise<string> {
    const token = getToken()
    const res = await fetch(`/api/transcripts/${transcriptId}/audio`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!res.ok) {
        throw await failure(res)
    }
    return URL.createObjectURL(await res.blob())
}

// AI 도우미 (F13, 결정 83): 상태 · 일지 초안 · 축어록 요약 — 이 PC의 모델(Ollama)이 쓴다. 학생 이름은 서버가 가려 보내고, 결과는 저장되지 않는다(검토해 칸에 넣을 때 상담일지로)
export function getAssistantStatus(): Promise<AssistantStatus> {
    return apiFetch<AssistantStatus>("/api/assistant/status")
}

export function draftNote(body: DraftIn): Promise<DraftOut> {
    return apiFetch<DraftOut>("/api/assistant/draft", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
}

export function summarizeTranscript(transcriptId: number): Promise<AiSummaryOut> {
    return apiFetch<AiSummaryOut>(`/api/transcripts/${transcriptId}/summary`, { method: "POST" })
}

// 첫 등록 · 상담사 계정 (F16): 상담사가 하나도 없으면 /setup — 한 번만 열린다. 그 뒤 계정은 관리자가 학교 설정에서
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

// 잠금 해제 PIN (F20-b · F20-c, 결정 96): current는 지금 PIN — 아직 PIN이 없으면(처음 정할 때) 계정 비밀번호, PIN을 잊었을 때도 계정 비밀번호
export function setMyPin(current: string, pin: string): Promise<void> {
    return apiFetch<void>("/api/counselors/me/pin", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current, pin }) })
}

export function removeMyPin(current: string): Promise<void> {
    return apiFetch<void>("/api/counselors/me/pin/remove", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current }) })
}

// 이 PC의 이음노트 (F16-b): 설치형에서 학교 바꾸기 · 새 학교 · 가져오기 · 복구 코드 · 교내망 · 모델 받기 · AI 도우미 설치 — routers/system.py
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

// AI 모델 · 엔진 (F16-d): 내장 llama-server — 받기 · 고르기 · 켜기 끄기 · 삭제. 음성 인식 모델도 고르기 · 삭제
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

// 학교를 바꾸거나 교내망 설정을 바꾸면 서버가 잠시 꺼졌다 켜진다 — 꺼질 때까지(최대 10초), 다시 켜질 때까지(최대 2분) 기다린다
export async function waitForRestart(): Promise<void> {
    const up = async () => { try { return (await fetch("/api/health", { cache: "no-store" })).ok } catch { return false } }
    const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
    for (let i = 0; i < 20 && (await up()); i++) await sleep(500)
    for (let i = 0; i < 240; i++) {
        if (await up()) return
        await sleep(500)
    }
}

// 백업 · 복원 (F16-c, 결정 86): 폴더(USB) · 목록 · 파일 내려받기 · 백업 파일 + 이메일 + 비밀번호로 새 학교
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
