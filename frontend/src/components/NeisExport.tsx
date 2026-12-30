import { useCallback, useEffect, useRef, useState } from "react"
import { Link } from "react-router"

import KeepWords from "./KeepWords"
import Pager from "./Pager"
import { PeriodDates, monthRange, sameRange } from "./PeriodPicker"
import type { Range } from "./PeriodPicker"
import { ApiError, downloadNeisFile, getNeisRows, markNeisUploaded } from "../api"
import { clockText, dateText, todayISO } from "../format"
import { pageCount, pageSlice } from "../paging"
import { useSettings } from "../settings"
import type { NeisList, NeisQuery, NeisRow } from "../types"

const PAGE = 20 // 화면 한 페이지의 줄 수. 파일과 업로드 완료 처리는 표 전체에 적용된다

// [이름, 몇 달 전인지]
const MONTHS: [string, number][] = [
  ["지난 달", 1],
  ["이번 달", 0],
]

// 기간을 고르기 전에 보여 줄 날짜. 첫 미업로드 내역부터 오늘까지
function spanOf(rows: NeisRow[], today: string): Range {
  if (rows.length === 0) {
    return { start: `${today.slice(0, 8)}01`, end: today }
  }
  const days = rows.map((row) => row.held_at.slice(0, 10)).sort()
  const last = days[days.length - 1]
  return { start: days[0], end: last > today ? last : today }
}

// 빠진 값을 채울 화면. 일지는 케이스나 학생 화면, 일정은 그 달의 일정
function fillLink(row: NeisRow): string {
  if (row.note_id !== null) {
    return row.case_id !== null ? `/cases/${row.case_id}` : `/students/${row.student_id}`
  }
  return `/schedule?month=${row.held_at.slice(0, 7)}`
}

// 나이스 업로드 파일. 「2025 위(Wee) 클래스 및 센터 운영 가이드」 129쪽 서식 3의 16열을 만든다
// 상담구분이나 시간이 비어 있는 내역은 파일에서 빼고 이유를 표에 보여 준다
// 파일을 받은 뒤 '업로드 완료 처리'를 눌러야 올린 내역이 된다
function NeisExport() {
  const today = todayISO()
  const [pending, setPending] = useState(true) // 미업로드 내역만 볼지
  const [range, setRange] = useState<Range | null>(null) // null이면 아직 고르지 않음(미업로드 전체)
  const settings = useSettings()
  const [list, setList] = useState<NeisList | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [downloaded, setDownloaded] = useState<string[]>([]) // 방금 받은 파일에 들어간 내역
  const [page, setPage] = useState(0) // 0부터. 기간을 바꾸면 처음으로
  const tableTop = useRef<HTMLDivElement>(null)

  const query: NeisQuery =
    range === null
      ? { pending: true }
      : { start: range.start || undefined, end: range.end || undefined, pending }
  const queryKey = JSON.stringify(query)

  // 두 날짜를 잇달아 고치면 먼저 보낸 요청의 응답이 늦게 올 수 있어 버린다
  const latest = useRef(0)
  const load = useCallback(() => {
    const mine = ++latest.current
    setError("")
    getNeisRows(JSON.parse(queryKey) as NeisQuery)
      .then((body) => {
        if (mine === latest.current) setList(body)
      })
      .catch((err) => {
        if (mine === latest.current)
          setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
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
      setDownloaded(
        list.rows
          .filter((row) => row.issues.length === 0 && row.uploaded_at === null)
          .map((row) => row.key),
      )
      load()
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
  const toMark = downloaded.filter((key) =>
    rows.some((row) => row.key === key && row.uploaded_at === null),
  )
  const count = pageCount(rows.length, PAGE)
  const shown = Math.min(page, count - 1)
  const span = range ?? (list !== null ? spanOf(rows, today) : null)

  // 필터를 바꿔도 지금 보이는 기간을 유지한다
  function togglePending() {
    if (span === null) {
      return // 첫 내역을 받기 전
    }
    setRange(span)
    setPending(!query.pending)
  }

  return (
    <>
      <div className="export-period">
        <button type="button" className="chip" aria-pressed={query.pending} onClick={togglePending}>
          미업로드
        </button>
        <span className="export-period-set" role="group" aria-label="기간">
          {MONTHS.map(([label, back]) => (
            <button
              key={label}
              type="button"
              className="chip"
              aria-pressed={span !== null && sameRange(span, monthRange(today, back))}
              onClick={() => setRange(monthRange(today, back))}
            >
              {label}
            </button>
          ))}
          {span !== null && <PeriodDates range={span} onRange={setRange} />}
        </span>
      </div>
      {settings !== null && (
        <p className="export-values">
          파일 값: {settings.me.neis_category}, {settings.school.wee},{" "}
          {settings.me.neis_affiliation} <Link to="/me">내 정보</Link>
        </p>
      )}

      {error && <p className="form-error">{error}</p>}
      {list === null && !error && <p className="muted">불러오는 중…</p>}
      {list !== null && (
        <>
          <div className="export-actions">
            <button
              type="button"
              className="fill-button"
              disabled={busy || list.ready === 0}
              onClick={download}
            >
              엑셀 다운로드
            </button>
            {toMark.length > 0 && (
              <button
                type="button"
                className="line-button"
                disabled={busy}
                onClick={() => mark(toMark, true)}
              >
                업로드 완료 처리
              </button>
            )}
            {list.fill > 0 && <span className="export-issue">미입력 항목 있음</span>}
          </div>
          {rows.length === 0 ? (
            <p className="muted">
              {!query.pending
                ? "해당 기간의 내역이 없습니다."
                : range === null
                  ? "미업로드 내역이 없습니다."
                  : "해당 기간의 미업로드 내역이 없습니다."}
            </p>
          ) : (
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
                    <tr
                      key={row.key}
                      data-fill={row.issues.length > 0}
                      data-uploaded={row.uploaded_at !== null}
                    >
                      <td className="export-when">
                        {dateText(row.held_at, today)} {clockText(row.held_at)}
                      </td>
                      <td>
                        {row.who}
                        {row.student_label && (
                          <>
                            {" "}
                            <span className="muted">
                              <KeepWords text={row.student_label} />
                            </span>
                          </>
                        )}
                      </td>
                      <td>
                        {row.group ?? "-"}
                        {row.neis_type && ` › ${row.neis_type}`}
                        {row.headcount !== null && row.headcount > 1 && (
                          <span className="muted"> {row.headcount}명</span>
                        )}
                      </td>
                      <td>{row.line ?? ""}</td>
                      <td className="export-minutes">
                        {row.minutes !== null ? `${row.minutes}분` : ""}
                      </td>
                      <td className="export-title">{row.title ?? ""}</td>
                      <td className="export-mark">
                        {row.issues.length > 0 ? (
                          <>
                            <span className="export-issue">{row.issues.join(", ")}</span>{" "}
                            <Link to={fillLink(row)}>입력</Link>
                          </>
                        ) : row.uploaded_at !== null ? (
                          <>
                            완료 {dateText(row.uploaded_at, today)}{" "}
                            <button
                              type="button"
                              className="link-button"
                              disabled={busy}
                              onClick={() => mark([row.key], false)}
                            >
                              취소
                            </button>
                          </>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Pager
                page={shown}
                count={count}
                onPage={setPage}
                label="나이스 내역 쪽"
                top={tableTop}
              />
            </div>
          )}
        </>
      )}
    </>
  )
}

export default NeisExport
