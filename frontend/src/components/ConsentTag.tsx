// 상담 동의가 없는 학생에게만 보인다. 저장을 막지는 않는다
// 만 14세 미만이면 보호자의 동의가 필요하다(개인정보 보호법 제22조의2)
function ConsentTag({ student }: { student: { consent_at: string | null; under_14: boolean } }) {
  if (student.consent_at !== null) {
    return null
  }
  return (
    <span className="consent-tag">
      {student.under_14 ? "보호자 동의 확인 전" : "상담 동의 확인 전"}
    </span>
  )
}

export default ConsentTag
