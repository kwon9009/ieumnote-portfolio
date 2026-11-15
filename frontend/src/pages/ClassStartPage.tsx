import { useEffect, useState, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, createClassSession, getAssessments, getClassSessions, getRoster } from "../api"
import type { AssessmentListItem, RosterItem, SessionBrief } from "../types"

// 학급 실시 열기 (F7, 결정 73): 반과 검사를 고르면 세션 코드가 생긴다. 컴퓨터실 PC마다 /go 에 코드를 치고 학생은 출석번호를 고른다.
// 반은 올해 명단(CSV)에 있는 것만 — 명단이 없으면 열 수 없다
function ClassStartPage() {
  const navigate = useNavigate()
  const [roster, setRoster] = useState<RosterItem[] | null>(null)
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null)
  const [sessions, setSessions] = useState<SessionBrief[]>([]) // 내가 연 세션 중 아직 열린 것
  const [grade, setGrade] = useState<number | null>(null)
  const [classNo, setClassNo] = useState<number | null>(null)
  const [assessmentId, setAssessmentId] = useState("")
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

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (grade === null || classNo === null || assessmentId === "") {
      return
    }
    setError("")
    setOpening(true)
    try {
      const session = await createClassSession({ assessment_id: assessmentId, grade, class_no: classNo })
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
              <select value={grade ?? ""} onChange={(e) => { setGrade(e.target.value === "" ? null : Number(e.target.value)); setClassNo(null) }}>
                <option value="">선택</option>
                {grades.map((one) => <option key={one} value={one}>{one}학년</option>)}
              </select>
            </label>
            <label>
              반
              <select value={classNo ?? ""} disabled={grade === null} onChange={(e) => setClassNo(e.target.value === "" ? null : Number(e.target.value))}>
                <option value="">선택</option>
                {classes.map(([no, count]) => <option key={no} value={no}>{no}반 ({count}명)</option>)}
              </select>
            </label>
          </div>
        </fieldset>
        <fieldset>
          <legend>2. 검사</legend>
          {/* 종이(면담)로만 하는 검사는 학급 실시 목록에 없다 (F18-c) */}
          {assessments.filter((assessment) => assessment.modes.includes("onscreen") && !assessment.supervised).map((assessment) => (
            <label key={assessment.id} className="choice" data-selected={assessment.id === assessmentId}>
              <input type="radio" name="assessment" value={assessment.id} checked={assessment.id === assessmentId} onChange={() => setAssessmentId(assessment.id)} />
              <span className="choice-name">{assessment.name}</span>
              <span className="choice-meta">{[assessment.topic, `${assessment.item_count}문항`, assessment.minutes && `약 ${assessment.minutes}분`].filter(Boolean).join(", ")}{assessment.has_crisis_item && <span className="badge-crisis">위기 문항 포함</span>}</span>
            </label>
          ))}
        </fieldset>
      </div>
      <div className="assess-start-actions">
        <button type="submit" className="fill-button" disabled={grade === null || classNo === null || assessmentId === "" || opening}>{opening ? "여는 중…" : "세션 열기"}</button>
      </div>
      {error && <p className="form-error">{error}</p>}
    </form>
  )
}

export default ClassStartPage
