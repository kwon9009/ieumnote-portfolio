import { Navigate, Outlet, useLocation } from "react-router"

import { getTestRun } from "../testMode"

// 검사 모드에서는 지금 실시 중인 검사 화면만 연다. 뒤로 가기나 주소 입력으로 다른 화면에 가도 돌려보낸다
function TestModeGuard() {
    const location = useLocation()
    const testRun = getTestRun()
    const takePath = `/runs/${testRun}/take`
    if (testRun !== null && location.pathname !== takePath) {
        return <Navigate to={takePath} replace />
    }
    return <Outlet />
}

export default TestModeGuard
