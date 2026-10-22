import { Navigate, Outlet } from "react-router"

import { getTestRun } from "../testMode"

// 두 번째 문지기: 이 탭이 검사 모드면 상담사 화면 대신 학생 검사 화면으로 돌려보낸다
// 뒤로 가기 · 주소 입력 · 새로고침으로 상담사 화면에 가려 해도 검사 화면으로 돌아간다
// 검사 모드를 끝내는 길은 검사 화면의 '종료는 선생님만'(상담사 비밀번호)뿐
function TestModeGuard() {
    const testRun = getTestRun()
    if (testRun !== null) {
        return <Navigate to={`/runs/${testRun}/take`} replace /> // replace : 막힌 주소를 방문 기록에 남기지 않는다
    }
    return <Outlet /> // 검사 모드가 아니면 안쪽 화면(상담사 화면)을 그대로
}

export default TestModeGuard
