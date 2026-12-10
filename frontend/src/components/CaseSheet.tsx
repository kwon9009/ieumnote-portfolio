import { useEffect, useState } from "react"

import DocTitle from "./DocTitle"
import { RecordColumns, SessionRows, form4When, layoutRows } from "./RecordExport"
import { getForm, getNeisTypes } from "../api"
import { inSpan, seatText } from "../format"
import { CASE_SHEET_TITLE, CONCERN_CHOICE_LABEL, FORM4_METHOD, FORM4_TARGET, FORMULATION_FIELDS, RISK_LABEL, SCHEDULE_KIND_LABEL, STATUS_LABEL, autoLine, concernChoice } from "../labels"
import type { CaseDetail, FormField, FormOut, NeisTypes, NoteOut, PrintSpan, RecordNote, ScheduleItemOut, StudentBrief } from "../types"

// 인쇄할 때만 나오는 서류 (F22-h, F22-j): 케이스 화면과 케이스 없는 학생 화면을 인쇄하면 화면 대신 이 양식이 찍힌다.
// 상담일지의 칸은 학생별 상담기록과 같다(F22-j, 요구 사항 2026-11-15: 칸의 이름과 자리도 공식 양식으로).
// 교육부 「위(Wee) 클래스 및 센터 운영 가이드」(2025) 130쪽 [서식 4] 상담 일지(예시)의 칸이다: 상담회기, 상담일시, 상담방법, 상담대상, 상담유형, 상담영역, 상담주제, 상담내용, 향후계획.
// 칸의 이름과 순서는 학교가 고친 양식(실적 내보내기의 '양식 수정')을 따른다. 양식을 아직 못 받았으면 서식 4의 순서를 쓴다.
// 화면의 목록은 열 건씩 페이지로 나뉘지만 여기에는 상담일지를 전부 싣는다. 인쇄 창에서 기간을 고르면 그 기간의 일지만 싣는다.
// 종이에는 시간순으로 싣는다(화면의 목록은 최근 것부터다). 학생별 상담기록과 같은 순서이고, 교육부 가이드의 대장 예시(서식 3)와 다른 상담 도구의 일지 목록도 시간순이다.
// 검사 이력의 표와 맨 아래의 맺음 부분(날짜, 상담사의 서명 줄, 학교장의 줄)은 RunTable이 그린다(RunHistory.tsx). 모양(제목 상자, 선, 바탕, 폭)은 index.css에 있다.
// 인쇄한 날짜는 맺음 부분에 적는다. 그래서 맨 위 표에 출력일 칸을 두지 않는다
const SHEET_TITLE = CASE_SHEET_TITLE

const pair = (source: string, label: string): FormField => ({ source, label, show: true, over: null })
const FORM4_ROWS: FormField[][] = [
  [pair("session_no", "상담회기"), pair("held_at", "상담일시")],
  [pair("method", "상담방법"), pair("target", "상담대상")],
  [pair("group", "상담유형"), pair("neis_type", "상담영역")],
  [pair("topic", "상담주제")],
  [pair("content", "상담내용")],
  [pair("next_plan", "향후계획")],
]

function CaseSheet({ student, detail, upcoming, notes, sessions, span, formulation = true }: {
  student: StudentBrief
  detail?: CaseDetail // 케이스 화면이면 그 케이스. 케이스 없는 학생 화면에서는 주지 않는다
  upcoming?: ScheduleItemOut[] | null // 다음 일정(가까운 순). 아직 못 받았으면 null
  notes: NoteOut[] // 최근 것부터, 전부
  sessions?: NoteOut[] // 회기로 세는 일지(최근 것부터). 케이스 없는 학생의 기록은 회기가 아니다
  span?: PrintSpan // 인쇄 창에서 고른 기간. 없으면 전부
  formulation?: boolean // 사례개념화를 싣는가. 인쇄 창의 '사례개념화 포함'이 정한다
}) {
  const [form, setForm] = useState<FormOut | null>(null) // 학생별 상담기록의 양식
  const [neis, setNeis] = useState<NeisTypes | null>(null) // '누구와'마다의 나이스 중분류(상담유형)

  useEffect(() => {
    getForm("record").then(setForm).catch(() => undefined)
    getNeisTypes().then(setNeis).catch(() => undefined)
  }, [])

  const closed = detail?.status === "closed"
  const filled = FORMULATION_FIELDS.filter(([key]) => (detail?.formulation?.[key] ?? "").trim() !== "")
  const concern = CONCERN_CHOICE_LABEL[concernChoice(student)]
  const consent = student.consent_at?.slice(0, 10) ?? (student.under_14 ? "보호자 동의 확인 전" : "확인 전")
  // 작성자 칸은 싣지 않는다: 이 화면의 일지에는 작성자가 오지 않고, 맨 아래 서명 줄에 상담사의 이름이 있다
  const rows = form === null ? FORM4_ROWS : layoutRows(form.spec.groups[0]?.fields.filter((field) => field.show && field.source !== "author") ?? [], form.sources)
  const shown = notes.filter((note) => inSpan(note.held_at.slice(0, 10), span)).sort((a, b) => a.held_at.localeCompare(b.held_at) || a.id - b.id)

  // 화면의 일지를 서식 4의 칸 값으로: 서버가 학생별 상담기록에 적는 값과 같은 셈이다
  function form4(note: NoteOut): RecordNote {
    const group = neis?.kinds[note.kind]?.group ?? null
    return {
      id: note.id, case_id: note.case_id ?? null, held_at: note.held_at, minutes: note.minutes, kind: note.kind,
      session_no: sessions?.includes(note) ? sessions.length - sessions.indexOf(note) : null,
      target: FORM4_TARGET[note.kind], method: FORM4_METHOD[note.method], group, neis_type: note.neis_type,
      topic: note.neis_line ?? (group !== null && note.neis_type !== null ? autoLine(group, note.neis_type) : null),
      content: note.content, next_plan: note.next_plan, pre_intake: note.pre_intake || detail === undefined, author: null,
    }
  }

  return (
    <div className="case-sheet">
      <DocTitle><h2 className="case-sheet-title">{SHEET_TITLE}</h2></DocTitle>
      <table className="form-table case-sheet-table">
        <RecordColumns />
        <tbody>
          <tr><th>학생명</th><td>{student.name}</td><th>학년/반</th><td>{seatText(student.display_code)}</td></tr>
          {detail ? (
            <>
              <tr>
                <th>상담번호</th><td>{detail.case_no ?? ""}</td>
                <th>상담 기간</th><td>{detail.opened_at.slice(0, 10)}~{detail.closed_at?.slice(0, 10) ?? ""} ({STATUS_LABEL[detail.status]})</td>
              </tr>
              <tr><th>위험도</th><td>{RISK_LABEL[detail.risk_level]}</td><th>정서행동특성검사</th><td>{concern}</td></tr>
              <tr><th>상담 동의</th><td colSpan={3}>{consent}</td></tr>
            </>
          ) : (
            <tr><th>정서행동특성검사</th><td>{concern}</td><th>상담 동의</th><td>{consent}</td></tr>
          )}
          {span && <tr><th>인쇄한 기간</th><td colSpan={3}>{span.start}~{span.end}</td></tr>}
          {detail && !closed && upcoming && !span && (
            <tr>
              <th>다음 일정</th>
              <td colSpan={3}>
                {upcoming.length === 0 && "없음"}
                {upcoming.map((item) => (
                  <span key={item.id} className="doc-session">
                    {form4When(item.starts_at, null)} {SCHEDULE_KIND_LABEL[item.kind] ?? item.kind}
                    {item.assessment_name && `, ${item.assessment_name}`}
                    {item.note && `, ${item.note}`}
                  </span>
                ))}
              </td>
            </tr>
          )}
          {detail?.summary && <tr><th>{closed ? "종결 요약" : "요약"}</th><td colSpan={3} className="doc-text">{detail.summary}</td></tr>}
        </tbody>
      </table>

      {filled.length > 0 && formulation && (
        <>
          <h3 className="case-sheet-bar">사례개념화</h3>
          <table className="form-table case-sheet-table">
            <RecordColumns />
            <tbody>
              {filled.map(([key, label]) => <tr key={key}><th>{label}</th><td colSpan={3} className="doc-text">{detail?.formulation?.[key]}</td></tr>)}
            </tbody>
          </table>
        </>
      )}

      <h3 className="case-sheet-bar">상담일지</h3>
      {shown.length === 0 && <p className="case-sheet-empty">{span ? "이 기간에 상담일지가 없습니다." : "상담일지가 없습니다."}</p>}
      {shown.map((note) => (
        <table key={note.id} className="form-table case-sheet-table case-sheet-entry">
          <RecordColumns />
          <tbody>
            <SessionRows note={form4(note)} rows={rows} />
          </tbody>
        </table>
      ))}
    </div>
  )
}

export default CaseSheet
