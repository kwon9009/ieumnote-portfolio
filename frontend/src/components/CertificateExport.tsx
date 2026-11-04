import { useCallback, useEffect, useState } from "react"

import StudentPick from "./StudentPick"
import { whenText } from "./LedgerExport"
import { ApiError, getCertificate, getMe } from "../api"
import { schoolYearOf, todayISO } from "../format"
import type { CertificateOut, StudentListItem } from "../types"

// 상담 사실 확인서 (F9-b-③, 결정 76): 17개 시도교육청 공동 「가정형 위(Wee)센터 매뉴얼」(자료 24-12) [2-Ⅱ-8] 상담 사실 확인서(예시)의 칸 그대로 —
// 1. 인적 사항(성명 · 성별 · 학교 · 학년/반) 2. 상담 확인 내용(상담 확인서 요청 관련 기관 및 문서 번호 · 상담 일시 · 상담기관 및 상담장소 · 주요상담내용 · 참고사항)
// "위와 같이 상담하였음을 확인합니다." · 날짜 · 확인자 서명 · 학교장. 외부 제출용이라 상세 일지는 싣지 않는다 — 상담 일시는 기록에서 자동, 나머지 칸은 상담사가 적는다.
// 학교 이름은 이 브라우저가 기억한다(F14 학교 프로필로 옮긴다). 대전광역시교육청 양식은 웹에 없어 공통 양식을 쓴다(2026-11-04)
const SCHOOL_KEY = "ieumnote.school"
type Period = "this" | "last" | "custom"

function loadSchool(): string {
  try {
    return localStorage.getItem(SCHOOL_KEY) ?? ""
  } catch {
    return ""
  }
}

function rangeOf(period: Period, today: string, custom: { start: string; end: string }): { start: string; end: string } {
  const year = schoolYearOf(today)
  if (period === "this") return { start: `${year}-03-01`, end: today }
  if (period === "last") return { start: `${year - 1}-03-01`, end: `${year}-02-28` }
  return custom
}

function dateWords(iso: string): string {
  return `${iso.slice(0, 4)}년 ${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일`
}

// 주요상담내용의 기본 글 — 회기 수와 상담구분만('개인상담 5회(학업, 대인관계), 보호자 상담 1회'). 상담사가 고쳐 쓸 수 있다
function defaultSummary(data: CertificateOut): string {
  const parts: string[] = []
  if (data.counts.student > 0) parts.push(`개인상담 ${data.counts.student}회${data.types.length > 0 ? `(${data.types.join(", ")})` : ""}`)
  if (data.counts.guardian > 0) parts.push(`보호자 상담 ${data.counts.guardian}회`)
  if (data.counts.teacher > 0) parts.push(`교사 자문 ${data.counts.teacher}회`)
  return parts.join(", ")
}

function CertificateExport() {
  const today = todayISO()
  const [student, setStudent] = useState<StudentListItem | null>(null)
  const [period, setPeriod] = useState<Period>("this")
  const [custom, setCustom] = useState({ start: `${schoolYearOf(today)}-03-01`, end: today })
  const [data, setData] = useState<CertificateOut | null>(null)
  const [error, setError] = useState("")
  const [school, setSchool] = useState(loadSchool)
  const [fields, setFields] = useState({ request: "", place: "", summary: "", note: "", date: today, confirmer: "" })
  const [summaryTouched, setSummaryTouched] = useState(false)
  const onPick = useCallback((one: StudentListItem | null) => setStudent(one), [])

  const range = rangeOf(period, today, custom)
  const rangeKey = `${range.start}|${range.end}`

  useEffect(() => {
    getMe().then((me) => setFields((current) => (current.confirmer ? current : { ...current, confirmer: me.name }))).catch(() => undefined)
  }, [])

  useEffect(() => {
    if (student === null) {
      setData(null)
      return
    }
    const [start, end] = rangeKey.split("|")
    if (!start || !end || end < start) {
      return
    }
    let stale = false
    setData(null)
    setError("")
    getCertificate(student.id, start, end)
      .then((body) => {
        if (!stale) {
          setData(body)
          setSummaryTouched(false)
          setFields((current) => ({ ...current, summary: defaultSummary(body) }))
        }
      })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [student, rangeKey])

  function saveSchool(value: string) {
    setSchool(value)
    try {
      localStorage.setItem(SCHOOL_KEY, value)
    } catch {
      // 저장소를 못 쓰는 브라우저 — 이번 화면에서만
    }
  }

  const place = fields.place || (school ? `${school} Wee클래스` : "Wee클래스")

  return (
    <>
      <h3>상담 사실 확인서</h3>
      <StudentPick onPick={onPick} />
      {student !== null && (
        <>
          <div className="export-period" role="group" aria-label="기간">
            <button type="button" className="chip" aria-pressed={period === "this"} onClick={() => setPeriod("this")}>이번 학년도</button>
            <button type="button" className="chip" aria-pressed={period === "last"} onClick={() => setPeriod("last")}>지난 학년도</button>
            <button type="button" className="chip" aria-pressed={period === "custom"} onClick={() => setPeriod("custom")}>직접</button>
            {period === "custom" && (
              <span className="export-custom">
                <input type="date" aria-label="시작" value={custom.start} max={custom.end || undefined} onChange={(e) => setCustom({ ...custom, start: e.target.value })} />
                ~
                <input type="date" aria-label="끝" value={custom.end} min={custom.start || undefined} onChange={(e) => setCustom({ ...custom, end: e.target.value })} />
              </span>
            )}
          </div>
          <div className="doc-fields">
            <label>학교<input value={school} maxLength={40} placeholder="예: 대전○○중학교" onChange={(e) => saveSchool(e.target.value)} /></label>
            <label>요청 기관 및 문서 번호<input value={fields.request} maxLength={100} placeholder="예: ○○병원 / 제2026-12호" onChange={(e) => setFields({ ...fields, request: e.target.value })} /></label>
            <label>상담기관 및 상담장소<input value={fields.place} maxLength={60} placeholder={place} onChange={(e) => setFields({ ...fields, place: e.target.value })} /></label>
            <label className="doc-field-wide">주요상담내용<textarea value={fields.summary} rows={2} maxLength={300} onChange={(e) => { setSummaryTouched(true); setFields({ ...fields, summary: e.target.value }) }} /></label>
            <label className="doc-field-wide">참고사항<input value={fields.note} maxLength={200} onChange={(e) => setFields({ ...fields, note: e.target.value })} /></label>
            <label>날짜<input type="date" value={fields.date} onChange={(e) => setFields({ ...fields, date: e.target.value })} /></label>
            <label>확인자<input value={fields.confirmer} maxLength={30} onChange={(e) => setFields({ ...fields, confirmer: e.target.value })} /></label>
          </div>
        </>
      )}
      {error && <p className="form-error">{error}</p>}
      {student !== null && data === null && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
            <span className="muted">회기 {data.sessions.length}{summaryTouched ? "" : ", 주요상담내용은 자동 — 고쳐 쓸 수 있습니다"}</span>
          </div>
          <div className="doc-sheet certificate-sheet">
            <h4 className="sheet-title">상담 사실 확인서</h4>
            <p className="doc-section">1. 인적 사항</p>
            <table className="form-table doc-table">
              <tbody>
                <tr><th>성명</th><td>{data.student.name}</td><th>성별</th><td>{data.student.gender ?? ""}</td></tr>
                <tr><th>학교</th><td>{school}</td><th>학년/반</th><td>{data.student.seat}</td></tr>
              </tbody>
            </table>
            <p className="doc-section">2. 상담 확인 내용</p>
            <table className="form-table doc-table doc-table-2">
              <thead>
                <tr><th>구분</th><th>내용</th></tr>
              </thead>
              <tbody>
                <tr><th>상담 확인서 요청 관련 기관 및 문서 번호</th><td>{fields.request}</td></tr>
                <tr>
                  <th>상담 일시</th>
                  <td className="doc-sessions">
                    {data.sessions.length === 0 ? <span className="muted">이 기간에 상담이 없습니다.</span> : data.sessions.map((one, index) => (
                      <span key={index} className="doc-session">{whenText(one.held_at, one.minutes)} ({one.target === "본인" ? "학생" : one.target})</span>
                    ))}
                  </td>
                </tr>
                <tr><th>상담기관 및 상담장소</th><td>{place}</td></tr>
                <tr><th>주요상담내용</th><td className="doc-text">{fields.summary}</td></tr>
                <tr><th>참고사항</th><td className="doc-text">{fields.note}</td></tr>
              </tbody>
            </table>
            <p className="doc-confirm">위와 같이 상담하였음을 확인합니다.</p>
            <p className="doc-date">{dateWords(fields.date)}</p>
            <p className="doc-sign">확인자 {fields.confirmer} <span className="muted">(서명)</span></p>
            <p className="doc-head">{school} 학교장</p>
          </div>
        </>
      )}
    </>
  )
}

export default CertificateExport
