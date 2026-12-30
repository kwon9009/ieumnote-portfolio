import { useEffect, useRef, useState } from "react"
import { Link } from "react-router"

import { DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import FormEditor from "./FormEditor"
import Pager from "./Pager"
import PrintButton from "./PrintButton"
import PeriodPicker, { usePeriod } from "./PeriodPicker"
import { ApiError, downloadLedgerFile, getForm, getLedger, submitLedger } from "../api"
import { clockText, dateText, endClock, weekdayChar } from "../format"
import { pageCount } from "../paging"
import type { FormField, FormOut, LedgerOut, LedgerRow } from "../types"

const NOWRAP = new Set([
  "when",
  "title",
  "seat",
  "name",
  "group",
  "target",
  "method",
  "minutes",
  "case_no",
])

// "2026.10.29.(목) 14:00~14:45". 서버의 when_text와 같은 형식
export function whenText(heldAt: string, minutes: number | null): string {
  const day = `${heldAt.slice(0, 10).replace(/-/g, ".")}.(${weekdayChar(heldAt)})`
  const start = `${day} ${clockText(heldAt)}`
  return minutes === null ? start : `${start}~${endClock(heldAt, minutes)}`
}

function clientLink(row: LedgerRow): string {
  return row.case_id !== null ? `/cases/${row.case_id}` : `/students/${row.student_id}`
}

// 서버의 ledger_cells와 같은 키를 쓴다. 직접 적는 빈 칸은 빈 문자열
function cellText(row: LedgerRow, source: string | null, hideNames: boolean): string {
  switch (source) {
    case "no":
      return String(row.no)
    case "when":
      return whenText(row.held_at, row.minutes)
    case "title":
      return row.title ?? ""
    case "seat":
      return row.seat
    case "name":
      return hideNames ? "" : row.student_name
    case "group":
      return row.group ?? ""
    case "neis_type":
      return row.neis_type ?? ""
    case "opinion":
      return row.opinion ?? ""
    case "plan":
      return row.plan ?? ""
    case "target":
      return row.target
    case "method":
      return row.method
    case "minutes":
      return row.minutes === null ? "" : String(row.minutes)
    case "case_no":
      return row.case_no ?? ""
    default:
      return ""
  }
}

// over가 같은 이웃 칸은 윗줄을 한 칸으로 합치고, over가 없는 칸은 두 줄을 차지한다
type HeadCell = { label: string; span: number; rows: number }
export function headerRows(fields: FormField[]): HeadCell[][] {
  if (!fields.some((field) => field.over))
    return [fields.map((field) => ({ label: field.label, span: 1, rows: 1 }))]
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

const PAGE = 20 // 화면 한 페이지의 줄 수. 인쇄와 엑셀에는 전부 들어간다

// 상담관리대장. 「2025 위(Wee) 클래스 및 센터 운영 가이드」 80쪽의 서식을 따른다
// '결재 상신'은 이번 대장의 끝 날짜를 저장해 두어 다음 대장을 어디서 시작할지 알려 준다
function LedgerExport() {
  const { today, range, picker } = usePeriod("last")
  const [hideNames, setHideNames] = useState(false)
  const [data, setData] = useState<LedgerOut | null>(null)
  const [form, setForm] = useState<FormOut | null>(null)
  const [formVersion, setFormVersion] = useState(0)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(0) // 0부터. 기간을 바꾸면 처음으로
  const sheetTop = useRef<HTMLDivElement>(null)

  const rangeKey = `${range.start}|${range.end}`

  useEffect(() => {
    getForm("ledger")
      .then(setForm)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."),
      )
  }, [])

  useEffect(() => {
    const [start, end] = rangeKey.split("|")
    if (!start || !end || end < start) {
      return
    }
    let stale = false
    setData(null)
    setError("")
    setPage(0)
    getLedger(start, end)
      .then((body) => {
        if (!stale) setData(body)
      })
      .catch((err) => {
        if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
    return () => {
      stale = true
    }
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
    setData((current) =>
      current === null ? current : { ...current, ledger_until: body.ledger_until },
    )
  }

  function changeForm(next: FormOut) {
    setForm(next)
    setFormVersion((version) => version + 1) // 제목이 바뀌었을 수 있어 대장을 다시 받는다
  }

  const fields = form?.spec.groups[0]?.fields.filter((field) => field.show) ?? []
  const heads = headerRows(fields)
  const count = pageCount(data?.rows.length ?? 0, PAGE)
  const shown = Math.min(page, count - 1)

  return (
    <>
      <PeriodPicker {...picker} />
      <div className="export-options">
        <label>
          <input
            type="checkbox"
            checked={hideNames}
            onChange={(e) => setHideNames(e.target.checked)}
          />{" "}
          이름 숨김
        </label>
        {data?.ledger_until && (
          <span className="muted">마지막 결재 상신: {dateText(data.ledger_until, today)}까지</span>
        )}
      </div>
      {error && <p className="form-error">{error}</p>}
      {(data === null || form === null) && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && form !== null && (
        <>
          <div className="export-actions">
            <PrintButton title={data.title} disabled={busy} />
            <button
              type="button"
              className="line-button"
              disabled={busy}
              onClick={() => run(() => downloadLedgerFile(range.start, range.end, hideNames))}
            >
              엑셀 다운로드
            </button>
            <button
              type="button"
              className="line-button"
              disabled={busy || data.ledger_until === range.end}
              onClick={() => run(submit)}
            >
              결재 상신 ({dateText(range.end, today)}까지)
            </button>
            <button
              type="button"
              className="line-button"
              disabled={busy}
              aria-expanded={editing}
              onClick={() => setEditing(!editing)}
            >
              양식 수정
            </button>
            {!form.is_default && !editing && <span className="muted">수정된 양식</span>}
          </div>
          {editing && (
            <FormEditor form={form} onChange={changeForm} onClose={() => setEditing(false)} />
          )}
          <div className="ledger-sheet" ref={sheetTop} tabIndex={-1}>
            <DocTitle>
              <h4 className="sheet-title">{data.title}</h4>
            </DocTitle>
            <table className="form-table ledger-table">
              <thead>
                {heads.map((cells, r) => (
                  <tr key={r}>
                    {cells.map((cell, i) => (
                      <th
                        key={i}
                        colSpan={cell.span > 1 ? cell.span : undefined}
                        rowSpan={cell.rows > 1 ? cell.rows : undefined}
                      >
                        {cell.label}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody>
                {data.rows.length === 0 && (
                  <tr>
                    <td colSpan={fields.length} className="muted">
                      이 기간에 상담이 없습니다.
                    </td>
                  </tr>
                )}
                {data.rows.map((row, index) => (
                  <tr
                    key={row.no}
                    data-offpage={
                      index < shown * PAGE || index >= (shown + 1) * PAGE ? "true" : undefined
                    }
                  >
                    {fields.map((field, i) => (
                      <td
                        key={i}
                        className={
                          field.source === "no"
                            ? "num"
                            : field.source !== null && NOWRAP.has(field.source)
                              ? "nowrap"
                              : undefined
                        }
                      >
                        {field.source === "name" && !hideNames ? (
                          <Link to={clientLink(row)}>{row.student_name}</Link>
                        ) : (
                          cellText(row, field.source, hideNames)
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
                <DocEndRow span={fields.length} />
              </tbody>
            </table>
          </div>
          <Pager
            page={shown}
            count={count}
            onPage={setPage}
            label="상담관리대장 쪽"
            top={sheetTop}
          />
        </>
      )}
    </>
  )
}

export default LedgerExport
