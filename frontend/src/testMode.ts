// 검사 모드 표시: 학생이 답하는 동안 '이 탭'에서는 상담사 화면을 열지 않는다 (DEV_FLOW 2-5 ②-b)
// sessionStorage : 탭마다 따로인 브라우저 저장소 (탭을 닫으면 사라진다). localStorage(토큰)와 달리 다른 탭 · 창과 나눠 쓰지 않는다
//   → 학생이 쓰는 탭만 잠기고, 상담사가 다른 창(예: 본 모니터)에 띄운 화면은 그대로 쓸 수 있다
// 브라우저로는 완벽한 잠금이 안 된다 — 새 탭을 열면 잠기지 않은 상담사 화면이 열린다
const TEST_RUN_KEY = "ieumnote.testRun" // 값 = 검사 중인 실시 번호

export function getTestRun(): string | null {
    return sessionStorage.getItem(TEST_RUN_KEY) // 검사 모드가 아니면 null
}

export function startTestMode(runId: string) {
    sessionStorage.setItem(TEST_RUN_KEY, runId)
}

export function endTestMode() {
    sessionStorage.removeItem(TEST_RUN_KEY)
}
