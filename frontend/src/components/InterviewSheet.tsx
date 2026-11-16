import { Fragment } from "react"

import DocTitle from "./DocTitle"
import { dateWords } from "../format"
import type { InterviewSheetData } from "../types"

// 면담 검사지 (F23-b, F23-e, 결정 124): P4 Screener의 종이 검사지. 학생이 상담사 옆에서 직접 답하거나, 상담사가 묻고 적는다.
// 검사 시작 화면이 숨겨 두고 인쇄 창에서만 찍는다(그림검사 기록지와 같은 자리, 새 탭을 열지 않는다). 적은 것은 '응답 입력 시작'의 응답 입력 화면에 그대로 옮긴다.
// 검사지의 모양이다(요구 사항 2026-11-15): 문항마다 번호, 글, 오른쪽의 응답 칸. 덧붙여 적는 물음은 그 문항 아래의 줄(2-1, 4-1)이다.
// 차례와 내용은 원판 양식(Dube 등 2010의 Figure 1) 그대로다: 번호 없이 먼저 묻는 질문, 네 문항, 3번의 보기 셋, 2번과 4번의 적는 칸.
// 원판의 음영과 위험 구분 표는 싣지 않는다. 구분은 응답을 입력한 뒤 결과 화면이 낸다.
// 서명 줄은 두지 않는다(요구 사항 2026-11-15: 검사지와 검사 기록지에는 넣지 않는다).
export type InterviewWho = { name: string; seat: string; date: string }

// 응답 칸 하나: 표시하는 네모 칸과 그 아래 보기의 이름.
// 이름이 두 낱말 이상이면 마지막 낱말을 아랫줄에 둔다(사용자 리뷰 2026-11-16): 한 줄에 들어가는 이름과 꺾이는 이름이 한 문항에 섞이면
// 칸마다 네모와 글의 높이가 어긋난다. 3번의 세 보기가 모두 두 줄이 된다(전혀 / 없다, 어느 정도 / 있다, 매우 / 높다).
// 다른 상담 도구의 양식 화면에서도 세 보기가 두 줄씩이다
function Answer({ label }: { label: string }) {
  const cut = label.lastIndexOf(" ")
  return (
    <td className="interview-sheet-answer">
      <span className="form-box" />
      {cut < 0 ? label : <>{label.slice(0, cut)}<br />{label.slice(cut + 1)}</>}
    </td>
  )
}

function InterviewSheet({ sheet, who }: {
  sheet: InterviewSheetData
  who: InterviewWho | null // 고른 학생과 실시일. 없으면 빈 양식(미리 뽑아 둘 수 있다)
}) {
  const widest = Math.max(sheet.gate_options.length, ...sheet.items.map((item) => item.options.length)) // 응답 칸의 열 수: 보기가 가장 많은 문항(3번의 셋)에 맞춘다
  const answerColumns = Array.from({ length: widest }, (_, index) => <col key={index} className="interview-sheet-col-answer" />)
  const mark = sheet.source.indexOf("©") // 출처 줄: 저작권 문장(© 표시부터 끝까지)은 한 줄에 통째로 둔다. 표시가 없는 글은 그대로 찍는다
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
      {/* 먼저 묻는 질문: 번호가 없다. 응답 칸은 아래 문항 표의 오른쪽 칸과 같은 폭이라 세로선이 이어진다 */}
      <table className="form-table interview-sheet-gate">
        <colgroup><col />{answerColumns.slice(0, sheet.gate_options.length)}</colgroup>
        <tbody>
          <tr>
            <td className="interview-sheet-text">{sheet.gate}</td>
            {sheet.gate_options.map((label) => <Answer key={label} label={label} />)}
          </tr>
        </tbody>
      </table>
      <p className="interview-sheet-note">{sheet.gate_note}</p>
      <table className="form-table interview-sheet-items">
        <colgroup><col className="interview-sheet-col-no" /><col />{answerColumns}</colgroup>
        <tbody>
          {sheet.items.map((item) => {
            const asked = item.options.find((option) => option.followup !== null) // 덧붙여 적는 물음이 걸린 보기(2번과 4번의 '예')
            return (
              <Fragment key={item.no}>
                <tr>
                  <th>{item.no}</th>
                  {/* 보기가 적은 문항은 글 칸이 남는 응답 칸까지 차지한다 */}
                  <td className="interview-sheet-text" colSpan={1 + widest - item.options.length}>{item.text}</td>
                  {item.options.map((option) => <Answer key={option.label} label={option.label} />)}
                </tr>
                {asked !== undefined && (
                  <tr>
                    <th>{item.no}-1</th>
                    <td className="interview-sheet-write" colSpan={1 + widest}>'{asked.label}'라면, {asked.followup}</td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
      <p className="interview-sheet-source">{mark < 0 ? sheet.source : <>{sheet.source.slice(0, mark)}<span>{sheet.source.slice(mark)}</span></>}</p>
    </section>
  )
}

export default InterviewSheet
