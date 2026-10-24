import { Navigate, Outlet } from "react-router"

import { getToken } from "../api"
import SessionExpired from "./SessionExpired"

// 문지기: 토큰이 없으면 로그인 화면으로 돌려보내고, 있으면 안쪽 화면을 그대로 보여 준다
// 토큰이 '있는지'만 본다. 진짜인지, 만료됐는지는 서버가 판단하고, 401이 오면 apiFetch가 알리고 SessionExpired가 그 자리에서 비밀번호를 다시 받는다 (P5-3)
function RequireLogin() {
    if (!getToken()) {
        return <Navigate to="/login" replace /> // replace : 뒤로 가기로 로그인 화면에 돌아오지 않게
    }
    return (
        <>
            <Outlet /> {/* App.tsx에서 이 Route 안쪽에 적은 화면 중, 지금 주소에 맞는 것이 이 자리에 들어간다 */}
            <SessionExpired /> {/* 로그인한 모든 화면(학생 검사 화면 포함) 위에 — 평소엔 아무것도 그리지 않는다 */}
        </>
    )
}

export default RequireLogin
