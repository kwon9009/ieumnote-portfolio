import { Fragment, useCallback, useEffect, useState } from "react"
import type { ReactNode } from "react"
import { Link } from "react-router"

import { DocClosing, DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import FormEditor from "./FormEditor"
import StudentPick from "./StudentPick"
import { whenText } from "./LedgerExport"
import { ApiError, getCertificate, getForm, getMe } from "../api"
import { dateWords, schoolYearOf, schoolYearRange, todayISO } from "../format"
import { useSettings } from "../settings"
import type { CertificateOut, FormField, FormGroup, FormOut, StudentListItem } from "../types"

// 상담 사실 확인서 (F9-b-③, 결정 76): 17개 시도교육청 공동 「가정형 위(Wee)센터 매뉴얼」(자료 24-12) [2-Ⅱ-8] 상담 사실 확인서(예시)의 칸 그대로 —
// 1. 인적 사항(성명 · 성별 · 학교 · 학년/반) 2. 상담 확인 내용(상담 확인서 요청 관련 기관 및 문서 번호 · 상담 일시 · 상담기관 및 상담장소 · 주요상담내용 · 참고사항)
// "위와 같이 상담하였음을 확인합니다." · 날짜 · 확인자 서명 · 학교장. 외부 제출용이라 상세 일지는 싣지 않는다 — 상담 일시는 기록에서 자동, 나머지 칸은 상담사가 적는다.
// 학교 이름은 학교 설정(F14-a)에서 — 비어 있으면 설정으로 가는 링크 한 줄. 대전광역시교육청 양식은 웹에 없어 공통 양식을 쓴다(2026-11-04).
// 칸 · 문구는 양식(F9-b-④, FormEditor)을 따른다 — 적는 칸(요청 기관 · 장소 · 주요상담내용 · 참고사항)과 더한 빈 칸은 종이에 찍히지 않는 칸에서 적는다
const TYPED = new Set(["request", "place", "summary", "note"])   // 상담사가 적는 자료 칸
type Period = "this" | "last" | "custom"

function rangeOf(period: Period, today: string, custom: { start: string; end: string }): { start: string; end: string } {
  const year = schoolYearOf(today)
  if (period === "this") return { start: `${year}-03-01`, end: today }
  if (period === "last") return schoolYearRange(year - 1)   // 윤년의 2월 29일까지 든다 (F22-j, 전에는 2월 28일로 적어 두었다)
  return custom
}

// 주요상담내용의 기본 글 — 회기 수와 상담구분만('개인상담 5회(학업, 대인관계), 보호자 상담 1회'). 상담사가 고쳐 쓸 수 있다
function defaultSummary(data: CertificateOut): string {
  const parts: string[] = []
  if (data.counts.student > 0) parts.push(`개인상담 ${data.counts.student}회${data.types.length > 0 ? `(${data.types.join(", ")})` : ""}`)
  if (data.counts.guardian > 0) parts.push(`보호자 상담 ${data.counts.guardian}회`)
  if (data.counts.teacher > 0) parts.push(`교사 자문 ${data.counts.teacher}회`)
  return parts.join(", ")
}

function countsText(data: CertificateOut): string {
  const parts: string[] = []
  if (data.counts.student > 0) parts.push(`학생 ${data.counts.student}회`)
  if (data.counts.guardian > 0) parts.push(`보호자 ${data.counts.guardian}회`)
  if (data.counts.teacher > 0) parts.push(`교사 ${data.counts.teacher}회`)
  return parts.join(", ")
}

// 적는 칸의 키: 자료 칸은 그 키, 더한 빈 칸은 '묶음:차례'
function valueKey(group: FormGroup, index: number, field: FormField): string {
  return field.source ?? `${group.key}:${index}`
}

function pairs<T>(items: T[]): T[][] {
  const out: T[][] = []
  for (let i = 0; i < items.length; i += 2) out.push(items.slice(i, i + 2))
  return out
}

function CertificateExport() {
  const today = todayISO()
  const [student, setStudent] = useState<StudentListItem | null>(null)
  const [period, setPeriod] = useState<Period>("this")
  const [custom, setCustom] = useState({ start: `${schoolYearOf(today)}-03-01`, end: today })
  const [data, setData] = useState<CertificateOut | null>(null)
  const [form, setForm] = useState<FormOut | null>(null)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")
  const settings = useSettings()
  const school = settings?.school.name ?? ""
  const wee = settings?.school.wee ?? "Wee클래스"   // 상담기관 및 상담장소의 기본 — 학교 설정의 Wee 설치 구분 (F14-a)
  const [values, setValues] = useState<Record<string, string>>({})
  const [date, setDate] = useState(today)
  const [confirmer, setConfirmer] = useState("")
  const onPick = useCallback((one: StudentListItem | null) => setStudent(one), [])

  const range = rangeOf(period, today, custom)
  const rangeKey = `${range.start}|${range.end}`

  useEffect(() => {
    getForm("certificate").then(setForm).catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [])

  useEffect(() => {
    getMe().then((me) => setConfirmer((current) => current || me.name)).catch(() => undefined)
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
          setValues((current) => ({ ...current, summary: defaultSummary(body) }))
        }
      })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [student, rangeKey])

  function setValue(key: string, value: string) {
    setValues((current) => ({ ...current, [key]: value }))
  }

  const place = values.place || (school ? `${school} ${wee}` : wee)

  // 자료 키 → 종이에 찍히는 값
  function cellOf(key: string, source: string | null): ReactNode {
    if (data === null) return ""
    switch (source) {
      case "name": return data.student.name
      case "gender": return data.student.gender ?? ""
      case "school": return school
      case "seat": return data.student.seat
      case "birth_date": return data.student.birth_date ?? ""
      case "sessions":
        return data.sessions.length === 0 ? <span className="muted">이 기간에 상담이 없습니다.</span> : data.sessions.map((one, index) => (
          <span key={index} className="doc-session">{whenText(one.held_at, one.minutes)} ({one.target === "본인" ? "학생" : one.target})</span>
        ))
      case "place": return place
      case "counts": return countsText(data)
      default: return values[key] ?? ""   // 적는 칸 · 더한 빈 칸
    }
  }

  const groups = form?.spec.groups ?? []
  const person = groups[0]
  const content = groups[1]
  const texts = form?.spec.texts ?? {}
  // 적는 칸의 차례: 적는 자료 칸(양식 차례) → 더한 빈 칸 → 날짜 · 확인자. 학교는 설정에서
  const typed = groups.flatMap((group) => group.fields.map((field, index) => ({ group, index, field })))
    .filter(({ field }) => field.show && field.source !== null && TYPED.has(field.source))
  const extra = groups.flatMap((group) => group.fields.map((field, index) => ({ group, index, field }))).filter(({ field }) => field.show && field.source === null)
  // 맺음 부분 (F22-j): 확인 문구, 날짜, 확인자, 학교장을 한 덩어리로 묶는다. 페이지 사이에서 갈라져 '학교장'만 다음 장에 남지 않게 한다.
  // 상담 확인 내용의 표가 있으면 그 표의 마지막 줄로 둔다(표의 마지막 줄과 같이 넘어간다, DocEndRow).
  // 다른 서류의 맺음 부분과 같은 부품이다(DocClosing). 여기에는 확인 문구와 고른 날짜, 확인자의 이름을 넣는다.
  // 학교장의 자리에는 직인을 찍는다: 부산광역시교육청 가이드의 상담 확인서(예시, 외부 제출용)가 '학교장 (직인)'이라 적는다
  const closing = (
    <DocClosing confirm={texts.confirm} date={dateWords(date)} signer={texts.signer || "확인자"} name={confirmer} head={texts.head ? `${school} ${texts.head}`.trim() : ""} />
  )
  const hasContent = content?.fields.some((field) => field.show) ?? false

  return (
    <>
      <h3>상담 사실 확인서</h3>
      <StudentPick onPick={onPick} />
      {student !== null && form !== null && (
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
          {school === "" && <p className="muted export-note">학교 이름이 비어 있습니다. <Link to="/settings">설정</Link></p>}
          <div className="doc-fields">
            {typed.map(({ group, index, field }) => {
              const key = valueKey(group, index, field)
              if (field.source === "summary") {
                return <label key={key} className="doc-field-wide">{field.label}<textarea value={values.summary ?? ""} rows={2} maxLength={300} onChange={(e) => setValue("summary", e.target.value)} /></label>
              }
              return (
                <label key={key} className={field.source === "note" ? "doc-field-wide" : undefined}>
                  {field.label}
                  <input value={values[key] ?? ""} maxLength={field.source === "note" ? 200 : 100} placeholder={field.source === "place" ? place : field.source === "request" ? "예: ○○병원 / 제2026-12호" : undefined} onChange={(e) => setValue(key, e.target.value)} />
                </label>
              )
            })}
            {extra.map(({ group, index, field }) => {
              const key = valueKey(group, index, field)
              return <label key={key}>{field.label}<input value={values[key] ?? ""} maxLength={100} onChange={(e) => setValue(key, e.target.value)} /></label>
            })}
            <label>날짜<input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
            <label>{texts.signer || "확인자"}<input value={confirmer} maxLength={30} onChange={(e) => setConfirmer(e.target.value)} /></label>
          </div>
        </>
      )}
      {error && <p className="form-error">{error}</p>}
      {student !== null && (data === null || form === null) && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && form !== null && person !== undefined && content !== undefined && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
            <button type="button" className="line-button" aria-expanded={editing} onClick={() => setEditing(!editing)}>양식 수정</button>
            <span className="muted">회기 {data.sessions.length}</span>
            {!form.is_default && !editing && <span className="muted">수정된 양식</span>}
          </div>
          {editing && <FormEditor form={form} onChange={setForm} onClose={() => setEditing(false)} />}
          <div className="doc-sheet certificate-sheet">
            <DocTitle school={false}><h4 className="sheet-title">{form.spec.title}</h4></DocTitle>
            {person.fields.some((field) => field.show) && (
              <>
                <p className="doc-section">{person.label}</p>
                <table className="form-table doc-table">
                  <tbody>
                    {pairs(person.fields.map((field, index) => ({ field, index })).filter(({ field }) => field.show)).map((line, r) => (
                      <tr key={r}>
                        {line.map(({ field, index }) => (
                          <Fragment key={index}>
                            <th>{field.label}</th>
                            <td>{cellOf(valueKey(person, index, field), field.source)}</td>
                          </Fragment>
                        ))}
                        {line.length === 1 && <><th /><td /></>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            {hasContent && (
              <>
                <p className="doc-section">{content.label}</p>
                <table className="form-table doc-table doc-table-2">
                  <thead>
                    <tr><th>구분</th><th>내용</th></tr>
                  </thead>
                  <tbody>
                    {content.fields.map((field, index) => field.show && (
                      <tr key={index}>
                        <th>{field.label}</th>
                        <td className={field.source === "sessions" ? "doc-sessions" : field.source === "place" || field.source === "counts" ? undefined : "doc-text"}>
                          {cellOf(valueKey(content, index, field), field.source)}
                        </td>
                      </tr>
                    ))}
                    <DocEndRow span={2} signs={false}>{closing}</DocEndRow>
                  </tbody>
                </table>
              </>
            )}
            {!hasContent && closing}
          </div>
        </>
      )}
    </>
  )
}

export default CertificateExport
