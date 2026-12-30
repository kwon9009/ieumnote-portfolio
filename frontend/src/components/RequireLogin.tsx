import { Navigate, Outlet } from "react-router"

import { getToken } from "../api"
import SessionExpired from "./SessionExpired"

// 토큰이 있는지만 확인한다. 만료 여부는 서버가 판단하고, 401이면 SessionExpired가 로그인 창을 띄운다
function RequireLogin() {
    if (!getToken()) {
        return <Navigate to="/login" replace />
    }
    return (
        <>
            <Outlet />
            <SessionExpired />
        </>
    )
}

export default RequireLogin
