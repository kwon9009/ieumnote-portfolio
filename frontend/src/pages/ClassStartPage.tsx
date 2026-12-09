import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, createClassSession, getAssessments, getClassSessions, getRoster } from "../api"
import AssessmentChoices from "../components/AssessmentChoices"
import { assessmentChoice } from "../format"
import type { AssessmentListItem, RosterItem, SessionBrief } from "../types"

// 학급 실시 열기 (F7, 결정 73): 반과 검사를 고르면 세션 코드가 생긴다. 컴퓨터실 PC마다 /go 에 코드를 치고 학생은 출석번호를 고른다.
// 반은 올해 명단(CSV)에 있는 것만 — 명단이 없으면 열 수 없다
// 반을 고르면 그 반의 명단이 체크 목록으로 나온다 (F25-i, 결정 149). 처음에는 모두 체크되어 있고, 몇 명만 실시하려면 나머지의 체크를 푼다.
// 체크를 하나도 풀지 않았으면 전처럼 반 전체로 연다. 풀었으면 체크한 학생만 보낸다(학생 기기의 번호 목록에도 그 학생들만 나온다).
// 다른 선생님 담당 학생은 고를 수 없어 목록에 넣지 않고 그 아래에 한 줄로 알린다(전부터 참여하지 못했다). 여러 반의 학생을 한 세션에 섞지는 않는다
function ClassStartPage() {
  const navigate = useNavigate()
  const [roster, setRoster] = useState<RosterItem[] | null>(null)
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null)
  const [sessions, setSessions] = useState<SessionBrief[]>([]) // 내가 연 세션 중 아직 열린 것
  const [grade, setGrade] = useState<number | null>(null)
  const [classNo, setClassNo] = useState<number | null>(null)
  const [assessmentId, setAssessmentId] = useState("")
  const [unchecked, setUnchecked] = useState<number[]>([]) // 체크를 푼 학생의 id. 반을 바꾸면 비운다(처음에는 모두 체크)
  const everyone = useRef<HTMLInputElement>(null) // '전체' 체크 상자: 일부만 체크되어 있으면 가로줄 표시
  const [loadError, setLoadError] = useState("")
  const [error, setError] = useState("")
  const [opening, setOpening] = useState(false)

  useEffect(() => {
    Promise.all([getRoster(), getAssessments(), getClassSessions()])
      .then(([rows, list, open]) => {
        setRoster(rows)
        setAssessments(list)
        setSessions(open)
        if (list.length === 1) {
          setAssessmentId(list[0].id)
        }
      })
      .catch((err) => setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [])

  // '전체' 체크 상자의 가로줄 표시(일부만 체크): 속성이 아니라 요소의 값이라 그린 뒤에 맞춘다
  useEffect(() => {
    if (everyone.current) {
      everyone.current.indeterminate = everyone.current.dataset.some === "true"
    }
  })

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (grade === null || classNo === null || assessmentId === "" || checked.length === 0) {
      return
    }
    setError("")
    setOpening(true)
    try {
      // 모두 체크되어 있으면 반 전체로 연다(student_ids를 보내지 않는다). 하나라도 풀었으면 체크한 학생만 보낸다
      const session = await createClassSession({ assessment_id: assessmentId, grade, class_no: classNo, ...(checked.length < members.length ? { student_ids: checked.map((one) => one.id) } : {}) })
      navigate(`/class/${session.id}`, { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setOpening(false)
    }
  }

  if (loadError) {
    return (
      <section>
        <p className="form-error">{loadError}</p>
        <Link to="/assess">← 검사 시작으로</Link>
      </section>
    )
  }
  if (roster === null || assessments === null) {
    return <p className="muted">불러오는 중…</p>
  }

  // 명단에 있는 학년 → 반 → 인원
  const classesOf = new Map<number, Map<number, number>>()
  for (const one of roster) {
    const byClass = classesOf.get(one.grade) ?? new Map<number, number>()
    byClass.set(one.class_no, (byClass.get(one.class_no) ?? 0) + 1)
    classesOf.set(one.grade, byClass)
  }
  const grades = [...classesOf.keys()].sort((a, b) => a - b)
  const classes = grade === null ? [] : [...(classesOf.get(grade) ?? new Map<number, number>()).entries()].sort((a, b) => a[0] - b[0])
  // 고른 반의 명단(출석번호 순)을 고를 수 있는 학생과 다른 선생님 담당 학생으로 나눈다
  const numberOf = (one: RosterItem) => Number(one.display_code.split("-")[2])
  const inClass = grade === null || classNo === null ? [] : roster.filter((one) => one.grade === grade && one.class_no === classNo).sort((a, b) => numberOf(a) - numberOf(b))
  const members = inClass.filter((one) => one.is_mine || one.counselor_name === null)
  const others = inClass.filter((one) => !members.includes(one))
  const checked = members.filter((one) => !unchecked.includes(one.id))

  return (
    <form className="assess-start class-start" onSubmit={handleSubmit}>
      <div className="assess-start-head">
        <Link to="/assess" className="link-button">← 검사 시작으로</Link>
        <h2>학급 실시</h2>
      </div>
      <p className="muted">PC마다 <b>{window.location.origin}/go</b> 에 세션 코드를 입력하고, 학생은 출석번호를 선택합니다.</p>
      {sessions.length > 0 && (
        <div className="class-open">
          <h3>진행 중인 학급 실시</h3>
          <ul>
            {sessions.map((one) => (
              <li key={one.id}><Link to={`/class/${one.id}`}>{one.label} {one.assessment_name}</Link> <span className="muted">제출 {one.done} / {one.total}, 코드 {one.code.slice(0, 3)} {one.code.slice(3)}</span></li>
            ))}
          </ul>
        </div>
      )}
      <div className="assess-start-columns">
        <fieldset>
          <legend>1. 반</legend>
          {grades.length === 0 && <p className="muted">올해 명단이 없습니다. 학생 목록에서 명단(CSV)을 먼저 올려 주세요.</p>}
          <div className="class-pick">
            <label>
              학년
              <select value={grade ?? ""} onChange={(e) => { setGrade(e.target.value === "" ? null : Number(e.target.value)); setClassNo(null); setUnchecked([]) }}>
                <option value="">선택</option>
                {grades.map((one) => <option key={one} value={one}>{one}학년</option>)}
              </select>
            </label>
            <label>
              반
              <select value={classNo ?? ""} disabled={grade === null} onChange={(e) => { setClassNo(e.target.value === "" ? null : Number(e.target.value)); setUnchecked([]) }}>
                <option value="">선택</option>
                {classes.map(([no, count]) => <option key={no} value={no}>{no}반 ({count}명)</option>)}
              </select>
            </label>
          </div>
          {/* 그 반의 명단 (F25-i): 처음에는 모두 체크. 맨 위의 '전체'로 한꺼번에 체크하거나 푼다 */}
          {inClass.length > 0 && (
            <div className="class-members" role="group" aria-labelledby="class-members-title" aria-describedby={others.length > 0 ? "class-members-other" : undefined}>
              <div className="class-members-head">
                <span id="class-members-title" className="class-members-title">학생</span>
                <label className="class-member class-member-all">
                  <input
                    ref={everyone}
                    type="checkbox"
                    aria-controls="class-members-list"
                    checked={members.length > 0 && checked.length === members.length}
                    data-some={checked.length > 0 && checked.length < members.length}
                    disabled={members.length === 0}
                    onChange={(e) => setUnchecked(e.target.checked ? [] : members.map((one) => one.id))}
                  />
                  <span>전체</span>
                </label>
                <span className="muted class-members-count">{checked.length}명 선택</span>
              </div>
              <div id="class-members-list" className="class-members-list">
                {members.map((one) => (
                  <label key={one.id} className="class-member">
                    <input
                      type="checkbox"
                      checked={!unchecked.includes(one.id)}
                      onChange={(e) => setUnchecked((ids) => (e.target.checked ? ids.filter((id) => id !== one.id) : [...ids, one.id]))}
                    />
                    <span>{numberOf(one)}번 {one.name}</span>
                  </label>
                ))}
              </div>
              {others.length > 0 && <p id="class-members-other" className="muted class-members-other">다른 선생님 담당: {others.map((one) => `${numberOf(one)}번 ${one.name}`).join(", ")}</p>}
            </div>
          )}
        </fieldset>
        <fieldset>
          <legend>2. 검사</legend>
          {/* 종이(면담)로만 하는 검사는 학급 실시 목록에 없다 (F18-c) */}
          {/* 주제마다 묶어 보인다. 검사 시작 화면과 같은 부품 (F25-h) */}
          <AssessmentChoices choices={assessments.filter((assessment) => assessment.modes.includes("onscreen") && !assessment.supervised).map(assessmentChoice)} value={assessmentId} onChange={setAssessmentId} />
        </fieldset>
      </div>
      <div className="assess-start-actions">
        <button type="submit" className="fill-button" disabled={grade === null || classNo === null || assessmentId === "" || checked.length === 0 || opening}>{opening ? "여는 중…" : "세션 열기"}</button>
      </div>
      {error && <p className="form-error">{error}</p>}
    </form>
  )
}

export default ClassStartPage
