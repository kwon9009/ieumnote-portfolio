import { useState } from "react"

import { schoolYearOf, todayISO } from "../format"
import { DEFAULT_TERM, termRange, useSettings } from "../settings"

// 실적 내보내기의 기간 — 버튼(지난 달, 이번 달, 1학기, 2학기)과 그 옆에 늘 보이는 날짜 칸 둘 (F24-a, 결정 138, 요구 사항 2026-11-26:
// '직접' 버튼만 없애고 날짜 칸을 바로 옆에 둔다). 버튼은 날짜 칸을 그 기간으로 채우는 지름길이다. 날짜를 손으로 고치면 그 기간으로 조회하고,
// 고친 날짜가 어느 버튼의 기간과 같으면 그 버튼이 눌린 모습이 된다. 학기 기간은 학교 설정의 2학기 시작일(F14-a)을 따른다.
// 상담관리대장 · 검사 결과 · 실적 집계가 usePeriod와 PeriodPicker를 쓰고, 버튼이 다른 탭(나이스 업로드 파일 · 상담 사실 확인서 · 학생별 상담기록)은 날짜 칸(PeriodDates)만 가져다 쓴다.
// 나이스 업로드 파일의 '지난 달', '이번 달'은 여기의 monthRange로 같은 기간을 채운다.
export type Range = { start: string; end: string }
export type Preset = "last" | "this" | "first" | "second"
const PRESETS: [Preset, string][] = [["last", "지난 달"], ["this", "이번 달"], ["first", "1학기"], ["second", "2학기"]]

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

export function monthRange(today: string, back: number): Range {
  const year = Number(today.slice(0, 4))
  const month = Number(today.slice(5, 7)) - 1 - back
  return { start: iso(new Date(year, month, 1)), end: iso(new Date(year, month + 1, 0)) }
}

export function presetRange(preset: Preset, today: string, secondFrom: string): Range {
  if (preset === "last") return monthRange(today, 1)
  if (preset === "this") return monthRange(today, 0)
  return termRange(schoolYearOf(today), preset, secondFrom)
}

export function sameRange(a: Range, b: Range): boolean {
  return a.start === b.start && a.end === b.end
}

type Picker = { range: Range; pressed: (preset: Preset) => boolean; onPreset: (preset: Preset) => void; onRange: (range: Range) => void }

// 고른 기간 — 버튼으로 고른 것(이름으로 기억한다: 학교 설정이 늦게 와도 학기 기간이 맞다)이거나 손으로 고친 날짜. valid는 두 날짜가 있고 뒤집히지 않았을 때
export function usePeriod(initial: Preset) {
  const today = todayISO()
  const settings = useSettings()
  const secondFrom = settings?.school.second_term_from ?? DEFAULT_TERM
  const [choice, setChoice] = useState<Preset | Range>(initial)
  const range = typeof choice === "string" ? presetRange(choice, today, secondFrom) : choice
  const valid = range.start !== "" && range.end !== "" && range.end >= range.start
  const picker: Picker = {
    range,
    pressed: (preset) => (typeof choice === "string" ? choice === preset : sameRange(choice, presetRange(preset, today, secondFrom))),
    onPreset: setChoice,
    onRange: setChoice,
  }
  return { today, range, valid, picker }
}

// 날짜 칸 둘. 감싸는 .export-period가 '기간' 묶음이다
export function PeriodDates({ range, onRange }: { range: Range; onRange: (range: Range) => void }) {
  return (
    <span className="export-custom">
      <input type="date" aria-label="시작" value={range.start} max={range.end || undefined} onChange={(e) => onRange({ ...range, start: e.target.value })} />
      ~
      <input type="date" aria-label="끝" value={range.end} min={range.start || undefined} onChange={(e) => onRange({ ...range, end: e.target.value })} />
    </span>
  )
}

function PeriodPicker({ range, pressed, onPreset, onRange }: Picker) {
  return (
    <div className="export-period" role="group" aria-label="기간">
      {PRESETS.map(([key, label]) => (
        <button key={key} type="button" className="chip" aria-pressed={pressed(key)} onClick={() => onPreset(key)}>{label}</button>
      ))}
      <PeriodDates range={range} onRange={onRange} />
    </div>
  )
}

export default PeriodPicker
