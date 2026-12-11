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

const PAGE = 20 // 표 한 쪽 (F20-a, 사용자 피드백 2026-11-10 '실적 내보내기 화면 페이징 필요'). 다운로드 · 업로드 완료 처리는 쪽과 상관없이 표 전체

// 서류의 나이스 업로드 화면 (F9-b-①, 결정 56, 74, 75. F25-w 전에는 '실적 내보내기'의 '나이스 업로드 파일' 탭이었다): 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.129 [서식 3]의 16열 · 값 그대로.
// 나이스 내역 = 상담일지('기타' 빼고)와 완료한 프로그램 · 행정 일정. 고르는 것은 둘이다 (F24-a, 결정 138, 요구 사항 2026-11-26):
// 상태 필터 '미업로드'(처음에 켜짐)와 기간(버튼 '지난 달', '이번 달'과 늘 보이는 날짜 칸 둘). 두 가지는 함께 적용된다: '미업로드'를 켠 채 '지난 달'을 누르면
// 지난 달의 미업로드 내역만 보이고 파일에도 그것만 들어간다(이미 올린 내역을 다시 올리지 않게). 버튼은 날짜 칸을 그 달로 채우는 지름길이고 '직접' 버튼은 없다.
// 처음에는 미업로드 내역을 날짜 제한 없이 모두 보이고(빠뜨리는 내역이 없게), 날짜 칸에는 그 첫 날짜와 오늘을 적는다.
// 날짜를 고치거나 버튼을 누르거나 '미업로드'를 끄면 그때부터 적힌 기간으로 조회한다. '미업로드'를 끄면 그 기간의 내역 전부가 보인다.
// 미입력 내역(상담구분 · 시간 · 중분류 · 인원이 비거나 한 줄에 이름)은 파일에 들어가지 않고 표에서 까닭과 함께 보인다 — 그 줄의 일지 · 일정으로 가서 채운다.
// 파일을 내려받은 뒤 '업로드 완료 처리'를 눌러야 올린 내역이 된다(결정 39). 값 셋은 학교 설정 · 내 나이스 값(F14-a).
// 파일의 값 셋(상담분류 · Wee설치여부 · 상담사소속)은 학교 설정 · 내 나이스 값(F14-a) — 서버가 넣는다. 여기선 보여 주고 설정으로 보낸다

// 기간 버튼: 이름과 몇 달 전인지. 상담관리대장 같은 다른 서류의 '지난 달', '이번 달'과 같은 기간(PeriodPicker의 monthRange)
const MONTHS: [string, number][] = [["지난 달", 1], ["이번 달", 0]]

// 손대기 전의 날짜 칸: 보이는 미업로드 내역의 첫 날짜부터 오늘까지(오늘보다 늦은 내역이 있으면 그날까지). 내역이 없으면 이번 달 1일부터
function spanOf(rows: NeisRow[], today: string): Range {
  if (rows.length === 0) {
    return { start: `${today.slice(0, 8)}01`, end: today }
  }
  const days = rows.map((row) => row.held_at.slice(0, 10)).sort()
  const last = days[days.length - 1]
  return { start: days[0], end: last > today ? last : today }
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
  const [pending, setPending] = useState(true) // '미업로드'만 볼지
  const [range, setRange] = useState<Range | null>(null) // 고른 기간. null이면 아직 손대지 않음(미업로드 전체를 본다)
  const settings = useSettings()
  const [list, setList] = useState<NeisList | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [downloaded, setDownloaded] = useState<string[]>([]) // 방금 내려받은 파일에 들어간 줄 — '업로드 완료 처리'는 이 줄에 찍는다
  const [page, setPage] = useState(0) // 표의 지금 쪽 (0부터). 기간을 바꾸면 첫 쪽으로, 완료 처리로 줄이 줄면 마지막 쪽으로 맞춘다
  const tableTop = useRef<HTMLDivElement>(null)

  const query: NeisQuery = range === null ? { pending: true } : { start: range.start || undefined, end: range.end || undefined, pending }
  const queryKey = JSON.stringify(query)

  // 늦게 온 앞 요청의 답은 버린다 (F24-a): 날짜 칸이 늘 보여서 두 날짜를 잇달아 고치는 일이 잦다. 첫 날짜만 고친 틈의 요청이 거절되면 그 오류 글이 새 표 위에 남았다
  const latest = useRef(0)
  const load = useCallback(() => {
    const mine = ++latest.current
    setError("")
    getNeisRows(JSON.parse(queryKey) as NeisQuery)
      .then((body) => { if (mine === latest.current) setList(body) })
      .catch((err) => { if (mine === latest.current) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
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
  // 날짜 칸에 적을 기간: 고른 것이 있으면 그것, 없으면 받아 온 미업로드 내역의 기간(받기 전에는 칸을 그리지 않는다)
  const span = range ?? (list !== null ? spanOf(rows, today) : null)

  // '미업로드'를 켜고 끌 때 지금 적힌 기간을 굳힌다(끄면 그 기간의 내역 전부, 다시 켜면 그 기간의 미업로드만)
  function togglePending() {
    if (span === null) {
      return // 첫 내역을 받기 전
    }
    setRange(span)
    setPending(!query.pending)
  }

  return (
    <>
      {/* 상태 필터와 기간은 종류가 다른 필터라 묶음을 나눈다. 둘 다 표 위 한 줄에 두고 함께 적용한다 */}
      <div className="export-period">
        <button type="button" className="chip" aria-pressed={query.pending} onClick={togglePending}>미업로드</button>
        <span className="export-period-set" role="group" aria-label="기간">
          {MONTHS.map(([label, back]) => (
            <button key={label} type="button" className="chip" aria-pressed={span !== null && sameRange(span, monthRange(today, back))} onClick={() => setRange(monthRange(today, back))}>{label}</button>
          ))}
          {span !== null && <PeriodDates range={span} onRange={setRange} />}
        </span>
      </div>
      {settings !== null && (
        <p className="export-values">파일 값: {settings.me.neis_category}, {settings.school.wee}, {settings.me.neis_affiliation} <Link to="/me">내 정보</Link></p>
      )}

      {error && <p className="form-error">{error}</p>}
      {list === null && !error && <p className="muted">불러오는 중…</p>}
      {list !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" disabled={busy || list.ready === 0} onClick={download}>엑셀 다운로드</button>
            {toMark.length > 0 && (
              <button type="button" className="line-button" disabled={busy} onClick={() => mark(toMark, true)}>업로드 완료 처리</button>
            )}
            {/* 줄 수는 적지 않는다 (F22-g, 요구 사항 2026-11-14). 미입력 내역은 파일에서 빠지므로 있다는 것만 알린다. 어느 줄인지는 표의 상태 칸에 보인다 */}
            {list.fill > 0 && <span className="export-issue">미입력 항목 있음</span>}
          </div>
          {rows.length === 0 ? (
            // 기간을 고른 뒤의 빈 표는 '해당 기간의'를 붙인다: '지난 달'만 비었는데 올릴 것이 하나도 없다고 읽히지 않게
            <p className="muted">{!query.pending ? "해당 기간의 내역이 없습니다." : range === null ? "미업로드 내역이 없습니다." : "해당 기간의 미업로드 내역이 없습니다."}</p>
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
                    <td>{row.who}{row.student_label && <> <span className="muted"><KeepWords text={row.student_label} /></span></>}</td>
                    <td>{row.group ?? "-"}{row.neis_type && ` › ${row.neis_type}`}{row.headcount !== null && row.headcount > 1 && <span className="muted"> {row.headcount}명</span>}</td>
                    {/* 비운 한 줄을 서버가 채운 문장(row.auto)에 '(자동)'을 붙이지 않는다 (F24-a, 요구 사항 2026-11-26): 파일에 들어가는 글 그대로만 보인다 */}
                    <td>{row.line ?? ""}</td>
                    <td className="export-minutes">{row.minutes !== null ? `${row.minutes}분` : ""}</td>
                    <td className="export-title">{row.title ?? ""}</td>
                    <td className="export-mark">
                      {row.issues.length > 0 ? (
                        <><span className="export-issue">{row.issues.join(", ")}</span> <Link to={fillLink(row)}>입력</Link></>
                      ) : row.uploaded_at !== null ? (
                        <>완료 {dateText(row.uploaded_at, today)} <button type="button" className="link-button" disabled={busy} onClick={() => mark([row.key], false)}>취소</button></>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager page={shown} count={count} onPage={setPage} label="나이스 내역 쪽" top={tableTop} />
            </div>
          )}
        </>
      )}
    </>
  )
}

export default NeisExport
