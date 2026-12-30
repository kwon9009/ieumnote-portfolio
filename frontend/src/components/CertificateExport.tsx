import { Fragment, useCallback, useEffect, useState } from "react"
import type { ReactNode } from "react"
import { Link } from "react-router"

import { DocClosing, DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import FormEditor from "./FormEditor"
import PrintButton from "./PrintButton"
import StudentPick from "./StudentPick"
import { whenText } from "./LedgerExport"
import { PeriodDates, sameRange } from "./PeriodPicker"
import type { Range } from "./PeriodPicker"
import { ApiError, getCertificate, getForm, getMe } from "../api"
import { dateWords, schoolYearOf, schoolYearRange, todayISO } from "../format"
import { useSettings } from "../settings"
import type { CertificateOut, FormField, FormGroup, FormOut, StudentListItem } from "../types"

const TYPED = new Set(["request", "place", "summary", "note"]) // 상담사가 적는 칸
type Preset = "this" | "last"
const PRESETS: [Preset, string][] = [
  ["this", "이번 학년도"],
  ["last", "지난 학년도"],
]

function presetRange(preset: Preset, today: string): Range {
  const year = schoolYearOf(today)
  // 윤년의 2월 29일도 포함된다
  return preset === "this" ? { start: `${year}-03-01`, end: today } : schoolYearRange(year - 1)
}

// 예: "개인상담 5회(학업, 대인관계), 보호자 상담 1회"
function defaultSummary(data: CertificateOut): string {
  const parts: string[] = []
  if (data.counts.student > 0)
    parts.push(
      `개인상담 ${data.counts.student}회${data.types.length > 0 ? `(${data.types.join(", ")})` : ""}`,
    )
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

// 자료 칸은 그 키, 추가한 빈 칸은 '묶음:순서'
function valueKey(group: FormGroup, index: number, field: FormField): string {
  return field.source ?? `${group.key}:${index}`
}

function pairs<T>(items: T[]): T[][] {
  const out: T[][] = []
  for (let i = 0; i < items.length; i += 2) out.push(items.slice(i, i + 2))
  return out
}

// 상담 사실 확인서. 17개 시도교육청 공동 「가정형 위(Wee)센터 매뉴얼」의 예시를 따른다
// 외부에 제출하는 서류라 상담 내용은 싣지 않는다. 상담 일시는 기록에서 채우고 나머지는 상담사가 적는다
function CertificateExport() {
  const today = todayISO()
  const [student, setStudent] = useState<StudentListItem | null>(null)
  const [choice, setChoice] = useState<Preset | Range>("this") // 버튼으로 고른 기간이나 직접 고른 날짜
  const [data, setData] = useState<CertificateOut | null>(null)
  const [form, setForm] = useState<FormOut | null>(null)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")
  const settings = useSettings()
  const school = settings?.school.name ?? ""
  const wee = settings?.school.wee ?? "Wee클래스"
  const [values, setValues] = useState<Record<string, string>>({})
  const [date, setDate] = useState(today)
  const [confirmer, setConfirmer] = useState("")
  const onPick = useCallback((one: StudentListItem | null) => setStudent(one), [])

  const range = typeof choice === "string" ? presetRange(choice, today) : choice
  const rangeKey = `${range.start}|${range.end}`

  useEffect(() => {
    getForm("certificate")
      .then(setForm)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."),
      )
  }, [])

  useEffect(() => {
    getMe()
      .then((me) => setConfirmer((current) => current || me.name))
      .catch(() => undefined)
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
      .catch((err) => {
        if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
    return () => {
      stale = true
    }
  }, [student, rangeKey])

  function setValue(key: string, value: string) {
    setValues((current) => ({ ...current, [key]: value }))
  }

  const place = values.place || (school ? `${school} ${wee}` : wee)

  function cellOf(key: string, source: string | null): ReactNode {
    if (data === null) return ""
    switch (source) {
      case "name":
        return data.student.name
      case "gender":
        return data.student.gender ?? ""
      case "school":
        return school
      case "seat":
        return data.student.seat
      case "birth_date":
        return data.student.birth_date ?? ""
      case "sessions":
        return data.sessions.length === 0 ? (
          <span className="muted">이 기간에 상담이 없습니다.</span>
        ) : (
          data.sessions.map((one, index) => (
            <span key={index} className="doc-session">
              {whenText(one.held_at, one.minutes)} ({one.target === "본인" ? "학생" : one.target})
            </span>
          ))
        )
      case "place":
        return place
      case "counts":
        return countsText(data)
      default:
        return values[key] ?? ""
    }
  }

  const groups = form?.spec.groups ?? []
  const person = groups[0]
  const content = groups[1]
  const texts = form?.spec.texts ?? {}
  // 양식에 있는 칸, 추가한 빈 칸, 날짜와 확인자 순
  const typed = groups
    .flatMap((group) => group.fields.map((field, index) => ({ group, index, field })))
    .filter(({ field }) => field.show && field.source !== null && TYPED.has(field.source))
  const extra = groups
    .flatMap((group) => group.fields.map((field, index) => ({ group, index, field })))
    .filter(({ field }) => field.show && field.source === null)
  // '학교장' 줄만 다음 장으로 넘어가지 않게 맺음 부분을 표의 마지막 줄로 둔다
  const closing = (
    <DocClosing
      confirm={texts.confirm}
      date={dateWords(date)}
      signer={texts.signer || "확인자"}
      name={confirmer}
      head={texts.head ? `${school} ${texts.head}`.trim() : ""}
    />
  )
  const hasContent = content?.fields.some((field) => field.show) ?? false

  return (
    <>
      <StudentPick onPick={onPick} />
      {student !== null && form !== null && (
        <>
          <div className="export-period" role="group" aria-label="기간">
            {PRESETS.map(([key, label]) => (
              <button
                key={key}
                type="button"
                className="chip"
                aria-pressed={
                  typeof choice === "string"
                    ? choice === key
                    : sameRange(choice, presetRange(key, today))
                }
                onClick={() => setChoice(key)}
              >
                {label}
              </button>
            ))}
            <PeriodDates range={range} onRange={setChoice} />
          </div>
          {school === "" && (
            <p className="muted export-note">
              학교 이름이 비어 있습니다. <Link to="/settings">설정</Link>
            </p>
          )}
          <div className="doc-fields">
            {typed.map(({ group, index, field }) => {
              const key = valueKey(group, index, field)
              if (field.source === "summary") {
                return (
                  <label key={key} className="doc-field-wide">
                    {field.label}
                    <textarea
                      value={values.summary ?? ""}
                      rows={2}
                      maxLength={300}
                      onChange={(e) => setValue("summary", e.target.value)}
                    />
                  </label>
                )
              }
              return (
                <label key={key} className={field.source === "note" ? "doc-field-wide" : undefined}>
                  {field.label}
                  <input
                    value={values[key] ?? ""}
                    maxLength={field.source === "note" ? 200 : 100}
                    placeholder={
                      field.source === "place"
                        ? place
                        : field.source === "request"
                          ? "예: ○○병원 / 제2026-12호"
                          : undefined
                    }
                    onChange={(e) => setValue(key, e.target.value)}
                  />
                </label>
              )
            })}
            {extra.map(({ group, index, field }) => {
              const key = valueKey(group, index, field)
              return (
                <label key={key}>
                  {field.label}
                  <input
                    value={values[key] ?? ""}
                    maxLength={100}
                    onChange={(e) => setValue(key, e.target.value)}
                  />
                </label>
              )
            })}
            <label>
              날짜
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </label>
            <label>
              {texts.signer || "확인자"}
              <input
                value={confirmer}
                maxLength={30}
                onChange={(e) => setConfirmer(e.target.value)}
              />
            </label>
          </div>
        </>
      )}
      {error && <p className="form-error">{error}</p>}
      {student !== null && (data === null || form === null) && !error && (
        <p className="muted">불러오는 중…</p>
      )}
      {data !== null && form !== null && person !== undefined && content !== undefined && (
        <>
          <div className="export-actions">
            <PrintButton title={form.spec.title} head={Boolean(texts.head)} />
            <button
              type="button"
              className="line-button"
              aria-expanded={editing}
              onClick={() => setEditing(!editing)}
            >
              양식 수정
            </button>
            <span className="muted">회기 {data.sessions.length}</span>
            {!form.is_default && !editing && <span className="muted">수정된 양식</span>}
          </div>
          {editing && (
            <FormEditor form={form} onChange={setForm} onClose={() => setEditing(false)} />
          )}
          <div className="doc-sheet certificate-sheet">
            <DocTitle school={false}>
              <h4 className="sheet-title">{form.spec.title}</h4>
            </DocTitle>
            {person.fields.some((field) => field.show) && (
              <>
                <p className="doc-section">{person.label}</p>
                <table className="form-table doc-table">
                  <tbody>
                    {pairs(
                      person.fields
                        .map((field, index) => ({ field, index }))
                        .filter(({ field }) => field.show),
                    ).map((line, r) => (
                      <tr key={r}>
                        {line.map(({ field, index }) => (
                          <Fragment key={index}>
                            <th>{field.label}</th>
                            <td>{cellOf(valueKey(person, index, field), field.source)}</td>
                          </Fragment>
                        ))}
                        {line.length === 1 && (
                          <>
                            <th />
                            <td />
                          </>
                        )}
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
                    <tr>
                      <th>구분</th>
                      <th>내용</th>
                    </tr>
                  </thead>
                  <tbody>
                    {content.fields.map(
                      (field, index) =>
                        field.show && (
                          <tr key={index}>
                            <th>{field.label}</th>
                            <td
                              className={
                                field.source === "sessions"
                                  ? "doc-sessions"
                                  : field.source === "place" || field.source === "counts"
                                    ? undefined
                                    : "doc-text"
                              }
                            >
                              {cellOf(valueKey(content, index, field), field.source)}
                            </td>
                          </tr>
                        ),
                    )}
                    <DocEndRow span={2} signs={false}>
                      {closing}
                    </DocEndRow>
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
