import { useState } from "react"

import { schoolYearOf, todayISO } from "../format"
import { DEFAULT_TERM, termRange, useSettings } from "../settings"

// 실적 내보내기의 기간 선택 — 상담관리대장 · 검사 결과 · 실적 집계가 같이 쓴다(F9-c에서 대장의 것을 떼어 냄).
// 지난 달 · 이번 달 · 1학기 · 2학기 · 직접. 학기 기간은 학교 설정의 2학기 시작일(F14-a)을 따른다
export type Period = "last" | "this" | "first" | "second" | "custom"
export type Range = { start: string; end: string }
const PERIODS: [Period, string][] = [["last", "지난 달"], ["this", "이번 달"], ["first", "1학기"], ["second", "2학기"], ["custom", "직접"]]

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

export function monthRange(today: string, back: number): Range {
  const year = Number(today.slice(0, 4))
  const month = Number(today.slice(5, 7)) - 1 - back
  return { start: iso(new Date(year, month, 1)), end: iso(new Date(year, month + 1, 0)) }
}

export function rangeOf(period: Period, today: string, custom: Range, secondFrom: string): Range {
  const year = schoolYearOf(today)
  if (period === "last") return monthRange(today, 1)
  if (period === "this") return monthRange(today, 0)
  if (period === "first" || period === "second") return termRange(year, period, secondFrom)
  return custom
}

// 고른 기간과 그 날짜 범위 — valid는 직접 고른 날짜가 비었거나 뒤집히지 않았을 때
export function usePeriod(initial: Period) {
  const today = todayISO()
  const [period, setPeriod] = useState<Period>(initial)
  const [custom, setCustom] = useState<Range>(monthRange(today, 0))
  const settings = useSettings()
  const range = rangeOf(period, today, custom, settings?.school.second_term_from ?? DEFAULT_TERM)
  const valid = range.start !== "" && range.end !== "" && range.end >= range.start
  return { today, period, setPeriod, custom, setCustom, range, valid }
}

type Props = { period: Period; onPeriod: (period: Period) => void; custom: Range; onCustom: (range: Range) => void }

function PeriodPicker({ period, onPeriod, custom, onCustom }: Props) {
  return (
    <div className="export-period" role="group" aria-label="기간">
      {PERIODS.map(([key, label]) => (
        <button key={key} type="button" className="chip" aria-pressed={period === key} onClick={() => onPeriod(key)}>{label}</button>
      ))}
      {period === "custom" && (
        <span className="export-custom">
          <input type="date" aria-label="시작" value={custom.start} max={custom.end || undefined} onChange={(e) => onCustom({ ...custom, start: e.target.value })} />
          ~
          <input type="date" aria-label="끝" value={custom.end} min={custom.start || undefined} onChange={(e) => onCustom({ ...custom, end: e.target.value })} />
        </span>
      )}
    </div>
  )
}

export default PeriodPicker
