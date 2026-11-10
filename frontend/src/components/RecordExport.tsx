import { useCallback, useEffect, useRef, useState } from "react"

import FormEditor from "./FormEditor"
import Pager from "./Pager"
import StudentPick from "./StudentPick"
import { ApiError, getForm, getRecord } from "../api"
import { clockText, todayISO } from "../format"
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

const NOTES_PAGE = 10 // 화면 한 쪽의 일지 수 (F20-c). 일지는 전부 그려 두고 다른 쪽은 숨긴다(data-offpage) — 인쇄는 문서 전체

function RecordExport() {
  const today = todayISO()
  const [student, setStudent] = useState<StudentListItem | null>(null)
  const [data, setData] = useState<RecordOut | null>(null)
  const [form, setForm] = useState<FormOut | null>(null)
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")
  const [page, setPage] = useState(0) // 일지의 지금 쪽 (0부터). 학생을 바꾸면 첫 쪽으로
  const notesTop = useRef<HTMLDivElement>(null)
  const onPick = useCallback((one: StudentListItem | null) => setStudent(one), [])

  useEffect(() => {
    getForm("record").then(setForm).catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [])

  useEffect(() => {
    setPage(0)
    if (student === null) {
      setData(null)
      return
    }
    let stale = false
    setData(null)
    setError("")
    getRecord(student.id)
      .then((body) => { if (!stale) setData(body) })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [student])

  const fields = form?.spec.groups[0]?.fields.filter((field) => field.show) ?? []
  const rows = form === null ? [] : layoutRows(fields, form.sources)
  const count = pageCount(data?.notes.length ?? 0, NOTES_PAGE)
  const shown = Math.min(page, count - 1)

  return (
    <>
      <h3>학생별 상담기록</h3>
      <StudentPick onPick={onPick} />
      {error && <p className="form-error">{error}</p>}
      {student !== null && (data === null || form === null) && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && form !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
            <button type="button" className="line-button" aria-expanded={editing} onClick={() => setEditing(!editing)}>양식 수정</button>
            <span className="muted">상담 {data.cases.length}건, 일지 {data.notes.length}건</span>
            {!form.is_default && !editing && <span className="muted">수정된 양식</span>}
          </div>
          {editing && <FormEditor form={form} onChange={setForm} onClose={() => setEditing(false)} />}
          <div className="doc-sheet record-sheet">
            <h4 className="sheet-title">{form.spec.title}</h4>
            <table className="form-table doc-table">
              <tbody>
                <tr><th>학생명</th><td>{data.student.name}</td><th>학년/반</th><td>{data.student.seat}</td></tr>
                <tr><th>성별</th><td>{data.student.gender ?? ""}</td><th>생년월일</th><td>{data.student.birth_date ?? ""}</td></tr>
                <tr><th>담당</th><td>{data.student.counselor_name ?? ""}</td><th>출력일</th><td>{today}</td></tr>
              </tbody>
            </table>
            {data.cases.map((one) => (
              <section key={one.id} className="record-case">
                <h5 className="doc-section">
                  상담 {one.case_no ?? ""} <span className="muted">({STATUS_LABEL[one.status as CaseStatus] ?? one.status}, {one.opened_at.slice(0, 10)}{one.closed_at ? ` ~ ${one.closed_at.slice(0, 10)}` : " ~"})</span>
                </h5>
                {one.formulation && (
                  <table className="form-table doc-table">
                    <tbody>
                      {FORMULATION_FIELDS.filter(([key]) => one.formulation?.[key as keyof Formulation]).map(([key, label]) => (
                        <tr key={key}><th>{label}</th><td className="doc-text">{one.formulation?.[key as keyof Formulation]}</td></tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {one.summary && (
                  <table className="form-table doc-table"><tbody><tr><th>종결 요약</th><td className="doc-text">{one.summary}</td></tr></tbody></table>
                )}
              </section>
            ))}
            {data.notes.length === 0 && <p className="muted">상담일지가 없습니다.</p>}
            <div ref={notesTop} tabIndex={-1} />  {/* 쪽을 넘기면 일지의 처음으로 올린다(Pager의 top) */}
            {data.notes.map((note, index) => (
              <table key={note.id} className="form-table doc-table session-table" data-offpage={index < shown * NOTES_PAGE || index >= (shown + 1) * NOTES_PAGE ? "true" : undefined}>
                <tbody>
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
                </tbody>
              </table>
            ))}
          </div>
          <Pager page={shown} count={count} onPage={setPage} label="상담일지 쪽" top={notesTop} />
        </>
      )}
    </>
  )
}

export default RecordExport
