import { Fragment } from "react"
import { Link, useParams } from "react-router"

import { HOW_TO, INQUIRY_PARTS, KIND_FULL, KIND_LABEL, PART_LABEL, isDrawingKind } from "../drawing"

// 그림검사 기록지 인쇄 (F18-c, F18-d, F18-e, 결정 89, 90): HTP(집, 나무, 사람)와 KFD(동적 가족화)를 종이로 실시하며 손으로 적는 자체 양식.
// 질문 목록은 찍지 않는다. 상담사가 그림을 보며 묻고 답한 것을 Q, A 줄에 자유롭게 적는다(무엇을 물을지는 상담사 재량, 다른 상담 도구와 같다, 2026-11-10 리뷰).
// 적은 것은 학생 화면의 '그림검사 기록'(DrawingRecordForm)에 옮겨 적고 그림 사진을 붙인다. 글은 모두 자체 작성(해석 매뉴얼을 옮기지 않는다). AI는 그림을 해석하지 않는다.
const QA_PAIRS = { htp: 3, kfd: 5 } as const   // 그림 대상마다 묻고 답하는 줄 수. HTP는 셋(집, 나무, 사람)이라 한 장에 들어가게 셋씩

function Lines({ count }: { count: number }) {
  return <div className="drawing-lines">{Array.from({ length: count }, (_, index) => <div key={index} />)}</div>
}

function QALines({ pairs }: { pairs: number }) {
  return (
    <div className="drawing-form-qa">
      {Array.from({ length: pairs }, (_, index) => (
        <Fragment key={index}>
          <span>Q</span><div />
          <span>A</span><div />
        </Fragment>
      ))}
    </div>
  )
}

function DrawingFormPage() {
  const { kind } = useParams()
  if (!isDrawingKind(kind)) {
    return <section className="drawing-form"><p>없는 기록지입니다.</p><Link to="/students">학생 목록으로</Link></section>
  }
  const how = HOW_TO[kind]
  return (
    <section className="drawing-form">
      <div className="drawing-form-actions">
        <Link to="/students" className="link-button">← 학생 목록</Link>
        <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
      </div>
      <header className="drawing-form-head">
        <h2>{KIND_LABEL[kind]} 그림검사 기록지</h2>
        <p>{KIND_FULL[kind]}</p>
      </header>
      <div className="drawing-form-meta">
        <span>학생 ______________________ (학년 반 번호, 이름)</span>
        <span>실시일 ____년 ____월 ____일</span>
        <span>걸린 시간 ______분</span>
        {kind === "htp" && <span>방식 □ 통합형(한 장) □ 개별형(장마다)</span>}
      </div>
      <section>
        <h3>실시</h3>
        <p>{how.prepare}</p>
        <ol>{how.steps.map((step) => <li key={step}>{step}</li>)}</ol>
      </section>
      <section>
        <h3>관찰</h3>
        <p className="drawing-form-hint">그린 순서, 지운 곳, 머뭇거린 곳, 그리면서 한 말</p>
        <Lines count={3} />
      </section>
      <section>
        <h3>그림을 보며 묻기 <span className="drawing-form-hint">물은 것과 답을 적습니다. 무엇을 물을지는 상담사가 정합니다</span></h3>
        {INQUIRY_PARTS[kind].filter((part) => part !== "person2").map((part) => (
          <div key={part} className="drawing-form-group">
            <h4>{part === "person1" ? "사람" : PART_LABEL[part]}</h4>
            <QALines pairs={QA_PAIRS[kind]} />
          </div>
        ))}
      </section>
      <section>
        <h3>상담사 소견</h3>
        <p className="drawing-form-hint">그림과 답에서 본 것, 다음 회기에 다룰 것. 진단명이나 단정은 쓰지 않습니다.</p>
        <Lines count={3} />
      </section>
      <footer className="drawing-form-foot">이음노트 그림검사 기록지(자체 양식). 적은 것은 학생 화면의 '그림검사 기록'에 옮기고 그림 사진을 붙입니다.</footer>
    </section>
  )
}

export default DrawingFormPage
