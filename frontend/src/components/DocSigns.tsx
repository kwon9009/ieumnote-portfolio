import { useEffect, useState, type ReactNode } from "react"

import { getMe } from "../api"
import { dateWords, todayISO } from "../format"
import { useSeal } from "../seal"
import { useSettings } from "../settings"

// 서류의 맺음 부분(날짜, 서명 줄, 학교장). 서명란이 있는 서류는 모두 이 컴포넌트를 쓴다
//
// 모양은 17개 시도교육청 「가정형 위(Wee)센터 매뉴얼」 144쪽의 상담 사실 확인서(예시)를 따른다
// 직인은 「국립 각급 학교 관인규칙」 제2조와 제6조에 따라 한 변 2.4cm로, 학교장 줄의 끝 글자가 가운데에 오게 놓는다
// '인쇄' 버튼을 거치지 않고 인쇄하면 그림 대신 '(직인)' 글자가 나온다(seal.ts)
export function DocClosing({
  confirm,
  date,
  signer,
  name,
  head,
  className,
}: {
  confirm?: string
  date: string // "2026년 11월 15일"
  signer: string // "확인자" 또는 "상담사"
  name: string
  head: string // "이음중학교 학교장". 비어 있으면 이 줄을 두지 않는다
  className?: string
}) {
  const seal = useSeal()
  const letters = Array.from(head)
  const sealed = seal.chosen && seal.url !== null && letters.length > 0

  return (
    <div className={className ? `doc-closing ${className}` : "doc-closing"}>
      {confirm && <p className="doc-confirm">{confirm}</p>}
      <p className="doc-date">{date}</p>
      <div className="doc-sign-lines">
        <span>{signer}</span>
        <span>{name}</span>
        <span className="doc-sign-mark">(서명)</span>
      </div>
      {head && !sealed && (
        <p className="doc-head">
          {head} <span className="doc-sign-mark">(직인)</span>
        </p>
      )}
      {sealed && (
        <p className="doc-head with-seal">
          {letters.slice(0, -1).join("")}
          <span className="doc-seal-anchor">
            {letters[letters.length - 1]}
            <img className="doc-seal" src={seal.url ?? undefined} alt="직인" />
          </span>{" "}
          <span className="doc-sign-mark seal-fallback">(직인)</span>
        </p>
      )}
    </div>
  )
}

// 오늘 날짜, 로그인한 상담사, 학교 설정의 학교 이름으로 맺는다
// 상담 사실 확인서는 날짜와 확인자를 따로 고르므로 DocClosing을 직접 쓴다
function DocSigns() {
  const [name, setName] = useState("")
  const school = useSettings()?.school.name ?? ""

  useEffect(() => {
    getMe()
      .then((me) => setName(me.name))
      .catch(() => undefined)
  }, [])

  return (
    <DocClosing
      className="doc-signs"
      date={dateWords(todayISO())}
      signer="상담사"
      name={name}
      head={`${school} 학교장`.trim()}
    />
  )
}

// 맺음 부분을 표의 마지막 줄로 둔다. Chromium은 표 뒤의 상자를 표의 마지막 줄과 함께 넘기지 못해서, 따로 두면 맺음 부분만 다음 장에 남을 수 있다
// signs가 false면 children만 묶는다
export function DocEndRow({
  span,
  children,
  signs = true,
}: {
  span: number
  children?: ReactNode
  signs?: boolean
}) {
  return (
    <tr className="doc-end-row">
      <td colSpan={Math.max(span, 1)}>
        {children}
        {signs && <DocSigns />}
      </td>
    </tr>
  )
}

export default DocSigns
