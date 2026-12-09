import type { AssessmentChoice, AssessmentListItem, ExternalResult } from "./types"

// 서버 시각("2026-10-22T09:02:13", 한국 시간)을 화면 글자로. 결과 화면 · 검사 이력 · 대시보드가 같이 쓴다
// 글자에서 바로 잘라 쓴다 — Date로 바꾸면 이 PC의 시간대가 끼어들 수 있어서

// today를 주면 다른 해의 날짜엔 연도를 붙인다 — 작년 12월 상담이 "12월 3일"로만 보이면 앞으로 올 날처럼 읽힌다
export function dateText(iso: string, today?: string): string {
    const monthDay = `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일` // "10월 22일"
    return today !== undefined && iso.slice(0, 4) !== today.slice(0, 4) ? `${Number(iso.slice(0, 4))}년 ${monthDay}` : monthDay
}

export function timeText(iso: string): string {
    const hour = Number(iso.slice(11, 13))
    const minute = Number(iso.slice(14, 16))
    const clock = `${hour < 12 ? "오전" : "오후"} ${hour % 12 === 0 ? 12 : hour % 12}시`
    return minute === 0 ? clock : `${clock} ${minute}분` // "오전 9시 2분" · "오후 2시"
}

export function clockText(iso: string): string {
    return iso.slice(11, 16) // "09:12"
}

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"]

// 날짜만 있는 글자("2026-10-22")를 이 PC 시간대의 그 날 0시로. new Date("2026-10-22")는 UTC 자정으로 읽혀 날짜가 밀릴 수 있어서 숫자로 만든다
function localDate(isoDate: string, plusDays = 0): Date {
    return new Date(Number(isoDate.slice(0, 4)), Number(isoDate.slice(5, 7)) - 1, Number(isoDate.slice(8, 10)) + plusDays)
}

export function weekdayText(isoDate: string): string {
    return `${WEEKDAYS[localDate(isoDate).getDay()]}요일` // "수요일"
}

// "2026-10-22"에서 days일 뒤의 날짜 글자
export function shiftDate(isoDate: string, days: number): string {
    const date = localDate(isoDate, days)
    const two = (n: number) => String(n).padStart(2, "0")
    return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`
}

// 일정 일시의 범위 (결정 30): 오늘에서 앞뒤 1년 — 서버(routers/schedule.py check_starts_at)와 같은 규칙. 지난 날짜도 된다(뒤늦게 적기 · 지난 일정 옮기기).
// 일시 칸의 min · max로 써서 범위 밖 날짜는 달력에서 고를 수 없게 한다('규칙은 칸에서 미리'). 칸 모양 "2026-10-27T14:00"
const SCHEDULE_RANGE_DAYS = 365

export function scheduleRange(today: string): { min: string; max: string } {
    return { min: `${shiftDate(today, -SCHEDULE_RANGE_DAYS)}T00:00`, max: `${shiftDate(today, SCHEDULE_RANGE_DAYS)}T23:59` }
}

// 시각을 오늘 기준으로: "오늘" · "어제" · "내일" · 그 밖엔 "10월 14일"
export function dayText(iso: string, today: string): string {
    const day = iso.slice(0, 10)
    if (day === today) return "오늘"
    if (day === shiftDate(today, -1)) return "어제"
    if (day === shiftDate(today, 1)) return "내일"
    return dateText(iso, today)
}

// 묶음 · 패널 머리글: '오늘' · '어제' · '내일', 그 밖엔 "10월 14일 수요일" — 홈 일정 블록과 월간 화면이 같이 쓴다
export function dayHeading(iso: string, today: string): string {
    const label = dayText(iso, today)
    return label === dateText(iso, today) ? `${label} ${weekdayText(iso)}` : label
}

// 오늘 날짜를 "2026-10-23"로 — 날짜 입력칸의 기본값 · max. 이 PC의 시각 = 한국 시간 (toISOString은 UTC라 쓰지 않는다)
export function todayISO(): string {
    const now = new Date()
    const two = (n: number) => String(n).padStart(2, "0")
    return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`
}

// 날짜를 서류에 적는 말로: "2026-11-15"를 "2026년 11월 15일"로. 서류의 맺음 부분과 상담 사실 확인서가 같이 쓴다 (F22-j)
export function dateWords(iso: string): string {
    return `${iso.slice(0, 4)}년 ${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일`
}

// 지금 시각을 "2026-10-23T14:30"로 — 일시 입력칸의 기본값, '시각이 지났는가' 비교 (문자열 비교로 충분하다). 이 PC의 시각 = 한국 시간
export function nowISO(): string {
    const now = new Date()
    const two = (n: number) => String(n).padStart(2, "0")
    return `${todayISO()}T${two(now.getHours())}:${two(now.getMinutes())}`
}

// 학생을 부르는 한 줄: '강하루 2-1-07'. 이름이 앞, 자리(학년-반-번호)가 뒤다 (F25-b, 결정 143. 전에는 '2-1-07 강하루'였다).
// 학생 목록의 표, 학생 화면의 머리, 등록 양식, 서류의 칸이 모두 이름부터라 그 순서에 맞췄다. 이름만 따로 쓰지 않는다(동명이인) (4-9)
export function studentLabel(student: { display_code: string; name: string }): string {
    return `${student.name} ${student.display_code}`
}

// 서류와 검사지의 학년/반 칸: "2-1-07"을 "2-1 (7번)"으로 (F22-j: 검사 시작 화면에 있던 것을 서류들이 같이 쓰게 옮겼다)
export function seatText(code: string): string {
    const [grade, room, number] = code.split("-")
    return number === undefined ? code : `${grade}-${room} (${Number(number)}번)`
}

// 학생 코드 '2-1-07' → [2, 1, 7] (학년 · 반 · 번호) — 코드는 자리에서 만든 것이라(4-9) 거꾸로 읽어도 된다. 학생 목록의 학년 · 반 고르기(F4-2)도 쓴다
export function seatOf(code: string): number[] {
    return code.split("-").map(Number)
}

// 찾기 글자가 '2' · '2-1' · '2-1-7' 꼴이면 자리를 숫자로 앞에서부터 비교(2학년 · 2학년 1반 · 2학년 1반 7번), 아니면 이름 부분 일치.
// 서버의 전교생 찾기(services/roster.roster_matches)와 같은 규칙 — 글자로 비교하면 '2-1'이 10반까지 잡고 '2-1-7'은 '2-1-07'을 놓친다 (4-9-c).
// 끝의 '-'는 화면에서만 무시한다 — '2-1'을 치는 도중의 '2-'에서 목록이 비지 않게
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

// 월간 격자 (4-11): 'YYYY-MM'의 1일이 든 월요일부터 말일이 든 일요일까지 — 35일 또는 42일(월요일로 시작하는 2월은 28일). 앞뒤 다른 달 날짜도 칸은 있다
export function monthCells(month: string): string[] {
    const first = `${month}-01`
    const lead = (localDate(first).getDay() + 6) % 7 // 월요일 = 0
    const lastDay = new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0).getDate() // 다음 달 0일 = 이 달 말일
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

// 'YYYY-MM'에서 months달 뒤
export function shiftMonth(month: string, months: number): string {
    const date = new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)) - 1 + months, 1)
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`
}

// 만 나이 — 생일 당일부터 한 살 더 (서버 core/clock.age_on 과 같은 셈, P5-6). "YYYY-MM-DD" 둘
// 두 날짜("2026-08-12" → "2026-11-02") 사이의 날 수 — '마지막 상담 N일 전' (F9-a2-②). 글자에서 바로 — 이 PC의 시간대가 끼지 않게 정오로 센다
export function daysBetween(fromISO: string, toISO: string): number {
    const at = (iso: string) => Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)))
    return Math.round((at(toISO) - at(fromISO)) / 86_400_000)
}

export function ageOn(birth: string, on: string): number {
    const years = Number(on.slice(0, 4)) - Number(birth.slice(0, 4))
    return on.slice(5) < birth.slice(5) ? years - 1 : years
}

// 그 주의 일요일 — 주는 월요일에 시작한다(월간 격자와 같은 규칙). 홈의 '이번 주 남은 일정' (F1)
export function weekEndOf(isoDate: string): string {
    return shiftDate(isoDate, 6 - (localDate(isoDate).getDay() + 6) % 7)
}

// 그 날이 속한 학년도 (backend core/clock.school_year_of와 같은 셈): 학년도는 3월 1일에 시작 — 1 · 2월은 전년도 학년도 ("2027-02-10" → 2026)
export function schoolYearOf(iso: string): number {
    const year = Number(iso.slice(0, 4))
    return Number(iso.slice(5, 7)) >= 3 ? year : year - 1
}

// 날짜("2026-11-14")가 인쇄할 범위 안인가 (F22-j). 범위가 없으면 늘 참
export function inSpan(date: string, span: { start: string; end: string } | null | undefined): boolean {
    return span === null || span === undefined || (date >= span.start && date <= span.end)
}

// 학년도의 날짜 범위 (F22-j): 3월 1일부터 다음 해 2월 말일까지. 윤년이면 2월 29일이 끝이다
export function schoolYearRange(year: number): { start: string; end: string } {
    return { start: `${year}-03-01`, end: `${year + 1}-02-${new Date(year + 1, 2, 0).getDate()}` }
}

// 서버의 검사 한 줄을 검사 고르기 목록의 한 줄로 (F25-h). 묶음은 주제(없으면 '기타')이고, 작은 글자는 "9문항, 약 5분"처럼 없는 칸을 빼고 잇는다(주제는 묶음의 이름에 있다)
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

// 외부 검사 결과의 점수 미리 보기 (F10): 척도 셋까지 적고 더 있으면 '외 N'. 검사 이력과 외부 검사 결과 화면(F25-g)이 함께 쓴다
export function scorePreview(one: Pick<ExternalResult, "scores">): string {
    if (one.scores.length === 0) {
        return "-"
    }
    const shown = one.scores.slice(0, 3).map((score) => `${score.scale} ${score.value}`.trim()).join(", ")
    return one.scores.length > 3 ? `${shown} 외 ${one.scores.length - 3}` : shown
}
