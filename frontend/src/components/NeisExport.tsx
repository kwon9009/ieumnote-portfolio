import { useCallback, useEffect, useState } from "react"
import { Link } from "react-router"

import { ApiError, downloadNeisFile, getNeisRows, markNeisUploaded } from "../api"
import { clockText, dateText, todayISO } from "../format"
import type { NeisList, NeisQuery, NeisRow, NeisValues } from "../types"

// 실적 내보내기의 '나이스 업로드 파일' 탭 (F9-b-①, 결정 56 · 74 · 75): 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.129 [서식 3]의 16열 · 값 그대로.
// 나이스 줄 = 상담일지('기타' 빼고)와 완료한 프로그램 · 행정 일정. 기본은 '아직 안 올린 줄'. 채울 줄(상담구분 · 시간 · 중분류 · 인원이 비거나 한 줄에 이름)은
// 파일에 들어가지 않고 표에서 까닭과 함께 보인다 — 그 줄의 일지 · 일정으로 가서 채운다. 파일을 내려받은 뒤 '나이스에 올렸음'을 눌러야 올린 줄이 된다(결정 39).
const VALUES_KEY = "ieumnote.neis-values" // 처음 한 번 고르는 값 셋 — 이 브라우저가 기억한다(F14 학교 프로필로 옮긴다)
// 값 셋의 보기 — 가이드 p.78 · p.129 · p.135(결정 75): 상담분류 전문상담 · 순회상담, Wee설치여부 Wee클래스 · Wee센터, 상담사소속은 예시 셋 + 직접
const CATEGORIES = ["전문상담", "순회상담"] as const
const WEE = ["Wee클래스", "Wee센터"] as const
const AFFILIATIONS = ["전문상담교사", "전문상담사", "임상심리사"]
const DEFAULT_VALUES: NeisValues = { category: "전문상담", wee: "Wee클래스", affiliation: "전문상담교사" }
type Period = "pending" | "last" | "this" | "custom"

function loadValues(): NeisValues {
  try {
    const saved = JSON.parse(localStorage.getItem(VALUES_KEY) ?? "null")
    const merged = saved && typeof saved === "object" ? { ...DEFAULT_VALUES, ...saved } : DEFAULT_VALUES
    return {   // 보기 밖의 값(옛 기본값 등)은 기본으로 — 서버가 422로 거절한다
      category: (CATEGORIES as readonly string[]).includes(merged.category) ? merged.category : DEFAULT_VALUES.category,
      wee: (WEE as readonly string[]).includes(merged.wee) ? merged.wee : DEFAULT_VALUES.wee,
      affiliation: typeof merged.affiliation === "string" && merged.affiliation.trim() ? merged.affiliation : DEFAULT_VALUES.affiliation,
    }
  } catch {
    return DEFAULT_VALUES
  }
}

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
  const [values, setValues] = useState<NeisValues>(loadValues)
  const [list, setList] = useState<NeisList | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [downloaded, setDownloaded] = useState<string[]>([]) // 방금 내려받은 파일에 들어간 줄 — '나이스에 올렸음'은 이 줄에 찍는다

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
    load()
  }, [load])

  function saveValues(next: NeisValues) {
    setValues(next)
    try {
      localStorage.setItem(VALUES_KEY, JSON.stringify(next))
    } catch {
      // 저장소를 못 쓰는 브라우저 — 이번 화면에서만 기억
    }
  }

  async function download() {
    if (list === null || busy) {
      return
    }
    setBusy(true)
    setError("")
    try {
      await downloadNeisFile(query, values)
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
      <details className="export-values">
        <summary>파일에 들어갈 값 (처음 한 번): {values.category}, {values.wee}, {values.affiliation}</summary>
        <div className="export-fields">
          <label>상담분류
            <select value={values.category} onChange={(e) => saveValues({ ...values, category: e.target.value })}>
              {CATEGORIES.map((one) => <option key={one} value={one}>{one}</option>)}
            </select>
          </label>
          <label>Wee설치여부
            <select value={values.wee} onChange={(e) => saveValues({ ...values, wee: e.target.value })}>
              {WEE.map((one) => <option key={one} value={one}>{one}</option>)}
            </select>
          </label>
          <label>상담사소속
            <input list="neis-affiliations" value={values.affiliation} maxLength={30} onChange={(e) => saveValues({ ...values, affiliation: e.target.value })} />
            <datalist id="neis-affiliations">{AFFILIATIONS.map((one) => <option key={one} value={one} />)}</datalist>
          </label>
        </div>
      </details>

      {error && <p className="form-error">{error}</p>}
      {list === null && !error && <p className="muted">불러오는 중…</p>}
      {list !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" disabled={busy || list.ready === 0} onClick={download}>엑셀 내려받기 ({list.ready}줄)</button>
            {toMark.length > 0 && (
              <button type="button" className="line-button" disabled={busy} onClick={() => mark(toMark, true)}>나이스에 올렸음 ({toMark.length}줄)</button>
            )}
            {list.fill > 0 && <span className="export-issue">채울 줄 {list.fill}</span>}
            {list.uploaded > 0 && <span className="muted">올린 줄 {list.uploaded}</span>}
          </div>
          {rows.length === 0 ? (
            <p className="muted">{period === "pending" ? "올릴 줄이 없습니다. 모두 올렸습니다." : "이 기간에 나이스 줄이 없습니다."}</p>
          ) : (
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
                {rows.map((row) => (
                  <tr key={row.key} data-fill={row.issues.length > 0} data-uploaded={row.uploaded_at !== null}>
                    <td className="export-when">{dateText(row.held_at, today)} {clockText(row.held_at)}</td>
                    <td>{row.who}{row.student_label && <> <span className="muted">{row.student_label}</span></>}</td>
                    <td>{row.group ?? "—"}{row.neis_type && ` › ${row.neis_type}`}{row.headcount !== null && row.headcount > 1 && <span className="muted"> {row.headcount}명</span>}</td>
                    <td><span className="export-line" data-auto={row.auto}>{row.line ?? ""}</span>{row.auto && <span className="muted"> (자동)</span>}</td>
                    <td className="export-minutes">{row.minutes !== null ? `${row.minutes}분` : ""}</td>
                    <td className="export-title">{row.title ?? ""}</td>
                    <td className="export-mark">
                      {row.issues.length > 0 ? (
                        <><span className="export-issue">{row.issues.join(", ")}</span> <Link to={fillLink(row)}>채우기</Link></>
                      ) : row.uploaded_at !== null ? (
                        <>올림 {dateText(row.uploaded_at, today)} <button type="button" className="link-button" disabled={busy} onClick={() => mark([row.key], false)}>취소</button></>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </>
  )
}

export default NeisExport
