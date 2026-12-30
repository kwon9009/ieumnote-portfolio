import { Fragment } from "react"

// "GAD-7", "2-1-07"처럼 붙임표가 있는 낱말이 줄 끝에서 갈라지지 않게 묶는다
function KeepWords({ text }: { text: string }) {
  return text.split(" ").map((word, index) => (
    <Fragment key={index}>
      {index > 0 && " "}
      {word.includes("-") ? <span className="keep-word">{word}</span> : word}
    </Fragment>
  ))
}

export default KeepWords
