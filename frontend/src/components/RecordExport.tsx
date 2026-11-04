import { useCallback, useEffect, useState } from "react"

import StudentPick from "./StudentPick"
import { ApiError, getRecord } from "../api"
import { clockText, todayISO } from "../format"
import { FORMULATION_FIELDS, STATUS_LABEL } from "../labels"
import type { CaseStatus, Formulation, RecordNote, RecordOut, StudentListItem } from "../types"

// 학생별 상담기록 (F9-b-③, 결정 76): 한 학생의 상담 · 사례개념화 · 일지 전부를 시간순으로 한 문서에 — 보관 · 인수인계용 인쇄(세로 A4).
// 회기마다 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.130 [서식 4] 상담 일지(예시)의 칸 배치(상담회기 · 상담일시 · 상담방법 · 상담대상 · 상담유형 · 상담영역 ·
// 상담주제 · 상담내용 · 향후계획). 학생명 · 학년/반 · 작성자는 서식마다 있는 칸이지만 한 문서라 학생은 머리에 한 번, 작성자는 회기마다.
// 서식 4의 '상담영역' 아홉 칸은 나이스 분류와 체계가 달라 바꿔 적지 않고 나이스 상담구분을 그대로 적는다(결정 75)
const WEEKDAY = "일월화수목금토"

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
  return note.target === "본인" ? "—" : `${note.target} 상담`
}

function RecordExport() {
  const today = todayISO()
  const [student, setStudent] = useState<StudentListItem | null>(null)
  const [data, setData] = useState<RecordOut | null>(null)
  const [error, setError] = useState("")
  const onPick = useCallback((one: StudentListItem | null) => setStudent(one), [])

  useEffect(() => {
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

  return (
    <>
      <h3>학생별 상담기록</h3>
      <StudentPick onPick={onPick} />
      {error && <p className="form-error">{error}</p>}
      {student !== null && data === null && !error && <p className="muted">불러오는 중…</p>}
      {data !== null && (
        <>
          <div className="export-actions">
            <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
            <span className="muted">상담 {data.cases.length}건, 일지 {data.notes.length}건</span>
          </div>
          <div className="doc-sheet record-sheet">
            <h4 className="sheet-title">학생 상담 기록</h4>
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
            {data.notes.map((note) => (
              <table key={note.id} className="form-table doc-table session-table">
                <tbody>
                  <tr><th>상담회기</th><td>{sessionLabel(note)}</td><th>상담일시</th><td>{form4When(note.held_at, note.minutes)}</td></tr>
                  <tr><th>상담방법</th><td>{note.method}</td><th>상담대상</th><td>{note.target}</td></tr>
                  <tr><th>상담유형</th><td>{note.group ?? "—"}</td><th>상담영역 <span className="muted">(나이스 상담구분)</span></th><td>{note.neis_type ?? ""}</td></tr>
                  <tr><th>상담주제</th><td colSpan={3}>{note.topic ?? ""}</td></tr>
                  <tr><th>상담내용</th><td colSpan={3} className="doc-text">{note.content}</td></tr>
                  <tr><th>향후계획</th><td colSpan={3} className="doc-text">{note.next_plan ?? ""}</td></tr>
                  <tr><th>작성자</th><td colSpan={3}>{note.author ?? ""}</td></tr>
                </tbody>
              </table>
            ))}
          </div>
        </>
      )}
    </>
  )
}

export default RecordExport
