import { Fragment } from "react"

import DocTitle from "./DocTitle"
import { dateWords } from "../format"
import type { InterviewSheetData } from "../types"

// 면담형 검사의 종이 검사지. 적은 내용은 응답 입력 화면에 그대로 옮긴다
// 위험 구분 표는 인쇄하지 않는다. 구분은 결과 화면에서 계산한다
export type InterviewWho = { name: string; seat: string; date: string }

// 두 낱말 이상인 보기는 마지막 낱말을 아랫줄에 둔다. 한 줄과 두 줄이 섞이면 네모 칸의 높이가 어긋난다
function Answer({ label }: { label: string }) {
  const cut = label.lastIndexOf(" ")
  return (
    <td className="interview-sheet-answer">
      <span className="form-box" />
      {cut < 0 ? (
        label
      ) : (
        <>
          {label.slice(0, cut)}
          <br />
          {label.slice(cut + 1)}
        </>
      )}
    </td>
  )
}

function InterviewSheet({
  sheet,
  who,
}: {
  sheet: InterviewSheetData
  who: InterviewWho | null // null이면 빈 양식
}) {
  // 응답 칸의 수. 보기가 가장 많은 문항에 맞춘다
  const widest = Math.max(
    sheet.gate_options.length,
    ...sheet.items.map((item) => item.options.length),
  )
  const answerColumns = Array.from({ length: widest }, (_, index) => (
    <col key={index} className="interview-sheet-col-answer" />
  ))
  const mark = sheet.source.indexOf("©") // 저작권 문구(©부터)는 줄이 나뉘지 않게 한다
  return (
    <section className="interview-sheet">
      <DocTitle>
        <h2>{sheet.title}</h2>
      </DocTitle>
      <table className="form-table interview-sheet-meta">
        <tbody>
          <tr>
            <th>학생</th>
            <td>{who !== null && `${who.name} ${who.seat}`}</td>
            <th>실시일</th>
            <td>
              {who !== null && who.date !== "" ? (
                dateWords(who.date)
              ) : (
                <>
                  <span className="form-blank" style={{ width: "12mm" }} />년{" "}
                  <span className="form-blank" style={{ width: "8mm" }} />월{" "}
                  <span className="form-blank" style={{ width: "8mm" }} />일
                </>
              )}
            </td>
          </tr>
        </tbody>
      </table>
      <table className="form-table interview-sheet-gate">
        <colgroup>
          <col />
          {answerColumns.slice(0, sheet.gate_options.length)}
        </colgroup>
        <tbody>
          <tr>
            <td className="interview-sheet-text">{sheet.gate}</td>
            {sheet.gate_options.map((label) => (
              <Answer key={label} label={label} />
            ))}
          </tr>
        </tbody>
      </table>
      <p className="interview-sheet-note">{sheet.gate_note}</p>
      <table className="form-table interview-sheet-items">
        <colgroup>
          <col className="interview-sheet-col-no" />
          <col />
          {answerColumns}
        </colgroup>
        <tbody>
          {sheet.items.map((item) => {
            // 덧붙여 적는 질문이 있는 보기
            const asked = item.options.find((option) => option.followup !== null)
            return (
              <Fragment key={item.no}>
                <tr>
                  <th>{item.no}</th>
                  <td className="interview-sheet-text" colSpan={1 + widest - item.options.length}>
                    {item.text}
                  </td>
                  {item.options.map((option) => (
                    <Answer key={option.label} label={option.label} />
                  ))}
                </tr>
                {asked !== undefined && (
                  <tr>
                    <th>{item.no}-1</th>
                    <td className="interview-sheet-write" colSpan={1 + widest}>
                      '{asked.label}'라면, {asked.followup}
                    </td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
      <p className="interview-sheet-source">
        {mark < 0 ? (
          sheet.source
        ) : (
          <>
            {sheet.source.slice(0, mark)}
            <span>{sheet.source.slice(mark)}</span>
          </>
        )}
      </p>
    </section>
  )
}

export default InterviewSheet
