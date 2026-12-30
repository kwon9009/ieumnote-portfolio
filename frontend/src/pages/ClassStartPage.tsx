import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, createClassSession, getAssessments, getClassSessions, getRoster } from "../api"
import AssessmentChoices from "../components/AssessmentChoices"
import { assessmentChoice } from "../format"
import type { AssessmentListItem, RosterItem, SessionBrief } from "../types"

// 반과 검사를 골라 학급 세션을 만든다. 학생은 /go에서 코드를 넣고 출석번호를 고른다
// 올해 명단에 있는 반만 고를 수 있고, 체크를 푼 학생은 번호 목록에 나오지 않는다
function ClassStartPage() {
  const navigate = useNavigate()
  const [roster, setRoster] = useState<RosterItem[] | null>(null)
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null)
  const [sessions, setSessions] = useState<SessionBrief[]>([]) // 내가 연 세션 중 아직 닫지 않은 것
  const [grade, setGrade] = useState<number | null>(null)
  const [classNo, setClassNo] = useState<number | null>(null)
  const [assessmentId, setAssessmentId] = useState("")
  const [unchecked, setUnchecked] = useState<number[]>([]) // 체크를 푼 학생의 id
  const everyone = useRef<HTMLInputElement>(null) // '전체' 체크 상자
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
      .catch((err) =>
        setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."),
      )
  }, [])

  // 일부만 체크했을 때의 가로줄(indeterminate)은 속성으로 줄 수 없어 DOM에 직접 넣는다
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
      // 모두 체크했으면 student_ids를 보내지 않는다(반 전체)
      const session = await createClassSession({
        assessment_id: assessmentId,
        grade,
        class_no: classNo,
        ...(checked.length < members.length ? { student_ids: checked.map((one) => one.id) } : {}),
      })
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
        <Link to="/assess">← 개인 검사로</Link>
      </section>
    )
  }
  if (roster === null || assessments === null) {
    return <p className="muted">불러오는 중…</p>
  }

  // 학년별 반과 인원
  const classesOf = new Map<number, Map<number, number>>()
  for (const one of roster) {
    const byClass = classesOf.get(one.grade) ?? new Map<number, number>()
    byClass.set(one.class_no, (byClass.get(one.class_no) ?? 0) + 1)
    classesOf.set(one.grade, byClass)
  }
  const grades = [...classesOf.keys()].sort((a, b) => a - b)
  const classes =
    grade === null
      ? []
      : [...(classesOf.get(grade) ?? new Map<number, number>()).entries()].sort(
          (a, b) => a[0] - b[0],
        )
  const numberOf = (one: RosterItem) => Number(one.display_code.split("-")[2])
  const members =
    grade === null || classNo === null
      ? []
      : roster
          .filter((one) => one.grade === grade && one.class_no === classNo)
          .sort((a, b) => numberOf(a) - numberOf(b))
  const checked = members.filter((one) => !unchecked.includes(one.id))

  return (
    <form className="assess-start class-start" onSubmit={handleSubmit}>
      <div className="assess-start-head">
        <Link to="/assess" className="link-button">
          ← 개인 검사로
        </Link>
        <h2>학급 검사</h2>
      </div>
      <p className="muted">
        PC마다 <b>{window.location.origin}/go</b> 에 세션 코드를 입력하고, 학생은 출석번호를
        선택합니다.
      </p>
      {sessions.length > 0 && (
        <div className="class-open">
          <h3>진행 중인 학급 실시</h3>
          <ul>
            {sessions.map((one) => (
              <li key={one.id}>
                <Link to={`/class/${one.id}`}>
                  {one.label} {one.assessment_name}
                </Link>{" "}
                <span className="muted">
                  제출 {one.done} / {one.total}, 코드 {one.code.slice(0, 3)} {one.code.slice(3)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="assess-start-columns">
        <fieldset>
          <legend>1. 반</legend>
          {grades.length === 0 && (
            <p className="muted">
              올해 명단이 없습니다. 학생 등록에서 명단(CSV)을 먼저 업로드해 주세요.
            </p>
          )}
          <div className="class-pick">
            <label>
              학년
              <select
                value={grade ?? ""}
                onChange={(e) => {
                  setGrade(e.target.value === "" ? null : Number(e.target.value))
                  setClassNo(null)
                  setUnchecked([])
                }}
              >
                <option value="">선택</option>
                {grades.map((one) => (
                  <option key={one} value={one}>
                    {one}학년
                  </option>
                ))}
              </select>
            </label>
            <label>
              반
              <select
                value={classNo ?? ""}
                disabled={grade === null}
                onChange={(e) => {
                  setClassNo(e.target.value === "" ? null : Number(e.target.value))
                  setUnchecked([])
                }}
              >
                <option value="">선택</option>
                {classes.map(([no, count]) => (
                  <option key={no} value={no}>
                    {no}반 ({count}명)
                  </option>
                ))}
              </select>
            </label>
          </div>
          {members.length > 0 && (
            <div className="class-members" role="group" aria-labelledby="class-members-title">
              <div className="class-members-head">
                <span id="class-members-title" className="class-members-title">
                  학생
                </span>
                <label className="class-member class-member-all">
                  <input
                    ref={everyone}
                    type="checkbox"
                    aria-controls="class-members-list"
                    checked={checked.length === members.length}
                    data-some={checked.length > 0 && checked.length < members.length}
                    onChange={(e) =>
                      setUnchecked(e.target.checked ? [] : members.map((one) => one.id))
                    }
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
                      onChange={(e) =>
                        setUnchecked((ids) =>
                          e.target.checked ? ids.filter((id) => id !== one.id) : [...ids, one.id],
                        )
                      }
                    />
                    <span>
                      {numberOf(one)}번 {one.name}
                    </span>
                  </label>
                ))}
              </div>
            </div>
          )}
        </fieldset>
        <fieldset>
          <legend>2. 검사</legend>
          {/* 종이로만 실시하는 검사는 학급 검사에 나오지 않는다 */}
          <AssessmentChoices
            choices={assessments
              .filter(
                (assessment) => assessment.modes.includes("onscreen") && !assessment.supervised,
              )
              .map(assessmentChoice)}
            value={assessmentId}
            onChange={setAssessmentId}
          />
        </fieldset>
      </div>
      <div className="assess-start-actions">
        <button
          type="submit"
          className="fill-button"
          disabled={
            grade === null ||
            classNo === null ||
            assessmentId === "" ||
            checked.length === 0 ||
            opening
          }
        >
          {opening ? "여는 중…" : "세션 열기"}
        </button>
      </div>
      {error && <p className="form-error">{error}</p>}
    </form>
  )
}

export default ClassStartPage
