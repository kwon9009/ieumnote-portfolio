// 상담 동의 태그 (P5-6, 결정 22): 동의가 적혀 있지 않은 학생만 머리에 작은 글자로 — 저장을 막지 않고 알리기만. 적는 자리는 '학생 정보' 칸(StudentInfo).
// 생년월일로 오늘 만 14세 미만이면 누구에게 받아야 하는지까지('보호자 동의 확인 전', 법 제22조의2 — 사용자 피드백 2026-10-27). 동의가 있으면 아무것도 그리지 않는다
function ConsentTag({ student }: { student: { consent_at: string | null; under_14: boolean } }) {
  if (student.consent_at !== null) {
    return null
  }
  return <span className="consent-tag">{student.under_14 ? "보호자 동의 확인 전" : "상담 동의 확인 전"}</span>
}

export default ConsentTag
