import { daysBetween } from "../format"
import { concernChoice, isPast } from "../labels"
import type { ConcernGroup, StudentStatus } from "../types"

const LATE_DAYS = 30 // 교육부 지침에서 권장하는 월 1회 상담을 기준으로 한다

// 관심군과 자살위험 학생의 마지막 상담 뒤 지난 날. 그 밖의 학생과 재학이 아닌 학생에게는 보이지 않는다
function NoteGap({
  student,
  lastNoteAt,
  today,
  full = false,
}: {
  student: { concern_group: ConcernGroup | null; suicide_risk: boolean; status?: StudentStatus }
  lastNoteAt: string | null // 마지막 학생 상담의 일시
  today: string
  full?: boolean
}) {
  if (concernChoice(student) === "none" || isPast(student)) {
    return null
  }
  if (lastNoteAt === null) {
    return (
      <span className="note-gap" data-late="true">
        {full ? "마지막 상담 없음" : "상담 없음"}
      </span>
    )
  }
  const days = daysBetween(lastNoteAt.slice(0, 10), today)
  const text = days <= 0 ? "오늘" : `${days}일 전`
  return (
    <span className="note-gap" data-late={days >= LATE_DAYS}>
      {full ? `마지막 상담 ${text}` : text}
    </span>
  )
}

export default NoteGap
