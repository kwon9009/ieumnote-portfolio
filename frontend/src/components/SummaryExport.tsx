import { useEffect, useState } from "react"

import { DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import PeriodPicker, { usePeriod } from "./PeriodPicker"
import PrintButton from "./PrintButton"
import { ApiError, downloadSummaryFile, getSummary } from "../api"
import { ALERT_LEVEL_LABEL } from "../labels"
import type { SummaryOut } from "../types"

// 상담 실적 집계. 공식 통계는 나이스가 만들고, 이 표는 올린 내역과 대조할 때 쓴다
function SummaryExport() {
  const { range, valid, picker } = usePeriod("last")
  const [data, setData] = useState<SummaryOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const rangeKey = `${range.start}|${range.end}`

  useEffect(() => {
    if (!valid) {
      return
    }
    const [start, end] = rangeKey.split("|")
    let stale = false
    setData(null)
    setError("")
    getSummary(start, end)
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
      await downloadSummaryFile(range.start, range.end)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PeriodPicker {...picker} />
      <p className="export-note">
        공식 실적 통계는 나이스 상담현황에서 만들어집니다. 이 집계는 나이스 업로드 내역과 대조하거나
        상담 실적 수를 셀 때 씁니다.
      </p>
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
          <div className="doc-sheet summary-sheet">
            <DocTitle>
              <h4 className="sheet-title">{data.title}</h4>
            </DocTitle>
            <table className="form-table summary-table summary-lines">
              <thead>
                <tr>
                  <th>대분류</th>
                  <th>중분류</th>
                  <th>상담구분</th>
                  <th>건수</th>
                  <th>인원</th>
                  <th>시간(분)</th>
                </tr>
              </thead>
              <tbody>
                {data.lines.length === 0 && (
                  <tr>
                    <td colSpan={6} className="muted">
                      이 기간에 기록이 없습니다.
                    </td>
                  </tr>
                )}
                {data.lines.map((line, index) => (
                  <tr key={index}>
                    <td>{line.category ?? "분류 없음"}</td>
                    <td>{line.group ?? ""}</td>
                    <td>{line.neis_type ?? ""}</td>
                    <td className="num">{line.count}</td>
                    <td className="num">{line.headcount}</td>
                    <td className="num">{line.minutes}</td>
                  </tr>
                ))}
                <tr className="summary-total">
                  <td>합계</td>
                  <td></td>
                  <td></td>
                  <td className="num">{data.total.count}</td>
                  <td className="num">{data.total.headcount}</td>
                  <td className="num">{data.total.minutes}</td>
                </tr>
              </tbody>
            </table>
            <table className="form-table summary-table summary-counts">
              <tbody>
                <tr>
                  <th>학생 상담</th>
                  <td className="num">{data.student_sessions}회</td>
                  <th>보호자 상담</th>
                  <td className="num">{data.guardian_sessions}회</td>
                </tr>
                <tr>
                  <th>상담한 학생</th>
                  <td className="num">{data.students}명</td>
                  <th>나이스 업로드 완료</th>
                  <td className="num">{data.uploaded}</td>
                </tr>
                <tr>
                  <th>미입력 항목 있음</th>
                  <td className="num" colSpan={3}>
                    {data.fill}
                  </td>
                </tr>
              </tbody>
            </table>
            <table className="form-table summary-table summary-tests">
              <thead>
                <tr>
                  <th>검사</th>
                  <th>실시</th>
                  <th>{ALERT_LEVEL_LABEL.crisis}</th>
                </tr>
              </thead>
              <tbody>
                {data.assessments.map((test) => (
                  <tr key={test.name}>
                    <td>{test.name}</td>
                    <td className="num">{test.count}</td>
                    <td className="num">{test.crisis}</td>
                  </tr>
                ))}
                <tr>
                  <td>외부 검사 결과</td>
                  <td className="num">{data.external}</td>
                  <td></td>
                </tr>
                <tr>
                  <td>그림검사 기록</td>
                  <td className="num">{data.drawings}</td>
                  <td></td>
                </tr>
                <DocEndRow span={3} />
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  )
}

export default SummaryExport
