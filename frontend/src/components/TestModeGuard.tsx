import { Navigate, Outlet, useLocation } from "react-router"

import { getTestRun } from "../testMode"

// 두 번째 문지기: 이 탭이 검사 모드면 '그 검사 화면' 말고는 열지 않는다
// 상담사 화면도, 다른 실시의 검사 화면도(방문 기록에 남은 옛 검사 주소 — 다른 학생의 답이 보일 수 있다) 그 검사 화면으로 돌려보낸다
// 뒤로 가기 · 주소 입력 · 새로고침 모두 여기를 지난다. 검사 모드를 끝내는 길은 검사 화면의 '종료는 선생님만'(상담사 비밀번호)뿐
function TestModeGuard() {
    const location = useLocation() // 지금 주소. 주소가 바뀔 때마다 이 문지기를 다시 지난다
    const testRun = getTestRun()
    const takePath = `/runs/${testRun}/take` // 이 탭이 지금 검사 중인 화면
    if (testRun !== null && location.pathname !== takePath) {
        return <Navigate to={takePath} replace /> // replace : 막힌 주소를 방문 기록에 남기지 않는다
    }
    return <Outlet /> // 검사 모드가 아니거나, 바로 그 검사 화면이면 그대로
}

export default TestModeGuard
