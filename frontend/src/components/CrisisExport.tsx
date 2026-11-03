import { useEffect, useState } from "react"
import { Link } from "react-router"

import { ApiError, downloadCrisisFile, getCrisisList } from "../api"
import { dateText, todayISO } from "../format"
import type { CrisisOut, CrisisRow } from "../types"

// 위기 학생 명단 (F9-b-②, 결정 56): 정서행동 관심군 · 자살위험 · 진행 중 상담의 주의 이상인 담당 학생을 연락처와 함께 한 장으로.
// 위기 상황에서 전화를 걸 사람을 바로 찾는 장이라 보호자 · 연계기관까지 싣는다 — 연락처가 실리므로 열어 볼 때마다 열람 기록이 남는다
function studentLink(row: CrisisRow): string {
  return row.case_id !== null ? `/cases/${row.case_id}` : `/students/${row.student_id}`
}

function CrisisExport() {
  const today = todayISO()
  const [data, setData] = useState<CrisisOut | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let stale = false
    getCrisisList()
      .then((body) => { if (!stale) setData(body) })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [])

  async function download() {
    if (busy) {
      return
    }
    setBusy(true)
    setError("")
    try {
      await downloadCrisisFile()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <h3>위기 학생 명단</h3>
      {error && <p className="form-error">{error}</p>}
      {data === null && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" disabled={busy} onClick={() => window.print()}>인쇄</button>
            <button type="button" className="line-button" disabled={busy} onClick={download}>엑셀 내려받기</button>
            <span className="muted">{data.rows.length}명</span>
          </div>
          <div className="crisis-sheet">
            <h4 className="sheet-title">위기 학생 명단 ({dateText(data.made_at, today)} 기준)</h4>
            <p className="sheet-note">정서행동특성검사 관심군, 자살위험, 상담 진행중 위험도 주의 이상인 담당 학생</p>
            <table className="form-table crisis-table">
              <thead>
                <tr>
                  <th>고유번호</th>
                  <th>학년-반-번호</th>
                  <th>이름</th>
                  <th>성별</th>
                  <th>정서행동특성검사</th>
                  <th>자살위험</th>
                  <th>위험도</th>
                  <th>상담</th>
                  <th>학생 연락처</th>
                  <th>보호자</th>
                  <th>연계기관</th>
                  <th>마지막 상담</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.length === 0 && (
                  <tr><td colSpan={12} className="muted">해당하는 학생이 없습니다.</td></tr>
                )}
                {data.rows.map((row) => (
                  <tr key={row.student_id} data-risk={row.risk ?? undefined}>
                    <td className="nowrap">{row.case_no ?? ""}</td>
                    <td className="nowrap">{row.display_code}</td>
                    <td className="nowrap"><Link to={studentLink(row)}>{row.name}</Link></td>
                    <td>{row.gender ?? ""}</td>
                    <td className="nowrap">{row.concern ?? ""}</td>
                    <td>{row.suicide_risk ? "예" : ""}</td>
                    <td>{row.risk ?? ""}</td>
                    <td className="nowrap">{row.status ?? ""}</td>
                    <td className="nowrap">{row.phone ?? ""}</td>
                    <td>{row.guardians}</td>
                    <td>{row.agencies}</td>
                    <td className="nowrap">{row.last_note_at ? dateText(row.last_note_at, today) : ""}</td>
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

export default CrisisExport
