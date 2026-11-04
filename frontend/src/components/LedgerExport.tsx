import { useEffect, useState } from "react"
import { Link } from "react-router"

import FormEditor from "./FormEditor"
import { ApiError, downloadLedgerFile, getForm, getLedger, submitLedger } from "../api"
import { clockText, dateText, schoolYearOf, todayISO } from "../format"
import { DEFAULT_TERM, termRange, useSettings } from "../settings"
import type { FormField, FormOut, LedgerOut, LedgerRow } from "../types"

// 상담관리대장 (F9-b-②, 결정 41 · 56 · 75): 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.80 서식(예시) 그대로 —
// 연번 · 상담 일시 · NEIS 상담현황 상담제목 · 내담자((학교)-학년-반 · 성명) · 상담주제(중분류 · 상담구분) · 상담의견 · 조치계획. 대분류 '상담'(개인상담 · 학부모상담)만.
// 월 단위 결재 붙임이라 기간 버튼은 지난 달이 기본. 화면의 표가 곧 인쇄되는 장이고(가로 A4), 엑셀도 같은 줄. '이름 가리기'는 다른 사람에게 보여 줄 때만.
// '결재 올림'은 이 기간의 끝 날짜를 표시해 두는 것 — 다음 대장이 어디서 시작하는지 잊지 않게. 학교 이름은 학교 설정(F14-a) — 서버가 '(학교)-학년-반'에 붙인다. 학기 기간도 설정의 2학기 시작일.
// 칸은 양식(F9-b-④, FormEditor)을 따른다 — 이름 · 순서 · 보임 · 빈 칸 · 윗줄 묶음. 엑셀도 같은 양식(서버)
type Period = "last" | "this" | "first" | "second" | "custom"
const PERIODS: [Period, string][] = [["last", "지난 달"], ["this", "이번 달"], ["first", "1학기"], ["second", "2학기"], ["custom", "직접"]]
const WEEKDAY = "일월화수목금토"
const NOWRAP = new Set(["when", "title", "seat", "name", "group", "target", "method", "minutes", "case_no"])

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

function monthRange(today: string, back: number): { start: string; end: string } {
  const year = Number(today.slice(0, 4))
  const month = Number(today.slice(5, 7)) - 1 - back
  return { start: iso(new Date(year, month, 1)), end: iso(new Date(year, month + 1, 0)) }
}

function rangeOf(period: Period, today: string, custom: { start: string; end: string }, secondFrom: string): { start: string; end: string } {
  const year = schoolYearOf(today)
  if (period === "last") return monthRange(today, 1)
  if (period === "this") return monthRange(today, 0)
  if (period === "first" || period === "second") return termRange(year, period, secondFrom) // 학교 설정의 2학기 시작일 (F14-a)
  return custom
}

// '2026.10.29.(목) 14:00~14:45' — 서버의 when_text와 같은 꼴(가이드 예시 '2025.3.10.(월) 9:00~10:00')
export function whenText(heldAt: string, minutes: number | null): string {
  const date = heldAt.slice(0, 10)
  const start = `${date.replace(/-/g, ".")}.(${WEEKDAY[new Date(Number(date.slice(0, 4)), Number(date.slice(5, 7)) - 1, Number(date.slice(8, 10))).getDay()]}) ${clockText(heldAt)}`
  if (minutes === null) return start
  const end = new Date(Number(date.slice(0, 4)), Number(date.slice(5, 7)) - 1, Number(date.slice(8, 10)), Number(heldAt.slice(11, 13)), Number(heldAt.slice(14, 16)) + minutes)
  return `${start}~${String(end.getHours()).padStart(2, "0")}:${String(end.getMinutes()).padStart(2, "0")}`
}

function clientLink(row: LedgerRow): string {
  return row.case_id !== null ? `/cases/${row.case_id}` : `/students/${row.student_id}`
}

// 자료 키 → 칸 글자(서버 ledger_cells와 같은 키). 직접 적는 빈 칸은 비워 둔다
function cellText(row: LedgerRow, source: string | null, hideNames: boolean): string {
  switch (source) {
    case "no": return String(row.no)
    case "when": return whenText(row.held_at, row.minutes)
    case "title": return row.title ?? ""
    case "seat": return row.seat
    case "name": return hideNames ? "" : row.student_name
    case "group": return row.group ?? ""
    case "neis_type": return row.neis_type ?? ""
    case "opinion": return row.opinion ?? ""
    case "plan": return row.plan ?? ""
    case "target": return row.target
    case "method": return row.method
    case "minutes": return row.minutes === null ? "" : String(row.minutes)
    case "case_no": return row.case_no ?? ""
    default: return ""
  }
}

// 머리줄: 윗줄 묶음(over)이 같은 이웃 칸은 윗줄에 한 칸으로 묶이고(내담자 · 상담주제), 묶음이 없는 칸은 두 줄을 차지한다. 묶음이 하나도 없으면 한 줄
type HeadCell = { label: string; span: number; rows: number }
export function headerRows(fields: FormField[]): HeadCell[][] {
  if (!fields.some((field) => field.over)) return [fields.map((field) => ({ label: field.label, span: 1, rows: 1 }))]
  const top: HeadCell[] = []
  const bottom: HeadCell[] = []
  for (const field of fields) {
    const last = top[top.length - 1]
    if (field.over && last && last.rows === 1 && last.label === field.over) last.span += 1
    else if (field.over) top.push({ label: field.over, span: 1, rows: 1 })
    else top.push({ label: field.label, span: 1, rows: 2 })
    if (field.over) bottom.push({ label: field.label, span: 1, rows: 1 })
  }
  return [top, bottom]
}

function LedgerExport() {
  const today = todayISO()
  const [period, setPeriod] = useState<Period>("last")
  const [custom, setCustom] = useState(monthRange(today, 0))
  const [hideNames, setHideNames] = useState(false)
  const [data, setData] = useState<LedgerOut | null>(null)
  const [form, setForm] = useState<FormOut | null>(null)
  const [formVersion, setFormVersion] = useState(0)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  const settings = useSettings()
  const range = rangeOf(period, today, custom, settings?.school.second_term_from ?? DEFAULT_TERM)
  const rangeKey = `${range.start}|${range.end}`

  useEffect(() => {
    getForm("ledger").then(setForm).catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [])

  useEffect(() => {
    const [start, end] = rangeKey.split("|")
    if (!start || !end || end < start) {
      return
    }
    let stale = false
    setData(null)
    setError("")
    getLedger(start, end)
      .then((body) => { if (!stale) setData(body) })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [rangeKey, formVersion])

  async function run(action: () => Promise<unknown>) {
    if (busy) {
      return
    }
    setBusy(true)
    setError("")
    try {
      await action()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  async function submit() {
    const body = await submitLedger(range.end)
    setData((current) => (current === null ? current : { ...current, ledger_until: body.ledger_until }))
  }

  function changeForm(next: FormOut) {
    setForm(next)
    setFormVersion((version) => version + 1)   // 제목이 바뀌었을 수 있다 — 대장을 다시 받는다
  }

  const fields = form?.spec.groups[0]?.fields.filter((field) => field.show) ?? []
  const heads = headerRows(fields)

  return (
    <>
      <h3>상담관리대장</h3>
      <div className="export-period" role="group" aria-label="기간">
        {PERIODS.map(([key, label]) => (
          <button key={key} type="button" className="chip" aria-pressed={period === key} onClick={() => setPeriod(key)}>{label}</button>
        ))}
        {period === "custom" && (
          <span className="export-custom">
            <input type="date" aria-label="시작" value={custom.start} max={custom.end || undefined} onChange={(e) => setCustom({ ...custom, start: e.target.value })} />
            ~
            <input type="date" aria-label="끝" value={custom.end} min={custom.start || undefined} onChange={(e) => setCustom({ ...custom, end: e.target.value })} />
          </span>
        )}
      </div>
      <div className="export-options">
        <label><input type="checkbox" checked={hideNames} onChange={(e) => setHideNames(e.target.checked)} /> 이름 숨김</label>
        {data?.ledger_until && <span className="muted">마지막 결재 올림: {dateText(data.ledger_until, today)}까지</span>}
      </div>
      {error && <p className="form-error">{error}</p>}
      {(data === null || form === null) && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && form !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" disabled={busy} onClick={() => window.print()}>인쇄</button>
            <button type="button" className="line-button" disabled={busy} onClick={() => run(() => downloadLedgerFile(range.start, range.end, hideNames))}>엑셀 다운로드</button>
            <button type="button" className="line-button" disabled={busy || data.ledger_until === range.end} onClick={() => run(submit)}>결재 올림 ({dateText(range.end, today)}까지)</button>
            <button type="button" className="line-button" disabled={busy} aria-expanded={editing} onClick={() => setEditing(!editing)}>양식 수정</button>
            {!form.is_default && !editing && <span className="muted">수정된 양식</span>}
          </div>
          {editing && <FormEditor form={form} onChange={changeForm} onClose={() => setEditing(false)} />}
          <div className="ledger-sheet">
            <h4 className="sheet-title">{data.title}</h4>
            <table className="form-table ledger-table">
              <thead>
                {heads.map((cells, r) => (
                  <tr key={r}>
                    {cells.map((cell, i) => <th key={i} colSpan={cell.span > 1 ? cell.span : undefined} rowSpan={cell.rows > 1 ? cell.rows : undefined}>{cell.label}</th>)}
                  </tr>
                ))}
              </thead>
              <tbody>
                {data.rows.length === 0 && (
                  <tr><td colSpan={fields.length} className="muted">이 기간에 상담이 없습니다.</td></tr>
                )}
                {data.rows.map((row) => (
                  <tr key={row.no}>
                    {fields.map((field, i) => (
                      <td key={i} className={field.source === "no" ? "num" : field.source !== null && NOWRAP.has(field.source) ? "nowrap" : undefined}>
                        {field.source === "name" && !hideNames ? <Link to={clientLink(row)}>{row.student_name}</Link> : cellText(row, field.source, hideNames)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  )
}

export default LedgerExport
