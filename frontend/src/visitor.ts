// 체험판에서 방문자의 DB를 브라우저에 보관한다. 서버 쪽은 backend/app/core/visitors.py에 있다
// 서버리스 인스턴스끼리 저장소를 공유하지 않아서, 어느 인스턴스로 가도 이어지도록 DB를 들고 다닌다
//
// 1. 요청마다 "번호.판"을 헤더로 보낸다(처음이면 new)
// 2. 서버에 그 판이 없으면 보관한 DB를 붙여 같은 요청을 다시 보낸다
// 3. DB가 바뀌면 응답에 새 DB가 함께 오고, 그것을 보관한다
//
// 체험판에서만 window.fetch를 감싸므로(main.tsx) 화면 코드는 달라지지 않는다
const HEADER = "X-Ieumnote-Visitor"
const NEW = "new"
const ENVELOPE = "application/x-ieumnote-envelope" // [헤더 길이 4바이트][헤더 JSON][본문][DB]
const RESEND = "/api/trial/resend"
const MARK_KEY = "ieumnote.visitor" // "번호.판"
const DATA_KEY = "ieumnote.visitor.data" // 암호화된 DB(base64)
const CODE_TRIES = 6 // 코드를 만든 방문자를 찾을 때까지 다시 보내는 횟수
const CODE_GAP = 1200 // ms
const LAST = "/api/take/submit" // 학생 기기의 마지막 요청
// 제출한 뒤 다시 보내는 간격(ms). 상담사의 화면이 아는 인스턴스까지 제출을 전하기 위해서다
const FOLLOWS = [1500, 4000, 8000]

type Bytes = Uint8Array<ArrayBuffer>
type Send = (address: string, init: RequestInit) => Promise<Response>
// ask: DB를 붙여 다시 보낸다, restart: 처음부터 시작한다, away: 이 인스턴스가 모르는 코드
type Opened = Response | "ask" | "restart" | "away"

let memory: { mark: string; data: string } | null = null // localStorage가 꽉 찼을 때 쓴다

function keep(mark: string, data: string): void {
    try {
        localStorage.setItem(DATA_KEY, data)
        localStorage.setItem(MARK_KEY, mark)
        memory = null
    } catch {
        memory = { mark, data }
    }
}

function forget(): void {
    memory = null
    localStorage.removeItem(MARK_KEY)
    localStorage.removeItem(DATA_KEY)
}

function keptData(): string | null {
    return memory?.data ?? localStorage.getItem(DATA_KEY)
}

// localStorage에는 문자열만 저장할 수 있다
function toText(bytes: Bytes): string {
    let letters = ""
    for (let at = 0; at < bytes.length; at += 0x8000) { // 한 번에 넘길 수 있는 인자의 수에 제한이 있다
        letters += String.fromCharCode(...bytes.subarray(at, at + 0x8000))
    }
    return btoa(letters)
}

function toBytes(text: string): Bytes {
    return Uint8Array.from(atob(text), (letter) => letter.charCodeAt(0))
}

async function open(res: Response): Promise<Opened> {
    if (res.headers.get("Content-Type") !== ENVELOPE) {
        const mark = res.headers.get(HEADER) // DB가 너무 크면 번호만 온다
        if (mark !== null) {
            keep(mark, keptData() ?? "")
        }
        return res
    }
    const bytes = new Uint8Array(await res.arrayBuffer())
    const start = 4 + new DataView(bytes.buffer).getUint32(0)
    const head = JSON.parse(new TextDecoder().decode(bytes.subarray(4, start)))
    if (head.kind !== "answer") {
        return head.kind
    }
    const end = start + head.size
    keep(head.mark, toText(bytes.subarray(end)))
    // 204에는 빈 본문도 넣을 수 없다
    return new Response(head.size > 0 ? bytes.slice(start, end) : null, { status: head.status, headers: head.headers })
}

function refill(path: string, method: string, headers: Headers, body: ArrayBuffer, data: string): Blob {
    const carried: [string, string][] = []
    headers.forEach((value, name) => carried.push([name, value]))
    const head = new TextEncoder().encode(JSON.stringify({ method, path, headers: carried, size: body.byteLength }))
    const length = new Uint8Array(4)
    new DataView(length.buffer).setUint32(0, head.length)
    return new Blob([length, head, body, toBytes(data)], { type: ENVELOPE })
}

async function deliver(send: Send, request: Request): Promise<Response> {
    const { pathname, search } = new URL(request.url)
    const { method, signal, keepalive } = request
    const body = await request.arrayBuffer() // 다시 보낼 수 있도록 본문을 먼저 읽어 둔다
    const headers = new Headers(request.headers)
    const first = async (mark: string) => {
        headers.set(HEADER, mark)
        return open(await send(pathname + search, { method, headers, body: body.byteLength > 0 ? body : undefined, signal, keepalive }))
    }

    const once = async () => {
        let answer = await first(memory?.mark ?? localStorage.getItem(MARK_KEY) ?? NEW)
        if (answer === "ask") {
            const data = keptData()
            answer = !data ? "restart" : await open(await send(RESEND, { method: "POST", body: refill(pathname + search, method, headers, body, data), signal }))
        }
        if (answer === "restart") { // 체험판이 새로 배포되어 이전 DB를 열 수 없는 경우
            forget()
            answer = await first(NEW)
        }
        return answer
    }

    let answer = await once()
    for (let tries = 1; answer === "away" && tries < CODE_TRIES; tries++) {
        await new Promise((done) => setTimeout(done, CODE_GAP))
        answer = await once()
    }
    if (answer === "away") { // 아무 인스턴스도 모르는 코드면 번호 없이 보내서 일반 오류 문구를 받는다
        headers.delete(HEADER)
        answer = await send(pathname + search, { method, headers, body, signal })
    }
    if (typeof answer === "string") {
        // 연결 오류와 같은 안내가 나오게 한다
        throw new TypeError(`체험판 서버의 답을 알 수 없습니다: ${answer}`)
    }
    return answer
}

export function carryVisitorData(): void {
    const original = window.fetch.bind(window)
    window.fetch = (input, init) => {
        const request = new Request(input, init)
        const { origin, pathname } = new URL(request.url)
        if (origin !== window.location.origin || !pathname.startsWith("/api/") || pathname === "/api/health") {
            return original(request)
        }
        // 다른 탭까지 포함해 요청을 하나씩 보낸다. 겹치면 인스턴스가 늘어나 DB가 갈라진다
        // Web Locks는 https와 localhost에서만 쓸 수 있다
        const locks: LockManager | undefined = navigator.locks
        const answer = locks ? locks.request("ieumnote.visitor", () => deliver(original, request)) : deliver(original, request)
        if (pathname === LAST) {
            const headers = { Authorization: request.headers.get("Authorization") ?? "" }
            answer.then((res) => {
                if (res.ok) {
                    // 실패해도 괜찮다. 학생 화면은 이미 끝났다
                    FOLLOWS.forEach((wait) => setTimeout(() => window.fetch("/api/take/status", { headers }).catch(() => {}), wait))
                }
            }, () => {})
        }
        return answer
    }
}
