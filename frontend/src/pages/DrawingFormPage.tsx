import { Link, useParams } from "react-router"

// 그림검사 기록지 (F18-c, 결정 89): HTP(집 · 나무 · 사람) · KFD(동적 가족화)는 이음노트가 실시 · 채점하지 않는다 — 상담사가 종이에 그리게 하고 묻고 적는 기록지만 인쇄한다.
// 글은 모두 자체 작성(해석 매뉴얼을 옮기지 않는다). 그림과 답은 '외부 검사 결과 기록'(학생 화면)에 검사명 HTP · KFD, 기관 '교내'로 남긴다. AI는 그림을 해석하지 않는다.
type Kind = "htp" | "kfd"

const FORMS: Record<Kind, { title: string; subtitle: string; prepare: string; steps: string[]; inquiry: { head: string; questions: string[] }[] }> = {
  htp: {
    title: "그림검사 기록지 — HTP",
    subtitle: "집 · 나무 · 사람",
    prepare: "A4 용지, 연필, 지우개를 준비합니다. 그림 솜씨는 상관없다고 미리 말해 줍니다. 통합형은 한 장에 셋을, 개별형은 종이를 바꿔 가며 하나씩 그립니다.",
    steps: ["\"집을 그려 주세요.\"", "\"나무를 그려 주세요.\"", "\"사람을 그려 주세요.\" (다 그리면 반대 성별의 사람을 한 명 더 그리게 할 수 있습니다)"],
    inquiry: [
      { head: "집", questions: ["이 집에는 누가 살고 있나요?", "집 안 분위기는 어떤가요?", "가장 마음에 드는 방은 어디인가요?", "이 집에 더 있었으면 하는 것은?"] },
      { head: "나무", questions: ["무슨 나무인가요? 몇 살쯤 되었나요?", "살아 있나요, 튼튼한가요?", "이 나무에 가장 필요한 것은?", "나무 주변에는 무엇이 있나요?"] },
      { head: "사람", questions: ["이 사람은 누구인가요? 몇 살인가요?", "지금 무엇을 하고 있나요?", "기분은 어떤가요?", "가장 바라는 것은 무엇인가요?"] },
    ],
  },
  kfd: {
    title: "그림검사 기록지 — KFD",
    subtitle: "동적 가족화",
    prepare: "A4 용지, 연필, 지우개를 준비합니다. 그림 솜씨는 상관없다고 미리 말해 줍니다.",
    steps: ["\"가족 모두가 무언가를 하고 있는 그림을 그려 주세요. 만화나 막대 사람이 아니라 온전한 사람으로요.\"", "다 그리면 인물마다 누구이고 무엇을 하고 있는지 묻습니다."],
    inquiry: [
      { head: "인물", questions: ["그림 속 사람은 각각 누구인가요? (왼쪽부터)", "각 사람은 지금 무엇을 하고 있나요?", "나는 어디에 있나요? 무엇을 하고 있나요?"] },
      { head: "가족", questions: ["이 가족의 분위기는 어떤가요?", "가장 가깝게 느끼는 사람은 누구인가요?", "그림에 없는 가족이 있나요? 있다면 누구인가요?", "이 가족에게 바라는 것이 있다면?"] },
    ],
  },
}

function Lines({ count }: { count: number }) {
  return <div className="drawing-lines">{Array.from({ length: count }, (_, index) => <div key={index} />)}</div>
}

function DrawingFormPage() {
  const { kind } = useParams()
  const form = kind === "htp" || kind === "kfd" ? FORMS[kind] : null
  if (form === null) {
    return <section className="drawing-form"><p>없는 기록지입니다.</p><Link to="/students">학생 목록으로</Link></section>
  }
  return (
    <section className="drawing-form">
      <div className="drawing-form-actions">
        <Link to="/students" className="link-button">← 학생 목록</Link>
        <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
      </div>
      <header className="drawing-form-head">
        <h2>{form.title}</h2>
        <p>{form.subtitle}</p>
      </header>
      <div className="drawing-form-meta">
        <span>학생 ______________________ (학년-반-번호 · 이름)</span>
        <span>실시일 ____년 ____월 ____일</span>
        <span>걸린 시간 ______분</span>
        {kind === "htp" && <span>방식 □ 통합형(1장) □ 개별형(장마다)</span>}
      </div>
      <section>
        <h3>실시</h3>
        <p>{form.prepare}</p>
        <ol>{form.steps.map((step) => <li key={step}>{step}</li>)}</ol>
      </section>
      <section>
        <h3>관찰</h3>
        <p className="drawing-form-hint">그린 순서, 지운 곳, 머뭇거린 곳, 그리면서 한 말</p>
        <Lines count={4} />
      </section>
      <section>
        <h3>그림을 보며 묻기</h3>
        {form.inquiry.map((group) => (
          <div key={group.head} className="drawing-form-group">
            <h4>{group.head}</h4>
            {group.questions.map((question) => (
              <div key={question} className="drawing-form-question">
                <span>{question}</span>
                <Lines count={1} />
              </div>
            ))}
          </div>
        ))}
      </section>
      <section>
        <h3>상담사 소견</h3>
        <p className="drawing-form-hint">그림과 답에서 본 것, 다음 회기에 다룰 것. 진단명이나 단정은 쓰지 않습니다.</p>
        <Lines count={5} />
      </section>
      <footer className="drawing-form-foot">이음노트 그림검사 기록지 — 자체 양식(지시문 · 질문 · 기록 칸). 결과는 학생 화면의 '외부 검사 결과 기록'에 검사명 {kind === "htp" ? "HTP" : "KFD"}, 기관 '교내'로 남깁니다.</footer>
    </section>
  )
}

export default DrawingFormPage
