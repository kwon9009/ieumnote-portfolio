import { useEffect, useState, type SubmitEvent } from "react"
import { Link, useLocation, useNavigate, useSearchParams } from "react-router"

import { ApiError, getAssessments, getStudents, startRun } from "../api"
import { todayISO } from "../format"
import { RISK_LABEL } from "../labels"
import type { AssessmentListItem, RunMode, StudentListItem } from "../types"

// 실시 방식 세 가지 (DEV_FLOW 결정 5). A(종이 후 입력, 2-6)와 B(화면)를 쓸 수 있다 — C(학급)는 미뤘다
const MODES: { mode: RunMode; letter: string; title: string; description: string; ready: boolean }[] = [
  {
    mode: "paper", letter: "A", title: "종이로 실시하고 응답만 입력", ready: true,
    description: "학생이 종이 검사지에 답합니다. 회수한 응답을 문항마다 숫자 키 하나로 입력하면 채점은 자동으로 됩니다.",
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

// 검사 시작 화면(⑩): 학생 · 검사 · 실시 방식을 고르고 시작한다 (design/AssessStart.dc.html)
// 두 길로 들어온다 — 케이스 · 학생 목록에서(/assess?student=12: 학생이 정해진 채로) / 위쪽 메뉴의 '검사 시작'(/assess: 학생부터 고른다)
// 검사는 케이스가 아니라 학생에게 붙는다 — 상담 없이 검사만 하는 학생도 있으므로 (운영 가이드의 '심리검사' 신청)
function AssessStartPage() {
  const [searchParams] = useSearchParams() // 주소의 ?student=12 부분
  const preselected = searchParams.get("student") // "12" 또는 null(메뉴로 들어옴)
  const navigate = useNavigate()
  const location = useLocation()
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // 내 담당 학생. null = 아직 불러오는 중
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null)
  const [studentId, setStudentId] = useState<number | null>(null) // 고른 학생
  const [picking, setPicking] = useState(false) // 학생 고르기 목록을 펼쳤는가
  const [query, setQuery] = useState("") // 학생 코드 찾기 칸
  const [assessmentId, setAssessmentId] = useState("") // 고른 검사. "" = 아직 안 고름
  const [mode, setMode] = useState<RunMode>("onscreen")
  const [administeredOn, setAdministeredOn] = useState(todayISO()) // 종이 입력만: 학생이 답한 날 (기본 오늘, 오늘 이후 불가)
  const [loadError, setLoadError] = useState("") // 화면을 못 불러왔을 때
  const [error, setError] = useState("") // 시작을 못 했을 때
  const [starting, setStarting] = useState(false) // 보내는 중이면 버튼을 잠근다 (같은 검사를 두 번 시작하지 않게)

  // 처음 그려진 뒤(그리고 ?student= 가 바뀌면): 내 학생 목록과 검사 목록을 함께 불러온다
  useEffect(() => {
    async function load() {
      try {
        // Promise.all : 두 요청을 동시에 보내고, 둘 다 끝날 때까지 기다린다
        const [myStudents, list] = await Promise.all([getStudents(), getAssessments()])
        setStudents(myStudents)
        setAssessments(list)
        if (preselected === null) {
          setPicking(true) // 메뉴로 들어왔다 — 학생부터 고른다
        } else if (myStudents.some((one) => String(one.id) === preselected)) {
          setStudentId(Number(preselected))
        } else {
          setLoadError("학생을 찾을 수 없습니다.") // 없는 학생이든 남의 학생이든 똑같이 (서버의 404와 같은 원칙)
        }
      } catch (err) {
        setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [preselected])

  // 돌아가기: 들어온 곳으로. 주소를 직접 쳐서 들어왔으면(앞 페이지가 없으면) 학생 목록으로
  function goBack() {
    if (location.key === "default") { // "default" = 이 앱에서 처음 연 페이지
      navigate("/students")
    } else {
      navigate(-1) // 브라우저의 '뒤로'와 같다
    }
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (studentId === null) {
      return
    }
    setError("")
    setStarting(true)
    try {
      const run = await startRun(studentId, assessmentId, mode, administeredOn) // 학생 · 검사 · 방식 (+ 종이면 실시일). 시작 시각은 서버가
      // 종이(A)면 상담사의 응답 입력 화면(2-6)으로, 화면(B)이면 학생 검사 화면(⑦)으로
      navigate(mode === "paper" ? `/runs/${run.id}/paper` : `/runs/${run.id}/take`)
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
  if (students === null || assessments === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const student = students.find((one) => one.id === studentId) ?? null // ?? : 왼쪽이 없으면(undefined) 오른쪽
  const wanted = query.trim().toUpperCase()
  const matches = students.filter((one) => one.display_code.toUpperCase().includes(wanted)) // 학생 코드에 찾는 글자가 들어 있는 학생

  return (
    <form className="assess-start" onSubmit={handleSubmit}>
      <div className="assess-start-head">
        <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>
        <h2>검사 시작하기</h2>
      </div>

      {/* fieldset + legend : 라디오 묶음에 이름을 붙인다 — 화면 낭독기가 "1 · 학생"이라고 읽는다 */}
      <fieldset className="assess-start-student">
        <legend>1 · 학생</legend>
        {student !== null && !picking ? (
          <div className="picked-student">
            <span className="choice-name">{student.display_code}</span>
            {student.grade !== null && <span className="choice-meta">{student.grade}학년</span>}
            <button type="button" className="link-button" onClick={() => setPicking(true)}>다른 학생 고르기</button>
          </div>
        ) : (
          <>
            <input
              type="search"
              className="student-search"
              placeholder="학생 코드로 찾기 (예: 2-A)"
              aria-label="학생 코드로 찾기"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {matches.length === 0 && <p className="muted">찾는 학생이 없습니다.</p>}
            <div className="student-pick-list">
              {matches.map((one) => (
                <label key={one.id} className="choice" data-selected={one.id === studentId}>
                  <input
                    type="radio"
                    name="student"
                    value={one.id}
                    checked={one.id === studentId}
                    onChange={() => setStudentId(one.id)}
                    // 접기는 onClick에서: 이미 고른 학생을 다시 누르면 값이 그대로라 onChange가 불리지 않는다
                    onClick={() => setPicking(false)}
                  />
                  <span className="choice-name">{one.display_code}</span>
                  <span className="choice-meta">
                    {[one.grade !== null && `${one.grade}학년`,
                      one.latest_case ? RISK_LABEL[one.latest_case.risk_level] : "케이스 없음"].filter(Boolean).join(" · ")}
                  </span>
                </label>
              ))}
            </div>
          </>
        )}
      </fieldset>

      <div className="assess-start-columns">
        <fieldset>
          <legend>2 · 검사</legend>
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
          <legend>3 · 실시 방식</legend>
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
          {mode === "paper" && (
            // 종이 입력만: 학생이 종이에 답한 날. 이 날짜가 검사 이력 · 추이 그래프 · 위기 알림 글의 '실시일'이 된다 (4-2-b)
            // label은 이름만("실시일"), 안내는 aria-describedby로 — 낭독기가 칸 이름을 안내문까지 길게 읽지 않게
            // min: 연도 오타(2026 → 0226)를 브라우저가 먼저 막는다 — 서버의 하한(EARLIEST_ADMINISTERED_ON)과 같은 값
            <div className="assess-start-date">
              <label htmlFor="administered-on">실시일</label>
              <input
                id="administered-on"
                type="date"
                value={administeredOn}
                min="2000-01-01"
                max={todayISO()}
                required
                aria-describedby="administered-on-hint"
                onChange={(e) => setAdministeredOn(e.target.value)}
              />
              <span id="administered-on-hint" className="muted">학생이 종이에 답한 날 — 입력하는 날이 아니라도 괜찮아요. 시작한 뒤에는 바꿀 수 없어요</span>
              {administeredOn === "" && <span className="form-error">실시일을 입력해 주세요</span>}
            </div>
          )}
        </fieldset>
      </div>

      <div className="assess-start-actions">
        {mode === "paper" ? (
          <p className="muted">시작하면 응답 입력 화면이 열립니다.<br />회수한 검사지를 보고 문항마다 입력하세요.</p>
        ) : (
          <p className="muted">시작하면 이 화면이 학생용 검사 모드로 바뀝니다.<br />돌아오려면 상담사 비밀번호가 필요합니다.</p>
        )}
        <button type="button" className="link-button" onClick={goBack}>취소</button>
        <button type="submit" disabled={student === null || assessmentId === "" || starting || (mode === "paper" && administeredOn === "")}>
          {starting ? "시작하는 중…" : mode === "paper" ? "응답 입력 시작" : "검사 모드로 시작"}
        </button>
      </div>
      {error && <p className="form-error">{error}</p>}
      <p className="assess-start-foot">선별 참고용 검사이며 진단이 아닙니다</p>
    </form>
  )
}

export default AssessStartPage
