// 서버(API)와 이야기하는 코드는 전부 이 파일에 모아둔다. (src/api.ts)
// 토큰을 넣어 두고 꺼내는 일, 실패 이유를 화면에 표시하는 일을 한 곳에서 한다
import type { TokenOut } from "./types"

const TOKEN_KEY = "ieumnote.token" // 브라우저 저장소(localStorage)에 토큰을 넣어 둘 이름

export function getToken(): string | null {        // export : 외부에서 이 함수를 쓸 수 있게 내보낸다
    // 브라우저 저장소(localStorage)에서 토큰을 꺼낸다. 없으면 null을 반환
    return localStorage.getItem(TOKEN_KEY)
}

export function saveToken(token: string) {
    localStorage.setItem(TOKEN_KEY, token) // 브라우저 저장소(localStorage)에 토큰을 넣는다
}

export function clearToken() {
    localStorage.removeItem(TOKEN_KEY) // 브라우저 저장소(localStorage)에서 토큰을 지운다
}

// 서버가 실패로 답했을 때 던지는 오류. 상태 번호(401, 404, 422 ...)를 같이 들고 다닌다
export class ApiError extends Error {
    status: number  // 상태 번호(401, 404, 422 ...)를 들고 다니는 속성

    constructor(status: number, message: string) {  // 생성자: 객체를 만들 때 호출되는 함수
        super(message)
        this.status = status
    }
}

// 실패한 응답에서 화면에 보여 줄 문구를 꺼낸다
async function errorMessage(res: Response): Promise<string> {
    if (res.status === 502) {
        return "서버에 연결할 수 없습니다." // 백엔드가 꺼져 있으면 Vite가 502로 대신 답한다
    }
    try {
        const body = await res.json() // await : 비동기 함수가 끝날 때까지 기다린다 / res.json() : 응답 본문을 JSON으로 파싱
        if (typeof body.detail === "string") {      // detail : 서버가 정한 실패 이유 문구가 있으면 그대로 화면에 표시
            return body.detail // 우리 서버가 정한 한국어 문구 (예: "이메일 또는 비밀번호가 올바르지 않습니다.")
        }
    } catch {
        // 본문이 JSON이 아니면 아래 기본 문구
    }
    return `요청을 처리하지 못했습니다. (${res.status})`
}

// 로그인: 폼 형식으로 보내고(JSON이면 422), 성공하면 토큰을 저장한다.
export async function login(email: string, password: string): Promise<void> {
    const res = await fetch("/api/auth/login", {
        method: "POST",
        body: new URLSearchParams({ username: email, password }), // 폼 형식. 이메일은 username 칸에
    })
    if (!res.ok) {
        throw new ApiError(res.status, await errorMessage(res)) // 실패하면 화면에 보여 줄 문구를 담아 던진다
    }
    const data: TokenOut = await res.json() // 성공하면 JSON을 파싱하고
    saveToken(data.access_token) // 토큰을 브라우저 저장소(localStorage)에 넣는다
}
