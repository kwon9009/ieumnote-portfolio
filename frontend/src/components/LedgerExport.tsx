import { useEffect, useState } from "react"
import { Link } from "react-router"

import { ApiError, downloadLedgerFile, getLedger, submitLedger } from "../api"
import { clockText, dateText, schoolYearOf, todayISO } from "../format"
import type { LedgerOut, LedgerRow } from "../types"

// 상담관리대장 (F9-b-②, 결정 41 · 56): 한국청소년정책연구원 양식 — 연번 · 상담 일시 · NEIS 상담제목 · 내담자 · 상담주제 · 상담의견 · 조치계획.
// 월 단위 결재 붙임이라 기간 버튼은 지난 달이 기본. 화면의 표가 곧 인쇄되는 장이고(가로 A4), 엑셀도 같은 줄. '이름 가리기'는 다른 사람에게 보여 줄 때만.
// '결재 올림'은 이 기간의 끝 날짜를 표시해 두는 것 — 다음 대장이 어디서 시작하는지 잊지 않게
type Period = "last" | "this" | "first" | "second" | "custom"
const PERIODS: [Period, string][] = [["last", "지난 달"], ["this", "이번 달"], ["first", "1학기"], ["second", "2학기"], ["custom", "직접"]]
const WEEKDAY = "일월화수목금토"

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

function monthRange(today: string, back: number): { start: string; end: string } {
  const year = Number(today.slice(0, 4))
  const month = Number(today.slice(5, 7)) - 1 - back
  return { start: iso(new Date(year, month, 1)), end: iso(new Date(year, month + 1, 0)) }
}

function rangeOf(period: Period, today: string, custom: { start: string; end: string }): { start: string; end: string } {
  const year = schoolYearOf(today)
  if (period === "last") return monthRange(today, 1)
  if (period === "this") return monthRange(today, 0)
  if (period === "first") return { start: `${year}-03-01`, end: `${year}-08-31` }
  if (period === "second") return { start: `${year}-09-01`, end: iso(new Date(year + 1, 2, 0)) } // 2월 말일
  return custom
}

// '2026.10.29.(목) 14:00~14:45' — 서버의 when_text와 같은 꼴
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

function LedgerExport() {
  const today = todayISO()
  const [period, setPeriod] = useState<Period>("last")
  const [custom, setCustom] = useState(monthRange(today, 0))
  const [hideNames, setHideNames] = useState(false)
  const [data, setData] = useState<LedgerOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  const range = rangeOf(period, today, custom)
  const rangeKey = `${range.start}|${range.end}`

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
  }, [rangeKey])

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
        <label><input type="checkbox" checked={hideNames} onChange={(e) => setHideNames(e.target.checked)} /> 이름 가리기 (다른 사람에게 보여 줄 때)</label>
        {data?.ledger_until && <span className="muted">마지막 결재 올림: {dateText(data.ledger_until, today)}까지</span>}
      </div>
      {error && <p className="form-error">{error}</p>}
      {data === null && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" disabled={busy} onClick={() => window.print()}>인쇄</button>
            <button type="button" className="line-button" disabled={busy} onClick={() => run(() => downloadLedgerFile(range.start, range.end, hideNames))}>엑셀 내려받기</button>
            <button type="button" className="line-button" disabled={busy || data.ledger_until === range.end} onClick={() => run(submit)}>결재 올림 ({dateText(range.end, today)}까지)</button>
          </div>
          <div className="ledger-sheet">
            <h4 className="sheet-title">{data.title}</h4>
            <table className="form-table ledger-table">
              <thead>
                <tr>
                  <th>연번</th>
                  <th>상담 일시</th>
                  <th>NEIS 상담제목</th>
                  <th>내담자</th>
                  <th>상담주제</th>
                  <th>상담의견</th>
                  <th>조치계획</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.length === 0 && (
                  <tr><td colSpan={7} className="muted">이 기간에 상담이 없습니다.</td></tr>
                )}
                {data.rows.map((row) => (
                  <tr key={row.no}>
                    <td className="num">{row.no}</td>
                    <td className="nowrap">{whenText(row.held_at, row.minutes)}</td>
                    <td className="nowrap">{row.title ?? ""}</td>
                    <td className="nowrap">{hideNames ? row.student_code : <Link to={clientLink(row)}>{row.student_code} {row.student_name}</Link>}{row.who !== "학생 본인" && <span className="muted"> ({row.who})</span>}</td>
                    <td>{[row.group, row.neis_type].filter(Boolean).join(" › ")}</td>
                    <td>{row.opinion ?? ""}</td>
                    <td>{row.plan ?? ""}</td>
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
