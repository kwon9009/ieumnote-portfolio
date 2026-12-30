import type { NoteKind, NoteMethod, NoteOut } from "./types"

export const MINUTE_CHOICES = [10, 20, 30, 45, 50, 60] // 분. 그 밖의 값은 '직접'으로 적는다
export const QUICK_MINUTES = 10 // 분. 빠른 상담일지의 기본값
export const LOG_EXAMPLE =
  "예: 담임 의뢰로 첫 만남. 요즘 잠을 잘 못 자고 친구와 멀어졌다고 함. 다음 주까지 잠든 시각을 적어 오기로 함"
export const PLAN_EXAMPLE = "예: 다음 주 같은 시간, 수면 기록 확인"

// 서버의 422 문구에 이 낱말이 있으면 접힌 나이스 칸을 펼친다
const NEIS_FIELD_WORDS = ["시간은", "간결 일지", "상담구분", "방법을"]
// "2-1-07" 형식. 날짜(2026-11-05)는 빼기 위해 앞뒤에 숫자가 없는 것만 찾는다
const SEAT_CODE = /(?<!\d)\d-\d{1,2}-\d{1,2}(?!\d)/
const CLASS_WORDS = /\d학년 ?\d{1,2}반/ // "2학년 1반" 형식
// "하루가"처럼 성을 뺀 이름을 찾는다. "하루 종일"과 구분하려고 조사가 붙은 것만 본다
const PARTICLES = "(가|이|는|은|을|를|와|과|의|에게|도|랑)"

export function mentionsNeisField(message: string): boolean {
  return NEIS_FIELD_WORDS.some((word) => message.includes(word))
}

// 보호자 상담은 전화가 많다
export function defaultMethod(kind: NoteKind): NoteMethod {
  return kind === "guardian" ? "phone" : "in_person"
}

// 새 일지의 기본값으로 같은 대상의 지난 일지 값을 쓴다. 케이스 없이 적은 짧은 기록은 제외한다
export function lastMinutes(history: NoteOut[], kind: NoteKind): number | null {
  const last = history.find(
    (note) => note.kind === kind && !note.pre_intake && note.minutes !== null,
  )
  return last?.minutes ?? null
}

export function lastNeisType(history: NoteOut[], kind: NoteKind): string {
  const last = history.find(
    (note) => note.kind === kind && !note.pre_intake && note.neis_type !== null,
  )
  return last?.neis_type ?? ""
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
}

// 나이스에 올리는 문장에 학생 이름이나 학번이 있는지 찾는다. 경고만 하고 저장은 막지 않는다
export function namesInLine(line: string, studentName: string | undefined): boolean {
  if (SEAT_CODE.test(line) || CLASS_WORDS.test(line)) {
    return true
  }
  if (!studentName || studentName.length < 2) {
    return false
  }
  if (line.includes(studentName)) {
    return true
  }
  const given = studentName.length >= 3 ? studentName.slice(1) : studentName // 성을 뺀 이름
  return new RegExp(escapeRegExp(given) + PARTICLES).test(line)
}
