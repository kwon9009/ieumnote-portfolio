import { useEffect, useRef, useState } from "react"
import { Link } from "react-router"

import { DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import Pager from "./Pager"
import PeriodPicker, { usePeriod } from "./PeriodPicker"
import { ApiError, downloadResultsFile, getResults } from "../api"
import { ALERT_LEVEL_LABEL } from "../labels"
import { pageCount } from "../paging"
import type { ResultsOut } from "../types"

const PAGE = 20 // 화면 한 쪽 (F20-a). 줄은 전부 그려 두고 다른 쪽의 줄은 숨긴다(data-offpage) — 인쇄와 연번은 표 전체 그대로

// 검사 결과 파일 (F9-c, 결정 81): 기간 안 내 담당 학생의 마친 검사를 실시일순 한 표로 — 실시일 · 학년-반-번호 · 이름 · 검사 · 방식 · 총점 · 수준 · 위기 응답.
// 공식 양식이 아닌 자료 파일이라 저장된 값 그대로(해석 · 새 분류 없음, 결정 75). 이름 숨김은 다른 사람에게 보여 줄 때.
// 화면 표가 곧 인쇄되는 장(가로 A4)이고 엑셀도 같은 줄(엑셀은 학년 · 반 · 번호를 따로 — 정렬하기 쉽게). 답하는 중인 실시는 수만 보이고 파일엔 없다.
// 이름을 누르면 학생 화면, 검사 이름을 누르면 결과 화면
function ResultsExport() {
  const { period, setPeriod, custom, setCustom, range, valid } = usePeriod("this")
  const [hideNames, setHideNames] = useState(false)
  const [data, setData] = useState<ResultsOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(0) // 화면의 지금 쪽 (0부터). 기간을 바꾸면 첫 쪽으로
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
      .then((body) => { if (!stale) setData(body) })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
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
      <h3>검사 결과</h3>
      <PeriodPicker period={period} onPeriod={setPeriod} custom={custom} onCustom={setCustom} />
      <div className="export-options">
        <label><input type="checkbox" checked={hideNames} onChange={(e) => setHideNames(e.target.checked)} /> 이름 숨김</label>
        {data !== null && data.unfinished > 0 && <span className="muted results-unfinished">답하는 중인 실시는 빠집니다</span>}
      </div>
      {error && <p className="form-error">{error}</p>}
      {data === null && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" disabled={busy} onClick={() => window.print()}>인쇄</button>
            <button type="button" className="line-button" disabled={busy} onClick={download}>엑셀 다운로드</button>
          </div>
          <div className="ledger-sheet results-sheet" ref={sheetTop} tabIndex={-1}>
            <DocTitle><h4 className="sheet-title">{data.title}</h4></DocTitle>
            <table className="form-table results-table">
              <thead>
                <tr><th>연번</th><th>실시일</th><th>학년-반-번호</th><th>이름</th><th>검사</th><th>방식</th><th>총점</th><th>수준</th><th>{ALERT_LEVEL_LABEL.crisis}</th></tr>
              </thead>
              <tbody>
                {data.rows.length === 0 && (
                  <tr><td colSpan={9} className="muted">이 기간에 마친 검사가 없습니다.</td></tr>
                )}
                {data.rows.map((row, index) => (
                  <tr key={row.run_id} data-crisis={row.crisis ? "true" : undefined} data-offpage={index < shown * PAGE || index >= (shown + 1) * PAGE ? "true" : undefined}>
                    <td className="num">{row.no}</td>
                    <td className="nowrap">{row.administered_on.replace(/-/g, ".")}</td>
                    <td className="nowrap">{row.seat}</td>
                    {/* 이름, 검사 이름, 수준은 길 수 있어 칸 안에서 꺾는다 (F22-f): 한 줄로 묶어 두면 긴 검사 이름이 표를 종이 밖으로 민다 */}
                    <td>{hideNames ? "" : <Link to={`/students/${row.student_id}`}>{row.student_name}</Link>}</td>
                    <td><Link to={`/runs/${row.run_id}`}>{row.assessment_name}</Link></td>
                    <td className="nowrap">{row.mode}</td>
                    <td className="num">{row.total_score === null ? "" : `${row.total_score}${row.prorated ? " (환산)" : ""}`}</td>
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
