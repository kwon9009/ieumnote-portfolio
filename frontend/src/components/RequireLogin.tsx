import { Navigate, Outlet } from "react-router"

import { getToken } from "../api"

// 문지기: 토큰이 없으면 로그인 화면으로 돌려보내고, 있으면 안쪽 화면을 그대로 보여 준다
// 토큰이 '있는지'만 본다. 진짜인지, 만료됐는지는 서버가 판단하고, 401이 오면 apiFetch가 처리한다
function RequireLogin() {
    if (!getToken()) {
        return <Navigate to="/login" replace /> // replace : 뒤로 가기로 로그인 화면에 돌아오지 않게
    }
    return <Outlet /> // App.tsx에서 이 Route 안쪽에 적은 화면 중, 지금 주소에 맞는 것이 이 자리에 들어간다
}

export default RequireLogin
