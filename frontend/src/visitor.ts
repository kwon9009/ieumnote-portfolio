// 체험판 방문자의 자료를 브라우저가 들고 다닌다. 까닭과 서버 쪽은 backend/app/core/visitors.py에 적었다.
// 서버가 여러 대이고 저장소가 저마다 따로라서, 다음 요청이 어느 서버로 가도 이어지게 한다.
// - 요청마다 내 번호와 판('번호.판')을 머리글에 적어 보낸다. 처음이면 new
// - 답이 봉투에 담겨 오면 열어서, 답은 화면에 넘기고 함께 온 자료(암호화한 내 DB)는 보관한다
// - 내 자료가 없는 서버가 달라고 하면, 보관한 자료를 붙여 같은 요청을 다시 보낸다
// - 휴대폰으로 코드를 넣었는데 그 코드를 만든 방문자가 없는 서버에 닿으면, 잠시 뒤 다시 보낸다. 검사를 제출한 뒤에는 몇 번 더 물어 답이 담긴 자료를 퍼뜨린다
// api.ts와 화면들은 이 일을 모른다: 체험판으로 빌드했을 때만 window.fetch를 바꿔 끼운다(main.tsx)
const HEADER = "X-Ieumnote-Visitor"
const NEW = "new"
const ENVELOPE = "application/x-ieumnote-envelope" // [머리 길이 4바이트][머리 JSON][본문][내 자료]
const RESEND = "/api/trial/resend"
const MARK_KEY = "ieumnote.visitor" // 보관한 '번호.판'. 같은 브라우저의 탭들이 함께 쓴다
const DATA_KEY = "ieumnote.visitor.data" // 보관한 자료(base64)
const CODE_TRIES = 6 // 코드를 만든 방문자를 찾아 보내 보는 횟수. 상담사 화면이 3초마다 묻고 다니므로 그사이에 그 방문자를 아는 서버가 는다
const CODE_GAP = 1200 // 다시 보내기까지 기다리는 밀리초
const LAST = "/api/take/submit" // 휴대폰이 마지막으로 보내는 요청. 이 답이 상담사 화면과 다른 서버에 닿으면 상담사 화면은 제출을 모른다
const FOLLOWS = [1500, 4000, 8000] // 제출한 뒤 다시 묻는 때(밀리초)

type Bytes = Uint8Array<ArrayBuffer>
type Send = (address: string, init: RequestInit) => Promise<Response>
type Opened = Response | "ask" | "restart" | "away" // 답, 보관한 자료를 달라, 그 자료로는 이어 갈 수 없으니 새로 시작하라, 그 코드를 만든 방문자가 이 서버에 없다

let memory: { mark: string; data: string } | null = null // 브라우저 저장소가 꽉 찼을 때 이 창에서만 쓰는 자리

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

// 브라우저 저장소에는 글자만 넣을 수 있어 base64로 바꾼다
function toText(bytes: Bytes): string {
    let letters = ""
    for (let at = 0; at < bytes.length; at += 0x8000) { // 한 번에 넘길 수 있는 인자 수에 끝이 있어 나눠서 바꾼다
        letters += String.fromCharCode(...bytes.subarray(at, at + 0x8000))
    }
    return btoa(letters)
}

function toBytes(text: string): Bytes {
    return Uint8Array.from(atob(text), (letter) => letter.charCodeAt(0))
}

async function open(res: Response): Promise<Opened> {
    if (res.headers.get("Content-Type") !== ENVELOPE) {
        const mark = res.headers.get(HEADER) // 자료가 너무 커서 번호만 온 답: 자료는 앞서 받은 것을 그대로 둔다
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
    return new Response(head.size > 0 ? bytes.slice(start, end) : null, { status: head.status, headers: head.headers }) // 본문이 없는 답(204)에는 빈 글도 넣을 수 없다
}

// 보관한 자료를 붙인 봉투: 어느 서버가 받아도 이 요청 하나로 끝나도록 원래 요청과 자료를 함께 넣는다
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
    const body = await request.arrayBuffer() // 다시 보낼 수 있게 먼저 다 읽어 둔다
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
        if (answer === "restart") { // 체험판이 새 판으로 바뀌어 옛 자료를 열 수 없을 때: 처음 상태의 새 방문자가 된다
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
    if (answer === "away") { // 어느 서버도 모르는 코드: 번호 없이 보내면 '코드가 맞지 않거나 시간이 지났어요'라는 평소의 답이 온다
        headers.delete(HEADER)
        answer = await send(pathname + search, { method, headers, body, signal })
    }
    if (typeof answer === "string") {
        throw new TypeError(`체험판 서버의 답을 알 수 없습니다: ${answer}`) // fetch의 연결 오류와 같은 종류로 던져, 화면이 '서버에 연결할 수 없습니다'로 알린다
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
        // 한 번에 하나씩 보낸다(같은 브라우저의 탭 모두에서). 겹쳐 보내면 서버가 더 켜지고 자료가 갈라져, 서버가 합칠 때까지 방금 적은 것이 안 보일 수 있다.
        // 줄을 세우는 기능(Web Locks)은 https와 localhost에만 있다. 없으면 그냥 보낸다
        const locks: LockManager | undefined = navigator.locks
        const answer = locks ? locks.request("ieumnote.visitor", () => deliver(original, request)) : deliver(original, request)
        if (pathname === LAST) {
            const headers = { Authorization: request.headers.get("Authorization") ?? "" }
            answer.then((res) => {
                if (res.ok) {
                    FOLLOWS.forEach((wait) => setTimeout(() => window.fetch("/api/take/status", { headers }).catch(() => {}), wait)) // 못 물었으면 그만이다. 학생 화면은 이미 끝났다
                }
            }, () => {})
        }
        return answer
    }
}
