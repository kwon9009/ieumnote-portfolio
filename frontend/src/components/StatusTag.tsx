import { STUDENT_STATUS_LABEL, isPast } from "../labels"
import type { StudentStatus } from "../types"

// 재학이 아닌 학생의 학적(전출, 졸업 등)
function StatusTag({ student }: { student: { status: StudentStatus } }) {
  if (!isPast(student)) {
    return null
  }
  return <span className="status-tag">{STUDENT_STATUS_LABEL[student.status]}</span>
}

export default StatusTag
