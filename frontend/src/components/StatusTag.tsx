import { STUDENT_STATUS_LABEL, isPast } from "../labels"
import type { StudentStatus } from "../types"

// 학적 태그 (F25-m, 결정 153): 재학이 아닌 학생만 헤더의 자리 옆에 작은 글자로 ('전출', '졸업' 같은 학적). 고치는 자리는 '학생 정보' 창(StudentInfo).
// 재학이면 아무것도 그리지 않는다
function StatusTag({ student }: { student: { status: StudentStatus } }) {
  if (!isPast(student)) {
    return null
  }
  return <span className="status-tag">{STUDENT_STATUS_LABEL[student.status]}</span>
}

export default StatusTag
