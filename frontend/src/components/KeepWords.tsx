import { Fragment } from "react"

// 붙임표가 든 낱말(GAD-7, 2-1-07)은 낱말째 묶어 붙임표에서 줄이 갈리지 않게 한다 (F22-d). 전엔 좁은 열에서 'GAD-'와 '7'로 갈렸다.
// 낱말 사이에서는 평소처럼 줄이 바뀌므로 이름이 긴 검사도 옆으로 넘치지 않는다. 글자는 그대로다(복사하거나 글로 찾을 때 달라지지 않는다).
// 일정 줄(ScheduleRow)에 있던 것을 다른 화면도 쓰게 부품으로 옮겼다 (F25-b)
function KeepWords({ text }: { text: string }) {
  return text.split(" ").map((word, index) => (
    <Fragment key={index}>{index > 0 && " "}{word.includes("-") ? <span className="keep-word">{word}</span> : word}</Fragment>
  ))
}

export default KeepWords
