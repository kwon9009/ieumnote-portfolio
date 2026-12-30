import { useEffect, useRef, useState } from "react"

import DocSigns, { DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import FormEditor from "./FormEditor"
import Pager from "./Pager"
import PrintButton from "./PrintButton"
import { PeriodDates, sameRange } from "./PeriodPicker"
import type { Range } from "./PeriodPicker"
import StudentPick from "./StudentPick"
import { ApiError, getForm, getRecord } from "../api"
import {
  clockText,
  endClock,
  schoolYearOf,
  schoolYearRange,
  seatText,
  todayISO,
  weekdayChar,
} from "../format"
import { pageCount } from "../paging"
import { FORMULATION_FIELDS, STATUS_LABEL } from "../labels"
import type {
  CaseStatus,
  FormField,
  FormOut,
  FormSource,
  Formulation,
  RecordNote,
  RecordOut,
  StudentListItem,
} from "../types"

const TEXT = new Set(["content", "next_plan"])

export function form4When(heldAt: string, minutes: number | null): string {
  const [year, month, day] = heldAt.slice(0, 10).split("-")
  const start = `${year}년 ${month}월 ${day}일(${weekdayChar(heldAt)}) ${clockText(heldAt)}`
  return minutes === null ? start : `${start}~${endClock(heldAt, minutes)}`
}

// 여러 표의 세로선이 이어지도록 폭을 같게 한다. 폭은 documents.css의 .record-col-*에 있다
export function RecordColumns() {
  return (
    <colgroup>
      <col className="record-col-label" />
      <col className="record-col-short" />
      <col className="record-col-label" />
      <col />
    </colgroup>
  )
}

function sessionLabel(note: RecordNote): string {
  if (note.session_no !== null) return `${note.session_no}회기`
  if (note.pre_intake) return "접수 전 기록"
  return note.target === "본인" ? "-" : `${note.target} 상담`
}

// 직접 적는 빈 칸은 빈 문자열
function cellOf(note: RecordNote, source: string | null): string {
  switch (source) {
    case "session_no":
      return sessionLabel(note)
    case "held_at":
      return form4When(note.held_at, note.minutes)
    case "method":
      return note.method
    case "target":
      return note.target
    case "group":
      return note.group ?? "-"
    case "neis_type":
      return note.neis_type ?? ""
    case "topic":
      return note.topic ?? ""
    case "content":
      return note.content
    case "next_plan":
      return note.next_plan ?? ""
    case "author":
      return note.author ?? ""
    case "minutes":
      return note.minutes === null ? "" : String(note.minutes)
    default:
      return ""
  }
}

// 짧은 칸은 한 줄에 둘씩, 긴 칸과 빈 칸은 한 줄에 하나씩
export function layoutRows(
  fields: FormField[],
  sources: Record<string, FormSource>,
): FormField[][] {
  const rows: FormField[][] = []
  let pending: FormField | null = null
  for (const field of fields) {
    const wide = field.source === null || (sources[field.source]?.wide ?? true)
    if (wide) {
      if (pending !== null) {
        rows.push([pending])
        pending = null
      }
      rows.push([field])
    } else if (pending !== null) {
      rows.push([pending, field])
      pending = null
    } else {
      pending = field
    }
  }
  if (pending !== null) rows.push([pending])
  return rows
}

// 회기 하나의 줄. 케이스 화면의 인쇄용 서류(CaseSheet)에서도 쓴다
export function SessionRows({ note, rows }: { note: RecordNote; rows: FormField[][] }) {
  return (
    <>
      {rows.map((line, r) => (
        <tr key={r}>
          {line.length === 2 ? (
            <>
              <th>{line[0].label}</th>
              <td>{cellOf(note, line[0].source)}</td>
              <th>{line[1].label}</th>
              <td>{cellOf(note, line[1].source)}</td>
            </>
          ) : (
            <>
              <th>{line[0].label}</th>
              <td
                colSpan={3}
                className={
                  line[0].source !== null && TEXT.has(line[0].source) ? "doc-text" : undefined
                }
              >
                {cellOf(note, line[0].source)}
              </td>
            </>
          )}
        </tr>
      ))}
    </>
  )
}

type Preset = "all" | "this" | "last"
const PRESETS: [Preset, string][] = [
  ["all", "전체"],
  ["this", "이번 학년도"],
  ["last", "지난 학년도"],
]

function presetRange(preset: Preset, today: string): Range | null {
  const year = schoolYearOf(today)
  if (preset === "all") return null
  return preset === "this" ? { start: `${year}-03-01`, end: today } : schoolYearRange(year - 1)
}

function wholeSpan(notes: RecordNote[], today: string): Range {
  if (notes.length === 0) {
    return { start: "", end: "" }
  }
  const days = notes.map((note) => note.held_at.slice(0, 10)).sort()
  const last = days[days.length - 1]
  return { start: days[0], end: last > today ? last : today }
}

const NOTES_PAGE = 10 // 화면 한 페이지의 일지 수. 인쇄할 때는 전부 나온다

// 학생별 상담기록. 한 학생의 상담일지를 시간순으로 모은 인수인계용 문서
// 회기마다 「2025 위(Wee) 클래스 및 센터 운영 가이드」 130쪽 서식 4의 칸을 쓴다. 상담영역은 나이스와 분류가 달라 나이스 상담구분을 그대로 적는다
function RecordExport() {
  const today = todayISO()
  const [student, setStudent] = useState<StudentListItem | null>(null)
  const [data, setData] = useState<RecordOut | null>(null)
  const [form, setForm] = useState<FormOut | null>(null)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")
  const [page, setPage] = useState(0) // 0부터. 학생을 바꾸면 처음으로
  const [choice, setChoice] = useState<Preset | Range>("all") // 버튼으로 고른 기간이나 직접 고른 날짜
  const range = typeof choice === "string" ? presetRange(choice, today) : choice // null이면 전체
  const [formulation, setFormulation] = useState(true)
  const notesTop = useRef<HTMLDivElement>(null)
  const rangeKey = range === null ? "" : `${range.start}|${range.end}`
  const rangeValid =
    range === null || (range.start !== "" && range.end !== "" && range.end >= range.start)

  useEffect(() => {
    getForm("record")
      .then(setForm)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."),
      )
  }, [])

  useEffect(() => {
    setPage(0)
    if (student === null) {
      setData(null)
      return
    }
    if (!rangeValid) {
      return // 날짜를 다 고를 때까지 앞의 기록을 그대로 둔다
    }
    const [start, end] = rangeKey === "" ? [undefined, undefined] : rangeKey.split("|")
    let stale = false
    setData(null)
    setError("")
    getRecord(student.id, start, end)
      .then((body) => {
        if (!stale) setData(body)
      })
      .catch((err) => {
        if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
    return () => {
      stale = true
    }
  }, [student, rangeKey, rangeValid])

  const fields = form?.spec.groups[0]?.fields.filter((field) => field.show) ?? []
  const rows = form === null ? [] : layoutRows(fields, form.sources)
  const count = pageCount(data?.notes.length ?? 0, NOTES_PAGE)
  const shown = Math.min(page, count - 1)
  const shownSpan = range ?? (data !== null ? wholeSpan(data.notes, today) : null)
  const pressed = (key: Preset) => {
    if (typeof choice === "string") return choice === key
    const preset = presetRange(key, today)
    return preset !== null && sameRange(choice, preset)
  }

  return (
    <>
      <StudentPick onPick={setStudent} />
      {student !== null && (
        <div className="export-period" role="group" aria-label="기간">
          {PRESETS.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className="chip"
              aria-pressed={pressed(key)}
              onClick={() => setChoice(key)}
            >
              {label}
            </button>
          ))}
          {shownSpan !== null && (
            <PeriodDates
              range={shownSpan}
              onRange={(next) => setChoice(next.start === "" && next.end === "" ? "all" : next)}
            />
          )}
        </div>
      )}
      {data?.cases.some((one) => one.formulation) && (
        <div className="export-options">
          <label>
            <input
              type="checkbox"
              checked={formulation}
              onChange={(e) => setFormulation(e.target.checked)}
            />{" "}
            사례개념화 포함
          </label>
        </div>
      )}
      {error && <p className="form-error">{error}</p>}
      {student !== null && (data === null || form === null) && !error && (
        <p className="muted">불러오는 중…</p>
      )}
      {data !== null && form !== null && (
        <>
          <div className="export-actions">
            <PrintButton title={form.spec.title} />
            <button
              type="button"
              className="line-button"
              aria-expanded={editing}
              onClick={() => setEditing(!editing)}
            >
              양식 수정
            </button>
            {!form.is_default && !editing && <span className="muted">수정된 양식</span>}
          </div>
          {editing && (
            <FormEditor form={form} onChange={setForm} onClose={() => setEditing(false)} />
          )}
          <div className="doc-sheet record-sheet">
            <DocTitle>
              <h4 className="sheet-title">{form.spec.title}</h4>
            </DocTitle>
            <table className="form-table doc-table">
              <RecordColumns />
              <tbody>
                <tr>
                  <th>학생명</th>
                  <td>{data.student.name}</td>
                  <th>학년/반</th>
                  <td>{seatText(data.student.display_code)}</td>
                </tr>
                <tr>
                  <th>성별</th>
                  <td>{data.student.gender ?? ""}</td>
                  <th>생년월일</th>
                  <td>{data.student.birth_date ?? ""}</td>
                </tr>
                <tr>
                  <th>담당</th>
                  <td colSpan={3}>{data.student.counselor_name ?? ""}</td>
                </tr>
                {data.start !== null && data.end !== null && (
                  <tr>
                    <th>기간</th>
                    <td colSpan={3}>
                      {data.start}~{data.end}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            {data.cases.map((one) => (
              <section key={one.id} className="record-case">
                <h5 className="doc-section">
                  상담 {one.case_no ?? ""}{" "}
                  <span className="muted">
                    ({STATUS_LABEL[one.status as CaseStatus] ?? one.status},{" "}
                    {one.opened_at.slice(0, 10)}
                    {one.closed_at ? ` ~ ${one.closed_at.slice(0, 10)}` : " ~"})
                  </span>
                </h5>
                {one.formulation && formulation && (
                  <table className="form-table doc-table">
                    <RecordColumns />
                    <tbody>
                      {FORMULATION_FIELDS.filter(
                        ([key]) => one.formulation?.[key as keyof Formulation],
                      ).map(([key, label]) => (
                        <tr key={key}>
                          <th>{label}</th>
                          <td colSpan={3} className="doc-text">
                            {one.formulation?.[key as keyof Formulation]}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {one.summary && (
                  <table className="form-table doc-table">
                    <RecordColumns />
                    <tbody>
                      <tr>
                        <th>종결 요약</th>
                        <td colSpan={3} className="doc-text">
                          {one.summary}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                )}
              </section>
            ))}
            {data.notes.length === 0 && <p className="muted">상담일지가 없습니다.</p>}
            <div ref={notesTop} tabIndex={-1} />
            {data.notes.map((note, index) => (
              <table
                key={note.id}
                className="form-table doc-table session-table"
                data-offpage={
                  index < shown * NOTES_PAGE || index >= (shown + 1) * NOTES_PAGE
                    ? "true"
                    : undefined
                }
              >
                <RecordColumns />
                <tbody>
                  <SessionRows note={note} rows={rows} />
                  {/* 맺음 부분만 다음 장으로 넘어가지 않게 마지막 일지의 표에 넣는다. 인쇄할 때만 보인다 */}
                  {index === data.notes.length - 1 && <DocEndRow span={4} />}
                </tbody>
              </table>
            ))}
            {/* 화면에서 보이는 맺음 부분. 일지가 없을 때만 인쇄된다 */}
            <div className={data.notes.length > 0 ? "doc-signs-screen" : undefined}>
              <DocSigns />
            </div>
          </div>
          <Pager page={shown} count={count} onPage={setPage} label="상담일지 쪽" top={notesTop} />
        </>
      )}
    </>
  )
}

export default RecordExport
