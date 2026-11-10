import { useCallback, useEffect, useRef, useState } from "react"
import { Link } from "react-router"

import Pager from "./Pager"
import { ApiError, downloadNeisFile, getNeisRows, markNeisUploaded } from "../api"
import { clockText, dateText, todayISO } from "../format"
import { pageCount, pageSlice } from "../paging"
import { useSettings } from "../settings"
import type { NeisList, NeisQuery, NeisRow } from "../types"

const PAGE = 20 // 표 한 쪽 (F20-a, 사용자 피드백 2026-11-10 '실적 내보내기 화면 페이징 필요'). 다운로드 · 올렸음 표시는 쪽과 상관없이 표 전체

// 실적 내보내기의 '나이스 업로드 파일' 탭 (F9-b-①, 결정 56 · 74 · 75): 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.129 [서식 3]의 16열 · 값 그대로.
// 나이스 줄 = 상담일지('기타' 빼고)와 완료한 프로그램 · 행정 일정. 기본은 '아직 안 올린 줄'. 채울 줄(상담구분 · 시간 · 중분류 · 인원이 비거나 한 줄에 이름)은
// 파일에 들어가지 않고 표에서 까닭과 함께 보인다 — 그 줄의 일지 · 일정으로 가서 채운다. 파일을 내려받은 뒤 '나이스에 올렸음'을 눌러야 올린 줄이 된다(결정 39). 값 셋은 학교 설정 · 내 나이스 값(F14-a).
// 파일의 값 셋(상담분류 · Wee설치여부 · 상담사소속)은 학교 설정 · 내 나이스 값(F14-a) — 서버가 넣는다. 여기선 보여 주고 설정으로 보낸다
type Period = "pending" | "last" | "this" | "custom"

function monthRange(today: string, back: number): { start: string; end: string } {
  const year = Number(today.slice(0, 4))
  const month = Number(today.slice(5, 7)) - 1 - back
  const first = new Date(year, month, 1)
  const last = new Date(year, month + 1, 0)
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
  return { start: iso(first), end: iso(last) }
}

function queryOf(period: Period, today: string, custom: { start: string; end: string }): NeisQuery {
  if (period === "pending") return { pending: true }
  if (period === "last") return { ...monthRange(today, 1), pending: false }
  if (period === "this") return { ...monthRange(today, 0), pending: false }
  return { start: custom.start || undefined, end: custom.end || undefined, pending: false }
}

// 채울 줄의 '채우기' 링크 — 일지는 그 케이스(케이스 없는 기록은 학생 화면), 일정은 그 달의 월간 일정
function fillLink(row: NeisRow): string {
  if (row.note_id !== null) {
    return row.case_id !== null ? `/cases/${row.case_id}` : `/students/${row.student_id}`
  }
  return `/schedule?month=${row.held_at.slice(0, 7)}`
}

function NeisExport() {
  const today = todayISO()
  const [period, setPeriod] = useState<Period>("pending")
  const [custom, setCustom] = useState({ start: monthRange(today, 0).start, end: today })
  const settings = useSettings()
  const [list, setList] = useState<NeisList | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [downloaded, setDownloaded] = useState<string[]>([]) // 방금 내려받은 파일에 들어간 줄 — '나이스에 올렸음'은 이 줄에 찍는다
  const [page, setPage] = useState(0) // 표의 지금 쪽 (0부터). 기간을 바꾸면 첫 쪽으로, 올렸음 표시로 줄이 줄면 마지막 쪽으로 맞춘다
  const tableTop = useRef<HTMLDivElement>(null)

  const query = queryOf(period, today, custom)
  const queryKey = JSON.stringify(query)

  const load = useCallback(() => {
    setError("")
    getNeisRows(JSON.parse(queryKey) as NeisQuery)
      .then(setList)
      .catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [queryKey])

  useEffect(() => {
    setList(null)
    setDownloaded([])
    setPage(0)
    load()
  }, [load])

  async function download() {
    if (list === null || busy) {
      return
    }
    setBusy(true)
    setError("")
    try {
      await downloadNeisFile(query)
      setDownloaded(list.rows.filter((row) => row.issues.length === 0 && row.uploaded_at === null).map((row) => row.key))
      load() // 제목이 매겨졌다
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  async function mark(keys: string[], uploaded: boolean) {
    if (busy || keys.length === 0) {
      return
    }
    setBusy(true)
    setError("")
    try {
      await markNeisUploaded(keys, uploaded)
      setDownloaded([])
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  const rows = list?.rows ?? []
  const toMark = downloaded.filter((key) => rows.some((row) => row.key === key && row.uploaded_at === null))
  const count = pageCount(rows.length, PAGE)
  const shown = Math.min(page, count - 1)

  return (
    <>
      <h3>나이스 업로드 파일</h3>
      <div className="export-period" role="group" aria-label="기간">
        <button type="button" className="chip" aria-pressed={period === "pending"} onClick={() => setPeriod("pending")}>아직 안 올린 줄</button>
        <button type="button" className="chip" aria-pressed={period === "last"} onClick={() => setPeriod("last")}>지난 달</button>
        <button type="button" className="chip" aria-pressed={period === "this"} onClick={() => setPeriod("this")}>이번 달</button>
        <button type="button" className="chip" aria-pressed={period === "custom"} onClick={() => setPeriod("custom")}>직접</button>
        {period === "custom" && (
          <span className="export-custom">
            <input type="date" aria-label="시작" value={custom.start} max={custom.end || undefined} onChange={(e) => setCustom({ ...custom, start: e.target.value })} />
            ~
            <input type="date" aria-label="끝" value={custom.end} min={custom.start || undefined} onChange={(e) => setCustom({ ...custom, end: e.target.value })} />
          </span>
        )}
      </div>
      {settings !== null && (
        <p className="export-values">파일 값: {settings.me.neis_category}, {settings.school.wee}, {settings.me.neis_affiliation} <Link to="/settings">학교 설정</Link></p>
      )}

      {error && <p className="form-error">{error}</p>}
      {list === null && !error && <p className="muted">불러오는 중…</p>}
      {list !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" disabled={busy || list.ready === 0} onClick={download}>엑셀 다운로드 ({list.ready}줄)</button>
            {toMark.length > 0 && (
              <button type="button" className="line-button" disabled={busy} onClick={() => mark(toMark, true)}>나이스에 올렸음 ({toMark.length}줄)</button>
            )}
            {list.fill > 0 && <span className="export-issue">채울 줄 {list.fill}</span>}
            {list.uploaded > 0 && <span className="muted">올린 줄 {list.uploaded}</span>}
          </div>
          {rows.length === 0 ? (
            <p className="muted">{period === "pending" ? "올릴 줄이 없습니다. 모두 올렸습니다." : "이 기간에 나이스 줄이 없습니다."}</p>
          ) : (
            // tabIndex -1 : 표 아래에서 쪽을 넘기면 표 머리로 올리면서 초점도 여기로(Pager의 top)
            <div ref={tableTop} tabIndex={-1}>
            <table className="export-table">
              <thead>
                <tr>
                  <th>일시</th>
                  <th>대상</th>
                  <th>분류</th>
                  <th>상담내용</th>
                  <th className="export-minutes">시간</th>
                  <th className="export-title">제목</th>
                  <th>상태</th>
                </tr>
              </thead>
              <tbody>
                {pageSlice(rows, shown, PAGE).map((row) => (
                  <tr key={row.key} data-fill={row.issues.length > 0} data-uploaded={row.uploaded_at !== null}>
                    <td className="export-when">{dateText(row.held_at, today)} {clockText(row.held_at)}</td>
                    <td>{row.who}{row.student_label && <> <span className="muted">{row.student_label}</span></>}</td>
                    <td>{row.group ?? "-"}{row.neis_type && ` › ${row.neis_type}`}{row.headcount !== null && row.headcount > 1 && <span className="muted"> {row.headcount}명</span>}</td>
                    <td><span className="export-line" data-auto={row.auto}>{row.line ?? ""}</span>{row.auto && <span className="muted"> (자동)</span>}</td>
                    <td className="export-minutes">{row.minutes !== null ? `${row.minutes}분` : ""}</td>
                    <td className="export-title">{row.title ?? ""}</td>
                    <td className="export-mark">
                      {row.issues.length > 0 ? (
                        <><span className="export-issue">{row.issues.join(", ")}</span> <Link to={fillLink(row)}>입력</Link></>
                      ) : row.uploaded_at !== null ? (
                        <>올림 {dateText(row.uploaded_at, today)} <button type="button" className="link-button" disabled={busy} onClick={() => mark([row.key], false)}>취소</button></>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager page={shown} count={count} onPage={setPage} label="나이스 줄 쪽" top={tableTop} />
            </div>
          )}
        </>
      )}
    </>
  )
}

export default NeisExport
