import { useEffect, useRef, useState } from "react"
import { Link } from "react-router"

import { DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import Pager from "./Pager"
import PrintButton from "./PrintButton"
import PeriodPicker, { usePeriod } from "./PeriodPicker"
import { ApiError, downloadResultsFile, getResults } from "../api"
import { ALERT_LEVEL_LABEL } from "../labels"
import { pageCount } from "../paging"
import type { ResultsOut } from "../types"

const PAGE = 20 // 화면 한 페이지의 줄 수. 인쇄와 엑셀에는 전부 들어간다

// 기간 안에 제출된 검사의 목록. 공식 양식이 아니라 자료용이라 저장된 값을 그대로 보여 준다
function ResultsExport() {
  const { range, valid, picker } = usePeriod("this")
  const [hideNames, setHideNames] = useState(false)
  const [data, setData] = useState<ResultsOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(0) // 0부터. 기간을 바꾸면 처음으로
  const sheetTop = useRef<HTMLDivElement>(null)
  const rangeKey = `${range.start}|${range.end}`

  useEffect(() => {
    if (!valid) {
      return
    }
    const [start, end] = rangeKey.split("|")
    let stale = false
    setData(null)
    setError("")
    setPage(0)
    getResults(start, end)
      .then((body) => {
        if (!stale) setData(body)
      })
      .catch((err) => {
        if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
    return () => {
      stale = true
    }
  }, [rangeKey, valid])

  async function download() {
    if (busy) {
      return
    }
    setBusy(true)
    setError("")
    try {
      await downloadResultsFile(range.start, range.end, hideNames)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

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
        {data !== null && data.unfinished > 0 && (
          <span className="muted results-unfinished">답하는 중인 실시는 빠집니다</span>
        )}
      </div>
      {error && <p className="form-error">{error}</p>}
      {data === null && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && (
        <>
          <div className="export-actions">
            <PrintButton title={data.title} disabled={busy} />
            <button type="button" className="line-button" disabled={busy} onClick={download}>
              엑셀 다운로드
            </button>
          </div>
          <div className="ledger-sheet results-sheet" ref={sheetTop} tabIndex={-1}>
            <DocTitle>
              <h4 className="sheet-title">{data.title}</h4>
            </DocTitle>
            <table className="form-table results-table">
              <thead>
                <tr>
                  <th>연번</th>
                  <th>실시일</th>
                  <th>학년-반-번호</th>
                  <th>이름</th>
                  <th>검사</th>
                  <th>방식</th>
                  <th>총점</th>
                  <th>수준</th>
                  <th>{ALERT_LEVEL_LABEL.crisis}</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.length === 0 && (
                  <tr>
                    <td colSpan={9} className="muted">
                      이 기간에 마친 검사가 없습니다.
                    </td>
                  </tr>
                )}
                {data.rows.map((row, index) => (
                  <tr
                    key={row.run_id}
                    data-crisis={row.crisis ? "true" : undefined}
                    data-offpage={
                      index < shown * PAGE || index >= (shown + 1) * PAGE ? "true" : undefined
                    }
                  >
                    <td className="num">{row.no}</td>
                    <td className="nowrap">{row.administered_on.replace(/-/g, ".")}</td>
                    <td className="nowrap">{row.seat}</td>
                    <td>
                      {hideNames ? (
                        ""
                      ) : (
                        <Link to={`/students/${row.student_id}`}>{row.student_name}</Link>
                      )}
                    </td>
                    <td>
                      <Link to={`/runs/${row.run_id}`}>{row.assessment_name}</Link>
                    </td>
                    <td className="nowrap">{row.mode}</td>
                    <td className="num">
                      {row.total_score === null
                        ? ""
                        : `${row.total_score}${row.prorated ? " (환산)" : ""}`}
                    </td>
                    <td>{row.band_label ?? ""}</td>
                    <td className="nowrap">{row.crisis ? "있음" : ""}</td>
                  </tr>
                ))}
                <DocEndRow span={9} />
              </tbody>
            </table>
          </div>
          <Pager page={shown} count={count} onPage={setPage} label="검사 결과 쪽" top={sheetTop} />
        </>
      )}
    </>
  )
}

export default ResultsExport
