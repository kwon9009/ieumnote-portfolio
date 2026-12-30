import { useState } from "react"

import { isoDate, schoolYearOf, todayISO } from "../format"
import { DEFAULT_TERM, termRange, useSettings } from "../settings"

export type Range = { start: string; end: string }
// 학기는 학교 설정의 2학기 시작일을 따른다
export type Preset = "last" | "this" | "first" | "second"
const PRESETS: [Preset, string][] = [
  ["last", "지난 달"],
  ["this", "이번 달"],
  ["first", "1학기"],
  ["second", "2학기"],
]

export function monthRange(today: string, back: number): Range {
  const year = Number(today.slice(0, 4))
  const month = Number(today.slice(5, 7)) - 1 - back
  return { start: isoDate(new Date(year, month, 1)), end: isoDate(new Date(year, month + 1, 0)) }
}

export function presetRange(preset: Preset, today: string, secondFrom: string): Range {
  if (preset === "last") return monthRange(today, 1)
  if (preset === "this") return monthRange(today, 0)
  return termRange(schoolYearOf(today), preset, secondFrom)
}

export function sameRange(a: Range, b: Range): boolean {
  return a.start === b.start && a.end === b.end
}

type Picker = {
  range: Range
  pressed: (preset: Preset) => boolean
  onPreset: (preset: Preset) => void
  onRange: (range: Range) => void
}

// 버튼으로 고른 것은 이름으로 기억한다. 학교 설정이 늦게 와도 학기 기간이 맞는다
export function usePeriod(initial: Preset) {
  const today = todayISO()
  const settings = useSettings()
  const secondFrom = settings?.school.second_term_from ?? DEFAULT_TERM
  const [choice, setChoice] = useState<Preset | Range>(initial)
  const range = typeof choice === "string" ? presetRange(choice, today, secondFrom) : choice
  const valid = range.start !== "" && range.end !== "" && range.end >= range.start
  const picker: Picker = {
    range,
    pressed: (preset) =>
      typeof choice === "string"
        ? choice === preset
        : sameRange(choice, presetRange(preset, today, secondFrom)),
    onPreset: setChoice,
    onRange: setChoice,
  }
  return { today, range, valid, picker }
}

export function PeriodDates({ range, onRange }: { range: Range; onRange: (range: Range) => void }) {
  return (
    <span className="export-custom">
      <input
        type="date"
        aria-label="시작"
        value={range.start}
        max={range.end || undefined}
        onChange={(e) => onRange({ ...range, start: e.target.value })}
      />
      ~
      <input
        type="date"
        aria-label="끝"
        value={range.end}
        min={range.start || undefined}
        onChange={(e) => onRange({ ...range, end: e.target.value })}
      />
    </span>
  )
}

// 서류의 기간. 버튼은 날짜 칸을 채우는 지름길이고 날짜를 직접 고칠 수도 있다
function PeriodPicker({ range, pressed, onPreset, onRange }: Picker) {
  return (
    <div className="export-period" role="group" aria-label="기간">
      {PRESETS.map(([key, label]) => (
        <button
          key={key}
          type="button"
          className="chip"
          aria-pressed={pressed(key)}
          onClick={() => onPreset(key)}
        >
          {label}
        </button>
      ))}
      <PeriodDates range={range} onRange={onRange} />
    </div>
  )
}

export default PeriodPicker
