import DocTitle from "./DocTitle"
import { dateWords } from "../format"
import type { InterviewSheetData } from "../types"

// 면담 기록지 (F23-b, 결정 121): 상담사가 종이로 뽑아 학생에게 묻고 손으로 적는 양식. 지금은 P4 Screener 하나다.
// 검사 시작 화면이 숨겨 두고 인쇄 창에서만 찍는다(그림검사 기록지와 같은 자리, 새 탭을 열지 않는다). 적은 것은 '응답 입력 시작'의 면담 입력 화면에 그대로 옮긴다.
// 차례와 내용은 원판 양식(Dube 등 2010의 Figure 1) 그대로다: 번호 없이 먼저 묻는 질문, 네 가지 질문, 위험 구분 표.
// 원판이 회색 바탕으로 찍은 응답(위험 응답)을 여기서도 회색 바탕으로 찍는다. 그래서 이 기록지의 이름 칸에는 다른 서류의 옅은 바탕을 두지 않는다(회색은 위험 응답 하나만 뜻한다).
// 원판의 화살표와 적는 칸([How?], [What?])은 그 응답 옆의 괄호와 밑줄로 옮겼다. 표시하는 칸은 다른 기록지처럼 mm로 그린 네모 칸이다.
// 서명 줄은 두지 않는다(요구 사항 2026-11-15: 검사지와 검사 기록지에는 넣지 않는다).
export type InterviewWho = { name: string; seat: string; date: string }

// 보기 하나: 표시하는 네모 칸과 이름. 위험 응답이면 회색 바탕이다. 덧붙여 적는 말이 있는 보기는 그 옆에 물음과 밑줄을 둔다
function Choice({ label, risk, followup }: { label: string; risk: boolean; followup: string | null }) {
  return (
    <span className="interview-sheet-choice">
      <span className="interview-sheet-option" data-risk={risk ? "true" : undefined}><span className="form-box" />{label}</span>
      {followup !== null && <span className="interview-sheet-followup">({followup} <span className="form-blank" />)</span>}
    </span>
  )
}

function InterviewSheet({ sheet, who }: {
  sheet: InterviewSheetData
  who: InterviewWho | null // 고른 학생과 실시일. 없으면 빈 양식(미리 뽑아 둘 수 있다)
}) {
  return (
    <section className="interview-sheet">
      <DocTitle><h2>{sheet.title}</h2></DocTitle>
      <table className="form-table interview-sheet-meta">
        <tbody>
          <tr>
            <th>학생</th><td>{who !== null && `${who.name} ${who.seat}`}</td>
            <th>실시일</th>
            <td>
              {who !== null && who.date !== "" ? dateWords(who.date) : (   // 실시일 칸을 비워 둔 채 뽑으면 손으로 적는 빈칸이다
                <><span className="form-blank" style={{ width: "12mm" }} />년 <span className="form-blank" style={{ width: "8mm" }} />월 <span className="form-blank" style={{ width: "8mm" }} />일</>
              )}
            </td>
          </tr>
        </tbody>
      </table>
      <table className="form-table interview-sheet-gate">
        <tbody>
          <tr>
            <td>
              <p className="interview-sheet-text">{sheet.gate}</p>
              <p className="interview-sheet-answers">{sheet.gate_options.map((label) => <Choice key={label} label={label} risk={false} followup={null} />)}</p>
              <p className="interview-sheet-note">{sheet.gate_note}</p>
            </td>
          </tr>
        </tbody>
      </table>
      <p className="doc-section">{sheet.questions_title}</p>
      <table className="form-table interview-sheet-items">
        <tbody>
          {sheet.items.map((item) => (
            <tr key={item.no}>
              <th>{item.no}</th>
              <td>
                <p className="interview-sheet-text">{item.text}</p>
                <p className="interview-sheet-answers">
                  {item.options.map((option) => <Choice key={option.label} label={option.label} risk={option.risk} followup={option.followup} />)}
                </p>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <table className="form-table interview-sheet-key">
        <thead>
          <tr><th rowSpan={2}>{sheet.table.head}</th><th colSpan={sheet.table.columns.length}>{sheet.table.group}</th></tr>
          <tr>{sheet.table.columns.map((column) => <th key={column}>{column}</th>)}</tr>
        </thead>
        <tbody>
          {sheet.table.rows.map((row) => (
            <tr key={row.label}>
              <th>{row.label}</th>
              {row.cells.map((cell, index) => <td key={sheet.table.columns[index]}>{cell}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="interview-sheet-note">{sheet.shade_note}</p>
      <p className="interview-sheet-source">{sheet.source}</p>
    </section>
  )
}

export default InterviewSheet
