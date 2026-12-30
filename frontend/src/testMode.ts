// 학생이 답하는 동안 이 탭에서는 상담사 화면을 열지 않는다
// 다른 탭에는 영향을 주지 않도록 sessionStorage에 실시 번호를 둔다
const TEST_RUN_KEY = "ieumnote.testRun"

export function getTestRun(): string | null {
    return sessionStorage.getItem(TEST_RUN_KEY) // 검사 모드가 아니면 null
}

export function startTestMode(runId: string) {
    sessionStorage.setItem(TEST_RUN_KEY, runId)
}

export function endTestMode() {
    sessionStorage.removeItem(TEST_RUN_KEY)
}
