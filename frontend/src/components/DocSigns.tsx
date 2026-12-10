import { useEffect, useState, type ReactNode } from "react"

import { getMe } from "../api"
import { dateWords, todayISO } from "../format"
import { useSeal } from "../seal"
import { useSettings } from "../settings"

// 서류의 맺음 부분 (F22-j): 서명란이 있는 서류는 모두 이 부품 하나로 맺는다(요구 사항 2026-11-15: 모든 서류의 서명란을 상담 사실 확인서의 것처럼 통일).
// 날짜(가운데), 서명하는 사람의 줄(오른쪽: 이름표, 이름, '(서명)'), 학교장의 줄(가운데 굵은 글자: 학교 이름, 학교장, '(직인)').
// 이 꼴은 상담 사실 확인서의 공식 예시에서 왔다. 17개 시도교육청 「가정형 위(Wee)센터 매뉴얼」 144쪽 상담 사실 확인서(예시)는
// 확인 문구와 '20 년 월 일'이 가운데, '확인자 서명'이 오른쪽, '000 학교장'이 가운데 큰 글자다. '(서명)'과 '(직인)' 표시는
// 부산광역시교육청 중등 Wee 클래스 가이드 147쪽 상담 확인서(예시, 외부 제출용)의 '확인자 … (서명)', '○○○○학교장 (직인)'에서 왔다.
// 서명하는 자리를 칸을 나눈 표가 아니라 글 줄로 두는 것은 교육부 「위(Wee) 클래스 및 센터 운영 가이드」(2025)의 서식도 같다
// (127쪽 [서식 1] '20 년 월 일 신청인 (서명)', 128쪽 [서식 2] '의뢰인 : (서명)', 131쪽 [서식 5] 날짜와 그 아래 '학생 (서명) 보호자: (서명)').
// 행정안전부 「2020 행정업무운영 편람」 131쪽(서식의 설계 기준, 글자): 제출 연월일과 서명 또는 날인은 오른쪽, "서명 또는 인" 글자는 8pt 회색.
// 칸을 나눈 서명란은 내부 결재 문서인 간이기안문의 맨 위에 있는 것이다(편람 64쪽의 서식, 65쪽의 작성방법). 서명하는 서류의 맨 아래에 두는 꼴이 아니다.
// confirm은 확인서만 준다(확인 문구 한 줄). head가 비어 있으면 학교장의 줄을 두지 않는다. 서명과 직인은 종이에 직접 한다
// 직인 그림 (F25-q, 결정 157, 피드백 15번): 학교 설정에 직인 그림을 올려 두고 '인쇄' 옆의 '직인 포함'을 고르면 '(직인)' 글자 대신 그림을 놓는다.
// 자리와 크기는 「국립 각급 학교 관인규칙」을 따른다: 제6조 "관인은 그 기관 또는 직위의 명칭의 끝 글자가 인영(印影: 도장을 찍은 모양)의 가운데에 오도록 찍는다",
// 제2조와 별표의 초등학교, 중학교, 고등학교 등의 장의 직인은 한 변 2.4cm 정사각형. 그래서 학교장 줄의 끝 글자를 감싼 자리(doc-seal-anchor)의 한가운데에 그림을 놓는다.
// '(직인)' 글자는 지우지 않고 숨겨 둔다(seal-fallback): '인쇄' 버튼을 거치지 않은 인쇄에는 그림 대신 이 글자가 찍힌다(seal.ts, index.css의 html.seal-armed)
export function DocClosing({ confirm, date, signer, name, head, className }: {
  confirm?: string
  date: string // 서류에 적는 날짜: "2026년 11월 15일"
  signer: string // 서명하는 사람의 이름표: 확인자, 상담사
  name: string
  head: string // 학교장의 줄: "이음중학교 학교장"
  className?: string
}) {
  const seal = useSeal()
  const letters = Array.from(head)
  const sealed = seal.chosen && seal.url !== null && letters.length > 0

  return (
    <div className={className ? `doc-closing ${className}` : "doc-closing"}>
      {confirm && <p className="doc-confirm">{confirm}</p>}
      <p className="doc-date">{date}</p>
      {/* 서명 줄: 이름 뒤의 빈 자리에 손으로 서명한다 */}
      <div className="doc-sign-lines">
        <span>{signer}</span>
        <span>{name}</span>
        <span className="doc-sign-mark">(서명)</span>
      </div>
      {head && !sealed && <p className="doc-head">{head} <span className="doc-sign-mark">(직인)</span></p>}
      {sealed && (
        <p className="doc-head with-seal">
          {letters.slice(0, -1).join("")}
          <span className="doc-seal-anchor">{letters[letters.length - 1]}<img className="doc-seal" src={seal.url ?? undefined} alt="직인" /></span>
          {" "}<span className="doc-sign-mark seal-fallback">(직인)</span>
        </p>
      )}
    </div>
  )
}

// 제출하는 행정 서류와 상담 서류의 맺음 부분 (F22-j, 요구 사항 2026-11-14와 11-15): 인쇄한 날짜, 상담사의 서명 줄, 학교장의 줄.
// 쓰는 곳: 상담관리대장, 검사 결과 목록, 실적 집계, 학생별 상담기록, 케이스와 학생 화면의 서류.
// 상담 사실 확인서는 같은 부품에 확인 문구와 고른 날짜, 확인자의 이름을 넣어 쓴다(CertificateExport.tsx).
// 검사지, 그림검사 기록지, 한 학생의 검사 결과에는 두지 않는다(요구 사항 2026-11-15: 제출하는 행정 서류와 상담 서류에만).
// 교육부 가이드의 상담 서식(서식 1부터 9)에는 학교장이 서명하거나 도장을 찍는 자리가 없다. 이 서류들에 맺음 부분을 두는 것은 결정이다.
// 날짜는 인쇄하는 날, 상담사의 이름은 지금 로그인한 상담사, 학교 이름은 학교 설정의 것이다
function DocSigns() {
  const [name, setName] = useState("")
  const school = useSettings()?.school.name ?? ""

  useEffect(() => {
    getMe().then((me) => setName(me.name)).catch(() => undefined)
  }, [])

  return <DocClosing className="doc-signs" date={dateWords(todayISO())} signer="상담사" name={name} head={`${school} 학교장`.trim()} />
}

// 표의 마지막 줄로 두는 맺음 부분 (F22-j): 표로 끝나는 서류는 맺음 부분을 그 표의 마지막 줄에 둔다. 이 줄의 칸에는 선과 바탕이 없어 표 아래에 따로 놓인 것처럼 보인다.
// 표가 여러 장에 걸치면 브라우저(Chromium)가 표 뒤의 상자를 표의 마지막 줄과 같이 넘기지 못한다. 표가 페이지 끝에서 끝나면 맺음 부분만 다음 장에 홀로 남았다.
// 표의 줄로 두면 앞 줄과 같이 넘어간다(index.css의 .doc-end-row). children은 맺음 부분 앞에 같이 묶을 글이다.
// signs를 false로 주면 children만 묶는다(상담 사실 확인서의 맺음 부분, 검사 결과의 안내 글)
export function DocEndRow({ span, children, signs = true }: { span: number; children?: ReactNode; signs?: boolean }) {
  return (
    <tr className="doc-end-row">
      <td colSpan={Math.max(span, 1)}>{children}{signs && <DocSigns />}</td>
    </tr>
  )
}

export default DocSigns
