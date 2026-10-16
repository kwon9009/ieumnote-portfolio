// 백엔드 스키마(backend/app/schemas/*.py)와 같은 모양. 백엔드와 화면이 나눠 가진 계약서의 화면 쪽 사본
// 백엔드 스키마를 바꾸면 여기도 같이 바꾼다

// POST /api/auth/login의 응답 (schemas/auth.py의 TokenOut)
export type TokenOut = {
    access_token: string
    token_type: string
}
