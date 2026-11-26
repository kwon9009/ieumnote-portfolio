import { useEffect, useRef, useState } from "react"

import DocSigns, { DocEndRow } from "./DocSigns"
import DocTitle from "./DocTitle"
import FormEditor from "./FormEditor"
import Pager from "./Pager"
import { PeriodDates, sameRange } from "./PeriodPicker"
import type { Range } from "./PeriodPicker"
import StudentPick from "./StudentPick"
import { ApiError, getForm, getRecord } from "../api"
import { clockText, schoolYearOf, schoolYearRange, seatText, todayISO } from "../format"
import { pageCount } from "../paging"
import { FORMULATION_FIELDS, STATUS_LABEL } from "../labels"
import type { CaseStatus, FormField, FormOut, FormSource, Formulation, RecordNote, RecordOut, StudentListItem } from "../types"

// 학생별 상담기록 (F9-b-③, 결정 76): 한 학생의 상담 · 사례개념화 · 일지 전부를 시간순으로 한 문서에 — 보관 · 인수인계용 인쇄(세로 A4).
// 회기마다 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.130 [서식 4] 상담 일지(예시)의 칸 배치(상담회기 · 상담일시 · 상담방법 · 상담대상 · 상담유형 · 상담영역 ·
// 상담주제 · 상담내용 · 향후계획). 학생명 · 학년/반 · 작성자는 서식마다 있는 칸이지만 한 문서라 학생은 머리에 한 번, 작성자는 회기마다.
// 서식 4의 '상담영역' 아홉 칸은 나이스 분류와 체계가 달라 바꿔 적지 않고 나이스 상담구분을 그대로 적는다(결정 75).
// 회기 표의 칸은 양식(F9-b-④, FormEditor)을 따른다 — 짧은 칸은 둘씩 한 줄, 긴 칸(주제 · 내용 · 계획 · 작성자)과 빈 칸은 한 줄을 다 쓴다
const WEEKDAY = "일월화수목금토"
const TEXT = new Set(["content", "next_plan"])

export function form4When(heldAt: string, minutes: number | null): string {
  const date = heldAt.slice(0, 10)
  const d = new Date(Number(date.slice(0, 4)), Number(date.slice(5, 7)) - 1, Number(date.slice(8, 10)), Number(heldAt.slice(11, 13)), Number(heldAt.slice(14, 16)))
  const start = `${date.slice(0, 4)}년 ${date.slice(5, 7)}월 ${date.slice(8, 10)}일(${WEEKDAY[d.getDay()]}) ${clockText(heldAt)}`
  if (minutes === null) return start
  const end = new Date(d.getTime() + minutes * 60_000)
  return `${start}~${String(end.getHours()).padStart(2, "0")}:${String(end.getMinutes()).padStart(2, "0")}`
}

// 표의 세로선 자리 (F22-j): 이름 칸, 짧은 값, 이름 칸, 긴 값(상담일시). 표마다 같은 폭이라 세로선이 위아래로 이어진다.
// 폭은 index.css의 .record-col-label과 .record-col-short가 정한다. 케이스와 검사 결과의 인쇄용 서류도 같은 자리를 쓴다
export function RecordColumns() {
  return (
    <colgroup>
      <col className="record-col-label" /><col className="record-col-short" /><col className="record-col-label" /><col />
    </colgroup>
  )
}

function sessionLabel(note: RecordNote): string {
  if (note.session_no !== null) return `${note.session_no}회기`
  if (note.pre_intake) return "접수 전 기록"
  return note.target === "본인" ? "-" : `${note.target} 상담`
}

// 자료 키 → 회기의 값. 직접 적는 빈 칸은 비워 둔다(손으로 적는다)
function cellOf(note: RecordNote, source: string | null): string {
  switch (source) {
    case "session_no": return sessionLabel(note)
    case "held_at": return form4When(note.held_at, note.minutes)
    case "method": return note.method
    case "target": return note.target
    case "group": return note.group ?? "-"
    case "neis_type": return note.neis_type ?? ""
    case "topic": return note.topic ?? ""
    case "content": return note.content
    case "next_plan": return note.next_plan ?? ""
    case "author": return note.author ?? ""
    case "minutes": return note.minutes === null ? "" : String(note.minutes)
    default: return ""
  }
}

// 회기 표의 줄 나누기: 짧은 칸은 둘씩, 긴 칸과 빈 칸은 혼자 한 줄
export function layoutRows(fields: FormField[], sources: Record<string, FormSource>): FormField[][] {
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

// 회기 하나의 줄들 (F22-j): 학생별 상담기록과 케이스 화면의 인쇄용 서류(CaseSheet)가 같이 쓴다. 칸의 이름과 순서는 양식(서식 4의 칸)을 따른다
export function SessionRows({ note, rows }: { note: RecordNote; rows: FormField[][] }) {
  return (
    <>
      {rows.map((line, r) => (
        <tr key={r}>
          {line.length === 2 ? (
            <>
              <th>{line[0].label}</th><td>{cellOf(note, line[0].source)}</td>
              <th>{line[1].label}</th><td>{cellOf(note, line[1].source)}</td>
            </>
          ) : (
            <>
              <th>{line[0].label}</th>
              <td colSpan={3} className={line[0].source !== null && TEXT.has(line[0].source) ? "doc-text" : undefined}>{cellOf(note, line[0].source)}</td>
            </>
          )}
        </tr>
      ))}
    </>
  )
}

// 기록에 실을 기간 (F22-j, 요구 사항 2026-11-15: 날짜별로 필요한 부분만 인쇄): 버튼(전체, 이번 학년도, 지난 학년도)과 그 옆에 늘 보이는 날짜 칸 (F24-a, 결정 138: '직접' 버튼만 없앴다).
// 전체(처음 값)일 때는 서류에 기간 줄이 없고 날짜 칸에는 첫 일지의 날짜와 오늘을 적어 둔다. 날짜를 손으로 고치면 그 기간만 싣고, 두 칸을 모두 비우면 다시 전체다
type Preset = "all" | "this" | "last"
const PRESETS: [Preset, string][] = [["all", "전체"], ["this", "이번 학년도"], ["last", "지난 학년도"]]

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

const NOTES_PAGE = 10 // 화면 한 쪽의 일지 수 (F20-c). 일지는 전부 그려 두고 다른 쪽은 숨긴다(data-offpage) — 인쇄는 문서 전체

function RecordExport() {
  const today = todayISO()
  const [student, setStudent] = useState<StudentListItem | null>(null)
  const [data, setData] = useState<RecordOut | null>(null)
  const [form, setForm] = useState<FormOut | null>(null)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")
  const [page, setPage] = useState(0) // 일지의 지금 쪽 (0부터). 학생을 바꾸면 첫 쪽으로
  const [choice, setChoice] = useState<Preset | Range>("all") // 버튼으로 고른 기간이거나 손으로 고친 날짜. 처음은 전체
  const range = typeof choice === "string" ? presetRange(choice, today) : choice // null이면 전체
  const [formulation, setFormulation] = useState(true) // '사례개념화 포함' (F22-j, 결정 2026-11-15: 다른 상담 도구의 비전자문서처럼 체크로 고른다)
  const notesTop = useRef<HTMLDivElement>(null)
  const rangeKey = range === null ? "" : `${range.start}|${range.end}`
  const rangeValid = range === null || (range.start !== "" && range.end !== "" && range.end >= range.start)

  useEffect(() => {
    getForm("record").then(setForm).catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [])

  useEffect(() => {
    setPage(0)
    if (student === null) {
      setData(null)
      return
    }
    if (!rangeValid) {
      return // 직접 고르는 날짜를 다 적을 때까지는 앞의 기록을 그대로 둔다
    }
    const [start, end] = rangeKey === "" ? [undefined, undefined] : rangeKey.split("|")
    let stale = false
    setData(null)
    setError("")
    getRecord(student.id, start, end)
      .then((body) => { if (!stale) setData(body) })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [student, rangeKey, rangeValid])

  const fields = form?.spec.groups[0]?.fields.filter((field) => field.show) ?? []
  const rows = form === null ? [] : layoutRows(fields, form.sources)
  const count = pageCount(data?.notes.length ?? 0, NOTES_PAGE)
  const shown = Math.min(page, count - 1)
  // 날짜 칸에 적을 기간: 고른 것이 있으면 그것, 없으면 받아 온 전체 기록의 기간(받기 전에는 칸을 그리지 않는다)
  const shownSpan = range ?? (data !== null ? wholeSpan(data.notes, today) : null)
  const pressed = (key: Preset) => {
    if (typeof choice === "string") return choice === key
    const preset = presetRange(key, today)
    return preset !== null && sameRange(choice, preset)
  }

  return (
    <>
      <h3>학생별 상담기록</h3>
      <StudentPick onPick={setStudent} />
      {student !== null && (
        <div className="export-period" role="group" aria-label="기간">
          {PRESETS.map(([key, label]) => (
            <button key={key} type="button" className="chip" aria-pressed={pressed(key)} onClick={() => setChoice(key)}>{label}</button>
          ))}
          {shownSpan !== null && <PeriodDates range={shownSpan} onRange={(next) => setChoice(next.start === "" && next.end === "" ? "all" : next)} />}
        </div>
      )}
      {data?.cases.some((one) => one.formulation) && (
        <div className="export-options">
          <label><input type="checkbox" checked={formulation} onChange={(e) => setFormulation(e.target.checked)} /> 사례개념화 포함</label>
        </div>
      )}
      {error && <p className="form-error">{error}</p>}
      {student !== null && (data === null || form === null) && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && form !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
            <button type="button" className="line-button" aria-expanded={editing} onClick={() => setEditing(!editing)}>양식 수정</button>
            {!form.is_default && !editing && <span className="muted">수정된 양식</span>}
          </div>
          {editing && <FormEditor form={form} onChange={setForm} onClose={() => setEditing(false)} />}
          <div className="doc-sheet record-sheet">
            <DocTitle><h4 className="sheet-title">{form.spec.title}</h4></DocTitle>
            <table className="form-table doc-table">
              <RecordColumns />
              <tbody>
                {/* 학년/반은 케이스 서류, 검사지와 같은 꼴로 번호까지 적는다 (F22-j). 밖에 내는 확인서는 공식 예시대로 학년과 반만 적는다 */}
                <tr><th>학생명</th><td>{data.student.name}</td><th>학년/반</th><td>{seatText(data.student.display_code)}</td></tr>
                <tr><th>성별</th><td>{data.student.gender ?? ""}</td><th>생년월일</th><td>{data.student.birth_date ?? ""}</td></tr>
                {/* 인쇄한 날짜는 맨 아래의 맺음 부분에 적는다. 그래서 출력일 칸을 두지 않는다 */}
                <tr><th>담당</th><td colSpan={3}>{data.student.counselor_name ?? ""}</td></tr>
                {data.start !== null && data.end !== null && <tr><th>기간</th><td colSpan={3}>{data.start}~{data.end}</td></tr>}
              </tbody>
            </table>
            {data.cases.map((one) => (
              <section key={one.id} className="record-case">
                <h5 className="doc-section">
                  상담 {one.case_no ?? ""} <span className="muted">({STATUS_LABEL[one.status as CaseStatus] ?? one.status}, {one.opened_at.slice(0, 10)}{one.closed_at ? ` ~ ${one.closed_at.slice(0, 10)}` : " ~"})</span>
                </h5>
                {one.formulation && formulation && (
                  <table className="form-table doc-table">
                    <RecordColumns />
                    <tbody>
                      {FORMULATION_FIELDS.filter(([key]) => one.formulation?.[key as keyof Formulation]).map(([key, label]) => (
                        <tr key={key}><th>{label}</th><td colSpan={3} className="doc-text">{one.formulation?.[key as keyof Formulation]}</td></tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {one.summary && (
                  <table className="form-table doc-table"><RecordColumns /><tbody><tr><th>종결 요약</th><td colSpan={3} className="doc-text">{one.summary}</td></tr></tbody></table>
                )}
              </section>
            ))}
            {data.notes.length === 0 && <p className="muted">상담일지가 없습니다.</p>}
            <div ref={notesTop} tabIndex={-1} />  {/* 쪽을 넘기면 일지의 처음으로 올린다(Pager의 top) */}
            {data.notes.map((note, index) => (
              <table key={note.id} className="form-table doc-table session-table" data-offpage={index < shown * NOTES_PAGE || index >= (shown + 1) * NOTES_PAGE ? "true" : undefined}>
                <RecordColumns />
                <tbody>
                  <SessionRows note={note} rows={rows} />
                  {/* 종이의 맺음 부분: 마지막 일지의 표에 마지막 줄로 둔다(맺음 부분만 다음 장에 홀로 남지 않게). 화면에서는 숨긴다 */}
                  {index === data.notes.length - 1 && <DocEndRow span={4} />}
                </tbody>
              </table>
            ))}
            {/* 화면의 맺음 부분: 미리보기의 맨 아래에 늘 보인다(마지막 일지가 다른 쪽에 있어도). 종이에는 일지가 없을 때만 이것이 찍힌다 */}
            <div className={data.notes.length > 0 ? "doc-signs-screen" : undefined}><DocSigns /></div>
          </div>
          <Pager page={shown} count={count} onPage={setPage} label="상담일지 쪽" top={notesTop} />
        </>
      )}
    </>
  )
}

export default RecordExport
