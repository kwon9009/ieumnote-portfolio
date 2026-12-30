import type { AssessmentChoice, AssessmentListItem, ExternalResult } from "./types"

// 서버의 시각은 한국 시간 문자열이다. Date로 바꾸면 PC의 시간대가 적용되므로 문자열에서 바로 꺼낸다

// today를 주면 다른 해의 날짜에는 연도를 붙인다
export function dateText(iso: string, today?: string): string {
    const monthDay = `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일`
    return today !== undefined && iso.slice(0, 4) !== today.slice(0, 4) ? `${Number(iso.slice(0, 4))}년 ${monthDay}` : monthDay
}

export function timeText(iso: string): string {
    const hour = Number(iso.slice(11, 13))
    const minute = Number(iso.slice(14, 16))
    const clock = `${hour < 12 ? "오전" : "오후"} ${hour % 12 === 0 ? 12 : hour % 12}시`
    return minute === 0 ? clock : `${clock} ${minute}분` // "오전 9시 2분", "오후 2시"
}

export function clockText(iso: string): string {
    return iso.slice(11, 16) // "09:12"
}

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"]

// new Date("2026-10-22")는 UTC 자정이라 날짜가 밀릴 수 있어 숫자로 만든다
function localDate(isoDate: string, plusDays = 0): Date {
    return new Date(Number(isoDate.slice(0, 4)), Number(isoDate.slice(5, 7)) - 1, Number(isoDate.slice(8, 10)) + plusDays)
}

export function weekdayText(isoDate: string): string {
    return `${WEEKDAYS[localDate(isoDate).getDay()]}요일`
}

export function shiftDate(isoDate: string, days: number): string {
    const date = localDate(isoDate, days)
    const two = (n: number) => String(n).padStart(2, "0")
    return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`
}

// 일정은 오늘에서 앞뒤 1년 안에만 잡을 수 있다. 서버의 routers/schedule.py와 같은 규칙
const SCHEDULE_RANGE_DAYS = 365

export function scheduleRange(today: string): { min: string; max: string } {
    return { min: `${shiftDate(today, -SCHEDULE_RANGE_DAYS)}T00:00`, max: `${shiftDate(today, SCHEDULE_RANGE_DAYS)}T23:59` }
}

// "오늘", "어제", "내일", 그 밖에는 "10월 14일"
export function dayText(iso: string, today: string): string {
    const day = iso.slice(0, 10)
    if (day === today) return "오늘"
    if (day === shiftDate(today, -1)) return "어제"
    if (day === shiftDate(today, 1)) return "내일"
    return dateText(iso, today)
}

// "오늘", "어제", "내일", 그 밖에는 "10월 14일 수요일"
export function dayHeading(iso: string, today: string): string {
    const label = dayText(iso, today)
    return label === dateText(iso, today) ? `${label} ${weekdayText(iso)}` : label
}

// toISOString은 UTC라 쓰지 않는다
export function todayISO(): string {
    const now = new Date()
    const two = (n: number) => String(n).padStart(2, "0")
    return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`
}

// "2026년 11월 15일"
export function dateWords(iso: string): string {
    return `${iso.slice(0, 4)}년 ${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일`
}

// "2026-10-23T14:30"
export function nowISO(): string {
    const now = new Date()
    const two = (n: number) => String(n).padStart(2, "0")
    return `${todayISO()}T${two(now.getHours())}:${two(now.getMinutes())}`
}

// "강하루 2-1-07"
export function studentLabel(student: { display_code: string; name: string }): string {
    return `${student.name} ${student.display_code}`
}

// "2-1 (7번)"
export function seatText(code: string): string {
    const [grade, room, number] = code.split("-")
    return number === undefined ? code : `${grade}-${room} (${Number(number)}번)`
}

// [학년, 반, 번호]
export function seatOf(code: string): number[] {
    return code.split("-").map(Number)
}

// "2", "2-1", "2-1-7"처럼 적으면 자리로, 아니면 이름으로 찾는다. 서버의 roster_matches와 같은 규칙
export function studentMatches(student: { display_code: string; name: string }, wanted: string): boolean {
    const query = wanted.trim().replace(/-+$/, "")
    if (query === "") {
        return true
    }
    const parts = query.split("-")
    if (parts.length <= 3 && parts.every((part) => /^\d+$/.test(part.trim()))) {
        const seat = seatOf(student.display_code)
        return parts.every((part, index) => Number(part) === seat[index])
    }
    return student.name.includes(query)
}

// 달력의 칸. 월요일에 시작하고 앞뒤 달의 날짜도 들어 있다
export function monthCells(month: string): string[] {
    const first = `${month}-01`
    const lead = (localDate(first).getDay() + 6) % 7 // 월요일 = 0
    // 다음 달 0일은 이 달의 마지막 날
    const lastDay = new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0).getDate()
    const trail = 6 - (localDate(`${month}-${String(lastDay).padStart(2, "0")}`).getDay() + 6) % 7
    const cells: string[] = []
    for (let offset = -lead; offset < lastDay + trail; offset++) {
        cells.push(shiftDate(first, offset))
    }
    return cells
}

export function monthText(month: string): string {
    return `${Number(month.slice(0, 4))}년 ${Number(month.slice(5, 7))}월` // "2026년 11월"
}

export function shiftMonth(month: string, months: number): string {
    const date = new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)) - 1 + months, 1)
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`
}

// 시간대의 영향을 받지 않게 정오를 기준으로 센다
export function daysBetween(fromISO: string, toISO: string): number {
    const at = (iso: string) => Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)))
    return Math.round((at(toISO) - at(fromISO)) / 86_400_000)
}

export function ageOn(birth: string, on: string): number {
    const years = Number(on.slice(0, 4)) - Number(birth.slice(0, 4))
    return on.slice(5) < birth.slice(5) ? years - 1 : years
}

// 한 주는 월요일에 시작한다
export function weekEndOf(isoDate: string): string {
    return shiftDate(isoDate, 6 - (localDate(isoDate).getDay() + 6) % 7)
}

// 학년도는 3월 1일에 시작한다. 1월과 2월은 지난 학년도
export function schoolYearOf(iso: string): number {
    const year = Number(iso.slice(0, 4))
    return Number(iso.slice(5, 7)) >= 3 ? year : year - 1
}

// 범위가 없으면 항상 true
export function inSpan(date: string, span: { start: string; end: string } | null | undefined): boolean {
    return span === null || span === undefined || (date >= span.start && date <= span.end)
}

// 3월 1일부터 다음 해 2월 말일까지
export function schoolYearRange(year: number): { start: string; end: string } {
    return { start: `${year}-03-01`, end: `${year + 1}-02-${new Date(year + 1, 2, 0).getDate()}` }
}

export function assessmentChoice(one: AssessmentListItem): AssessmentChoice {
    return {
        id: one.id,
        name: one.name,
        group: one.topic || "기타",
        meta: [`${one.item_count}문항`, one.minutes && `약 ${one.minutes}분`, !one.builtin && "등록 검사"].filter(Boolean).join(", "),
        crisis: one.has_crisis_item,
        words: one.full_name ?? "",
    }
}

// 척도 세 개까지 적고, 더 있으면 "외 N"을 붙인다
export function scorePreview(one: Pick<ExternalResult, "scores">): string {
    if (one.scores.length === 0) {
        return "-"
    }
    const shown = one.scores.slice(0, 3).map((score) => `${score.scale} ${score.value}`.trim()).join(", ")
    return one.scores.length > 3 ? `${shown} 외 ${one.scores.length - 3}` : shown
}
