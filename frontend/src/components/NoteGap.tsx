import { daysBetween } from "../format"
import { concernChoice, isPast } from "../labels"
import type { ConcernGroup, StudentStatus } from "../types"

const LATE_DAYS = 30 // 교육부 지침의 '관심군 월 1회 상담 권장'을 우리식으로 — 한 달이 넘으면 흐린 글자 대신 눈에 띄게 (다른 상담 도구 '상담 필요'의 같은 기준)

// '마지막 상담 N일 전' 한 토막 (F9-a2-②, 결정 58): 정서행동특성검사 관심군 · 자살위험 학생에게만 — 놓칠 학생을 막는 숫자 하나.
// 학생 목록 표의 '최근 상담' 칸(날짜 뒤)과 케이스 머리(full — '마지막 상담 N일 전')가 같이 쓴다. 관심군이 아니면 아무것도 그리지 않는다.
// 상담 기록이 없는 관심군도 '상담 없음'으로 — 한 번도 안 만난 자살위험 학생이 '—' 하나로 지나가지 않게.
// 지난 학생(전출, 졸업처럼 재학이 아닌 학생)에게는 그리지 않는다 (F25-m, 결정 153): 상담을 잡을 수 없는 학생에게 '상담이 늦었다'는 신호를 내지 않는다
function NoteGap({ student, lastNoteAt, today, full = false }: {
  student: { concern_group: ConcernGroup | null; suicide_risk: boolean; status?: StudentStatus }
  lastNoteAt: string | null // 가장 최근 학생 회기의 상담 일시 — 표는 last_note_at, 케이스 머리는 일지 목록의 첫 학생 회기
  today: string
  full?: boolean
}) {
  if (concernChoice(student) === "none" || isPast(student)) {
    return null
  }
  if (lastNoteAt === null) {
    return <span className="note-gap" data-late="true">{full ? "마지막 상담 없음" : "상담 없음"}</span>
  }
  const days = daysBetween(lastNoteAt.slice(0, 10), today)
  const text = days <= 0 ? "오늘" : `${days}일 전`
  return <span className="note-gap" data-late={days >= LATE_DAYS}>{full ? `마지막 상담 ${text}` : text}</span>
}

export default NoteGap
