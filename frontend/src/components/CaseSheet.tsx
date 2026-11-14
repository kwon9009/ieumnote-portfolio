import { todayISO } from "../format"
import { CONCERN_CHOICE_LABEL, FORMULATION_FIELDS, NOTE_HEAD_LABEL, NOTE_KIND_LABEL, NOTE_METHOD_LABEL, RISK_LABEL, SCHEDULE_KIND_LABEL, STATUS_LABEL, concernChoice } from "../labels"
import type { CaseDetail, NoteOut, ScheduleItemOut, StudentBrief } from "../types"
import { form4When } from "./RecordExport"

// 인쇄할 때만 나오는 서류 (F22-h, 요구 사항 2026-11-14): 케이스 화면과 케이스 없는 학생 화면을 인쇄하면 화면 대신 이 양식이 찍힌다.
// 전에는 화면을 그대로 찍어서 선과 칸이 없었고, 어디까지가 어느 항목인지 가려 읽기 어려웠다.
// 모양은 두 문서를 따랐다. 행정업무의 운영 및 혁신에 관한 규정 시행규칙 별표 4(서식의 설계 기준): 제목은 가운데, 비슷한 항목은 표 하나로 묶고,
// 항목 이름 칸은 가운데, 칸의 세로선은 표마다 같은 자리. 교육부 Wee 가이드 [서식 4] 상담 일지(예시): 회기마다 표 하나, 옅은 바탕의 이름 칸과 값 칸이 나란히.
// 칸의 이름은 학생 정보 창과 상담일지 창에 있는 말 그대로다. 상담 일시는 학생별 상담기록과 같은 꼴(연도와 요일, 끝나는 시각까지)로 적는다.
// 화면의 목록은 열 건씩 페이지로 나뉘지만 여기에는 상담일지를 전부 싣는다(결정 2026-11-13).
// 검사 이력의 표는 그 자료를 가진 RunTable이 같은 모양으로 그린다(RunHistory.tsx). 모양(선, 바탕, 폭)은 index.css 맨 끝의 인쇄 블록에 있다
const SHEET_TITLE = "상담 및 검사 기록"

// 표의 세로선 자리: 이름 칸, 값 칸, 이름 칸, 값 칸. 표마다 같은 폭이라 세로선이 위아래로 이어진다.
// 검사 결과의 서류(RunResultPage의 ResultSheet)도 같은 자리를 쓴다
export function Columns() {
  return (
    <colgroup>
      <col className="case-sheet-label" /><col className="case-sheet-value" /><col className="case-sheet-label2" /><col />
    </colgroup>
  )
}

// 일지의 회기 칸: 학생 회기는 'N회기', 접수 전 기록과 그 밖(보호자, 교사, 기타)은 화면의 일지 제목과 같은 말.
// 케이스 없는 학생의 기록은 회기가 없으니 칸의 이름이 '관계'이고, 화면처럼 누구와 한 것인지만 적는다
function noteLabel(note: NoteOut, session: number | null, inCase: boolean): string {
  if (!inCase) {
    return NOTE_KIND_LABEL[note.kind]
  }
  if (session !== null) {
    return `${session}회기`
  }
  return note.pre_intake ? `접수 전 기록(${NOTE_KIND_LABEL[note.kind]})` : NOTE_HEAD_LABEL[note.kind]
}

function CaseSheet({ student, detail, upcoming, notes, sessions }: {
  student: StudentBrief
  detail?: CaseDetail // 케이스 화면이면 그 케이스. 케이스 없는 학생 화면에서는 주지 않는다
  upcoming?: ScheduleItemOut[] | null // 다음 일정(가까운 순). 아직 못 받았으면 null
  notes: NoteOut[] // 최근 것부터, 전부
  sessions?: NoteOut[] // 회기로 세는 일지(최근 것부터). 케이스 없는 학생의 기록은 회기가 아니다
}) {
  const closed = detail?.status === "closed"
  const filled = FORMULATION_FIELDS.filter(([key]) => (detail?.formulation?.[key] ?? "").trim() !== "")
  const sessionOf = (note: NoteOut) => (sessions?.includes(note) ? sessions.length - sessions.indexOf(note) : null)
  const concern = CONCERN_CHOICE_LABEL[concernChoice(student)]
  const consent = student.consent_at?.slice(0, 10) ?? (student.under_14 ? "보호자 동의 확인 전" : "확인 전")

  return (
    <div className="case-sheet">
      <h2 className="case-sheet-title">{SHEET_TITLE}</h2>
      <table className="form-table case-sheet-table">
        <Columns />
        <tbody>
          <tr><th>이름</th><td>{student.name}</td><th>학년-반-번호</th><td>{student.display_code}</td></tr>
          {detail ? (
            <>
              <tr>
                <th>상담 기간</th><td>{detail.opened_at.slice(0, 10)}~{detail.closed_at?.slice(0, 10) ?? ""} ({STATUS_LABEL[detail.status]})</td>
                <th>상담번호</th><td>{detail.case_no ?? ""}</td>
              </tr>
              <tr><th>정서행동특성검사</th><td>{concern}</td><th>위험도</th><td>{RISK_LABEL[detail.risk_level]}</td></tr>
              <tr><th>상담 동의</th><td>{consent}</td><th>출력일</th><td>{todayISO()}</td></tr>
            </>
          ) : (
            <>
              <tr><th>정서행동특성검사</th><td>{concern}</td><th>출력일</th><td>{todayISO()}</td></tr>
              <tr><th>상담 동의</th><td colSpan={3}>{consent}</td></tr>
            </>
          )}
          {detail && !closed && upcoming && (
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

      {filled.length > 0 && (
        <>
          <h3 className="case-sheet-bar">사례개념화</h3>
          <table className="form-table case-sheet-table">
            <Columns />
            <tbody>
              {filled.map(([key, label]) => <tr key={key}><th>{label}</th><td colSpan={3} className="doc-text">{detail?.formulation?.[key]}</td></tr>)}
            </tbody>
          </table>
        </>
      )}

      <h3 className="case-sheet-bar">상담일지</h3>
      {notes.length === 0 && <p className="case-sheet-empty">상담일지가 없습니다.</p>}
      {notes.map((note) => (
        <table key={note.id} className="form-table case-sheet-table case-sheet-entry">
          <Columns />
          <tbody>
            <tr><th>상담 일시</th><td>{form4When(note.held_at, note.minutes)}</td><th>{detail ? "회기" : "관계"}</th><td>{noteLabel(note, sessionOf(note), detail !== undefined)}</td></tr>
            <tr>
              <th>방법</th><td>{NOTE_METHOD_LABEL[note.method]}</td>
              <th>상담구분</th><td>{note.kind === "other" ? "나이스에 올리지 않음" : note.neis_type ?? ""}</td>
            </tr>
            <tr><th>상세 일지</th><td colSpan={3} className="doc-text">{note.content}</td></tr>
            {note.next_plan && <tr><th>다음 계획</th><td colSpan={3} className="doc-text">{note.next_plan}</td></tr>}
            {note.neis_line && <tr><th>나이스용 간결 일지</th><td colSpan={3}>{note.neis_line}</td></tr>}
          </tbody>
        </table>
      ))}
    </div>
  )
}

export default CaseSheet
