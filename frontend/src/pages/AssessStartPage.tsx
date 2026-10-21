import { useEffect, useState, type SubmitEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"

import { ApiError, getAssessments, getCase, startRun } from "../api"
import type { AssessmentListItem, CaseDetail, RunMode } from "../types"

// 실시 방식 세 가지 (DEV_FLOW 결정 5). 지금 쓸 수 있는 것은 B뿐 — A(종이 후 입력)는 2-6, C(학급)는 미뤘다
const MODES: { mode: RunMode; letter: string; title: string; description: string; ready: boolean }[] = [
  {
    mode: "paper", letter: "A", title: "종이로 실시하고 응답만 입력", ready: false,
    description: "검사지를 인쇄해 학생이 작성합니다. 회수한 응답을 문항마다 입력하면 채점은 자동으로 됩니다.",
  },
  {
    mode: "onscreen", letter: "B", title: "이 화면에서 직접", ready: true,
    description: "학생이 이 PC나 태블릿 · 보조 모니터로 직접 답합니다. 화면이 검사 모드로 바뀌어 상담사 메뉴가 보이지 않고, "
      + "끝낼 때는 상담사 비밀번호를 다시 입력합니다. 위기 문항 응답은 상담사에게만 알립니다.",
  },
  {
    mode: "class", letter: "C", title: "학급 단위 · 세션 코드", ready: false,
    description: "컴퓨터실에서 여러 명이 동시에 실시합니다. 6자리 코드로 각 PC가 검사 페이지에 들어옵니다.",
  },
]

// 검사 시작 화면(⑩): 케이스에서 들어와 검사와 실시 방식을 고르고 시작한다 (design/AssessStart.dc.html)
function AssessStartPage() {
  const { caseId = "" } = useParams() // 주소 /cases/:caseId/assess의 값
  const navigate = useNavigate()
  const [detail, setDetail] = useState<CaseDetail | null>(null) // 어느 학생의 검사인지 — 케이스에서 꺼낸다
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null) // null = 아직 불러오는 중
  const [assessmentId, setAssessmentId] = useState("") // 고른 검사. "" = 아직 안 고름
  const [mode, setMode] = useState<RunMode>("onscreen")
  const [loadError, setLoadError] = useState("") // 화면을 못 불러왔을 때
  const [error, setError] = useState("") // 시작을 못 했을 때
  const [starting, setStarting] = useState(false) // 보내는 중이면 버튼을 잠근다 (같은 검사를 두 번 시작하지 않게)

  // 처음 그려진 뒤: 케이스(학생)와 검사 목록을 함께 불러온다
  useEffect(() => {
    async function load() {
      try {
        // Promise.all : 두 요청을 동시에 보내고, 둘 다 끝날 때까지 기다린다
        const [caseDetail, list] = await Promise.all([getCase(caseId), getAssessments()])
        setDetail(caseDetail)
        setAssessments(list)
      } catch (err) {
        setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [caseId])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (detail === null) {
      return
    }
    setError("")
    setStarting(true)
    try {
      const run = await startRun(detail.student.id, assessmentId, mode) // 학생 · 검사 · 방식만 보낸다 (시작 시각은 서버가)
      navigate(`/runs/${run.id}/take`) // 학생 검사 화면(⑦)으로 — 2-5 ②에서 만든다
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setStarting(false)
    }
  }

  if (loadError) {
    return (
      <section>
        <p className="form-error">{loadError}</p>
        <Link to="/students">← 학생 목록으로</Link>
      </section>
    )
  }
  if (detail === null || assessments === null) {
    return <p className="muted">불러오는 중…</p>
  }

  return (
    <form className="assess-start" onSubmit={handleSubmit}>
      <div className="assess-start-head">
        <Link to={`/cases/${caseId}`}>← {detail.student.display_code} 케이스</Link>
        <h2>검사 시작하기</h2>
      </div>

      <div className="assess-start-columns">
        {/* fieldset + legend : 라디오 묶음에 이름을 붙인다 — 화면 낭독기가 "1 · 검사 선택"이라고 읽는다 */}
        <fieldset>
          <legend>1 · 검사 선택</legend>
          {assessments.length === 0 && <p className="muted">쓸 수 있는 검사가 없습니다.</p>}
          {assessments.map((assessment) => (
            <label key={assessment.id} className="choice" data-selected={assessment.id === assessmentId}>
              <input
                type="radio"
                name="assessment"
                value={assessment.id}
                checked={assessment.id === assessmentId}
                onChange={() => setAssessmentId(assessment.id)}
              />
              <span className="choice-name">{assessment.name}</span>
              <span className="choice-meta">
                {/* 예: "우울 · 9문항 · 약 5분" — 없는 칸은 빼고 잇는다 */}
                {[assessment.topic, `${assessment.item_count}문항`, assessment.minutes && `약 ${assessment.minutes}분`]
                  .filter(Boolean).join(" · ")}
              </span>
              {assessment.has_crisis_item && <span className="badge-crisis">위기 문항 포함</span>}
            </label>
          ))}
        </fieldset>

        <fieldset>
          <legend>2 · 실시 방식</legend>
          {MODES.map((option) => (
            <label key={option.mode} className="choice choice-mode"
              data-selected={option.mode === mode} data-ready={option.ready}>
              <input
                type="radio"
                name="mode"
                value={option.mode}
                checked={option.mode === mode}
                disabled={!option.ready} // 아직 만들지 않은 방식은 고를 수 없다
                onChange={() => setMode(option.mode)}
              />
              <span className="choice-body">
                <span className="choice-title">
                  <span className="choice-letter">{option.letter}</span>
                  {option.title}
                  {!option.ready && <span className="badge-soon">준비 중</span>}
                </span>
                <span className="choice-description">{option.description}</span>
              </span>
            </label>
          ))}
        </fieldset>
      </div>

      <div className="assess-start-actions">
        <p className="muted">시작하면 이 화면이 학생용 검사 모드로 바뀝니다.<br />돌아오려면 상담사 비밀번호가 필요합니다.</p>
        <Link to={`/cases/${caseId}`}>취소</Link>
        <button type="submit" disabled={assessmentId === "" || starting}>
          {starting ? "시작하는 중…" : "검사 모드로 시작"}
        </button>
      </div>
      {error && <p className="form-error">{error}</p>}
      <p className="assess-start-foot">선별 참고용 검사이며 진단이 아닙니다</p>
    </form>
  )
}

export default AssessStartPage
