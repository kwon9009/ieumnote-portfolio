import { useEffect, useState, type SubmitEvent } from "react"
import { Link, useLocation, useNavigate, useSearchParams } from "react-router"

import AssessmentChoices from "../components/AssessmentChoices"
import AssessmentSheet from "../components/AssessmentSheet"
import DrawingRecordForm from "../components/DrawingRecordForm"
import DrawingSheet from "../components/DrawingSheet"
import InterviewSheet from "../components/InterviewSheet"
import Modal from "../components/Modal"
import {
  ApiError,
  createRunCode,
  getAssessments,
  getInterviewSheet,
  getRoster,
  getSheet,
  getStudents,
  startRun,
} from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, STUDENT_LIST, useGoBack } from "../back"
import { KIND_FULL, KIND_LABEL, isDrawingKind } from "../drawing"
import StudentLabel from "../components/StudentLabel"
import { assessmentChoice, seatText, studentMatches, todayISO } from "../format"
import { RISK_LABEL } from "../labels"
import { TRIAL } from "../trial"
import type {
  AssessmentChoice,
  AssessmentListItem,
  DrawingKind,
  InterviewSheetData,
  RunMode,
  SheetLayout,
  StudentStatus,
} from "../types"

// remote는 화면 실시를 학생 기기에서 여는 것이라 서버에는 onscreen으로 저장한다
type StartMode = RunMode | "remote"

const MODES: { mode: StartMode; title: string; note?: string }[] = [
  { mode: "paper", title: "종이 실시 (회수한 응답을 입력)" },
  // 체험판 방문자는 비밀번호를 모르므로 안내가 다르다
  {
    mode: "onscreen",
    title: "화면 실시 (학생이 이 화면에서 답함)",
    note: TRIAL
      ? "끝낼 때 상담사 비밀번호 대신 '확인'만 누르면 됩니다"
      : "끝낼 때 상담사 비밀번호가 필요합니다",
  },
  {
    mode: "remote",
    title: "다른 기기에서 실시 (태블릿, 휴대폰, 옆 PC)",
    note: "6자리 코드를 학생 기기에서 칩니다",
  },
]

// 그림검사는 채점하지 않고 기록만 하므로 서버의 검사 목록에 없다
const DRAWINGS: { kind: DrawingKind; meta: string }[] = [
  { kind: "htp", meta: "집, 나무, 사람 그림" },
  { kind: "kfd", meta: "가족 그림" },
]
const DRAWING_PREFIX = "drawing:"
const PARENTS = [HOME, STUDENT_LIST, STUDENT, CASE, SCHEDULE, CLASS_SESSION] // 돌아갈 수 있는 앞 화면

// 내 담당 학생과 담당이 없는 학생. 담당이 없으면 검사를 시작할 때 내 담당이 된다
// 재학이 아니면 이름 뒤에 학적을 붙인다
type Candidate = {
  id: number
  display_code: string
  name: string
  meta: string
  status?: StudentStatus
}

// 개인 검사 화면. ?student=와 ?assessment=로 학생과 검사를 미리 고를 수 있다
// 검사는 케이스가 아니라 학생에게 붙는다. 상담 없이 검사만 하는 학생도 있다
function AssessStartPage() {
  const [searchParams] = useSearchParams()
  const preselected = searchParams.get("student")
  const preAssessment = searchParams.get("assessment") // 재검사 일정에서 왔으면 그 검사
  const navigate = useNavigate()
  const location = useLocation()
  const goBack = useGoBack(PARENTS, preselected === null ? "/students" : `/students/${preselected}`)
  const [students, setStudents] = useState<Candidate[] | null>(null) // null이면 불러오는 중
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null)
  const [studentId, setStudentId] = useState<number | null>(null)
  const [picking, setPicking] = useState(false) // 학생 목록을 펼쳤는지
  const [query, setQuery] = useState("")
  const [assessmentId, setAssessmentId] = useState("") // 고르지 않았으면 "", 그림검사면 "drawing:htp"
  const [mode, setMode] = useState<StartMode>("onscreen")
  // 학생이 종이에 답한 날. 종이 입력에서만 쓴다
  const [administeredOn, setAdministeredOn] = useState(todayISO())
  const [loadError, setLoadError] = useState("")
  const [error, setError] = useState("")
  const [starting, setStarting] = useState(false)
  const [recording, setRecording] = useState(false) // 그림검사 기록 양식을 열었는지
  const [sheet, setSheet] = useState<SheetLayout | null>(null) // 고른 검사의 인쇄용 배치표
  const [sheetError, setSheetError] = useState("")
  // 고른 검사의 면담 검사지
  const [interviewSheet, setInterviewSheet] = useState<InterviewSheetData | null>(null)
  // 면담 검사지를 받지 못한 검사
  const [interviewSheetError, setInterviewSheetError] = useState<{
    id: string
    message: string
  } | null>(null)
  const drawingKind: DrawingKind | null =
    assessmentId.startsWith(DRAWING_PREFIX) &&
    isDrawingKind(assessmentId.slice(DRAWING_PREFIX.length))
      ? (assessmentId.slice(DRAWING_PREFIX.length) as DrawingKind)
      : null
  // 종이로만 실시하는 검사
  const paperOnly = (assessments ?? []).some(
    (one) => one.id === assessmentId && !one.modes.includes("onscreen"),
  )
  useEffect(() => {
    if (paperOnly && mode !== "paper") setMode("paper")
  }, [paperOnly, mode])
  // 상담사 옆에서만 실시하는 검사. 다른 기기에서 열 수 없다
  const supervised = (assessments ?? []).some((one) => one.id === assessmentId && one.supervised)

  useEffect(() => {
    async function load() {
      try {
        // 전교생 명단을 받지 못해도 내 담당 학생으로 시작할 수 있다
        const [myStudents, roster, list] = await Promise.all([
          getStudents(),
          getRoster().catch(() => []),
          getAssessments(),
        ])
        const mineIds = new Set(myStudents.map((one) => one.id))
        const candidates: Candidate[] = [
          ...myStudents.map((one) => ({
            id: one.id,
            display_code: one.display_code,
            name: one.name,
            status: one.status,
            meta: one.latest_case ? RISK_LABEL[one.latest_case.risk_level] : "케이스 없음",
          })),
          ...roster
            .filter((one) => !one.is_mine && !mineIds.has(one.id))
            .map((one) => ({
              id: one.id,
              display_code: one.display_code,
              name: one.name,
              meta: "담당 없음",
            })),
        ]
        setStudents(candidates)
        setAssessments(list)
        if (preAssessment !== null && list.some((one) => one.id === preAssessment)) {
          setAssessmentId(preAssessment) // 쓸 수 있는 검사일 때만 고른다
        }
        if (preselected === null) {
          setPicking(true)
        } else if (candidates.some((one) => String(one.id) === preselected)) {
          setStudentId(Number(preselected))
        } else {
          setLoadError("학생을 찾을 수 없습니다.") // 다른 상담사의 학생도 없는 학생과 똑같이 알린다
        }
      } catch (err) {
        setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [preselected, preAssessment])

  // '검사지 인쇄'를 누르면 바로 인쇄 창이 열리도록 미리 받아 둔다
  const printableId =
    mode === "paper" && assessments?.find((one) => one.id === assessmentId)?.printable
      ? assessmentId
      : ""
  useEffect(() => {
    if (printableId === "") {
      return
    }
    let stale = false
    setSheetError("")
    getSheet(printableId)
      .then((layout) => {
        if (!stale) setSheet(layout)
      })
      .catch((err) => {
        if (!stale)
          setSheetError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
    return () => {
      stale = true
    }
  }, [printableId])

  const interviewSheetId =
    mode === "paper" && assessments?.find((one) => one.id === assessmentId)?.interview_sheet
      ? assessmentId
      : ""
  useEffect(() => {
    if (interviewSheetId === "") {
      return
    }
    let stale = false
    getInterviewSheet(interviewSheetId)
      .then((data) => {
        if (!stale) {
          setInterviewSheet(data)
          setInterviewSheetError(null)
        }
      })
      .catch((err) => {
        if (!stale)
          setInterviewSheetError({
            id: interviewSheetId,
            message: err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.",
          })
      })
    return () => {
      stale = true
    }
  }, [interviewSheetId])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (studentId === null) {
      return
    }
    if (drawingKind !== null) {
      setRecording(true) // 그림검사는 실시를 만들지 않고 기록 양식을 연다
      return
    }
    setError("")
    setStarting(true)
    try {
      const run = await startRun(
        studentId,
        assessmentId,
        mode === "remote" ? "onscreen" : mode,
        administeredOn,
      )
      if (mode === "remote") {
        await createRunCode(String(run.id))
        navigate(`/runs/${run.id}/code`, { replace: location.key !== "default" })
        return
      }
      // 시작 화면은 거쳐 가는 단계라 방문 기록에 남기지 않는다
      navigate(mode === "paper" ? `/runs/${run.id}/paper` : `/runs/${run.id}/take`, {
        replace: location.key !== "default",
      })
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

  const student = students.find((one) => one.id === studentId) ?? null
  const chosen = assessments.find((one) => one.id === assessmentId) ?? null
  // 학생이 옆에서 볼 수 있는 화면이라 검색어를 입력해야 목록을 보여 준다
  const searching = query.trim() !== ""
  // 이름 또는 학번("2-1"은 2학년 1반)
  const matches = searching ? students.filter((one) => studentMatches(one, query)) : []
  const choices: AssessmentChoice[] = [
    ...assessments.map(assessmentChoice),
    ...DRAWINGS.map((drawing) => ({
      id: DRAWING_PREFIX + drawing.kind,
      name: `${KIND_LABEL[drawing.kind]} 그림검사`,
      group: "그림검사",
      meta: drawing.meta,
    })),
  ]

  function pickAssessment(id: string) {
    setAssessmentId(id)
    if (mode === "remote" && assessments?.some((one) => one.id === id && one.supervised)) {
      setMode("onscreen") // 다른 기기를 골라 두었으면 화면 실시로 바꾼다
    }
  }

  return (
    <>
      <form className="assess-start" onSubmit={handleSubmit}>
        <div className="assess-start-head">
          <button type="button" className="link-button" onClick={() => goBack()}>
            ← 돌아가기
          </button>
          <h2>개인 검사</h2>
        </div>

        <fieldset className="assess-start-student">
          <legend>1. 학생</legend>
          {student !== null && !picking ? (
            <div className="picked-student">
              <span className="choice-name">
                <StudentLabel student={student} />
              </span>
              <button type="button" className="line-button" onClick={() => setPicking(true)}>
                다른 학생 선택
              </button>
            </div>
          ) : (
            <>
              <input
                type="search"
                className="student-search"
                placeholder="이름 또는 학년-반 검색"
                aria-label="이름 또는 학년-반 검색"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              {searching && matches.length === 0 && <p className="muted">찾는 학생이 없습니다.</p>}
              <div className="student-pick-list">
                {matches.map((one) => (
                  <label key={one.id} className="choice" data-selected={one.id === studentId}>
                    <input
                      type="radio"
                      name="student"
                      value={one.id}
                      checked={one.id === studentId}
                      onChange={() => setStudentId(one.id)}
                      // 이미 고른 학생을 다시 누르면 onChange가 불리지 않아 onClick에서 접는다
                      onClick={() => setPicking(false)}
                    />
                    <span className="choice-name">
                      <StudentLabel student={one} />
                    </span>
                    <span className="choice-meta">{one.meta}</span>
                  </label>
                ))}
              </div>
            </>
          )}
        </fieldset>

        <div className="assess-start-columns">
          <fieldset>
            <legend>2. 검사</legend>
            {assessments.length === 0 && <p className="muted">쓸 수 있는 검사가 없습니다.</p>}
            <AssessmentChoices choices={choices} value={assessmentId} onChange={pickAssessment} />
            {chosen?.source && <p className="choice-source">{chosen.source}</p>}
            {drawingKind !== null && (
              <p className="choice-source">
                {KIND_FULL[drawingKind]}. 그림 사진과 물은 것을 기록합니다. 채점은 없습니다.
              </p>
            )}
          </fieldset>

          <fieldset>
            <legend>{drawingKind !== null ? "3. 기록" : "3. 실시 방식"}</legend>
            {drawingKind !== null ? (
              <>
                <p className="choice-source">
                  종이에 그리게 한 뒤 '기록 시작'을 누르면 사진과 기록을 적는 창이 열립니다.
                </p>
                <button
                  type="button"
                  className="line-button assess-sheet"
                  onClick={() => window.print()}
                >
                  {KIND_LABEL[drawingKind]} 기록지 인쇄
                </button>
              </>
            ) : (
              <>
                {MODES.map((option) => (
                  <label
                    key={option.mode}
                    className="choice choice-mode"
                    data-selected={option.mode === mode}
                  >
                    <input
                      type="radio"
                      name="mode"
                      value={option.mode}
                      checked={option.mode === mode}
                      disabled={
                        (paperOnly && option.mode !== "paper") ||
                        (supervised && option.mode === "remote")
                      }
                      onChange={() => setMode(option.mode)}
                    />
                    <span className="choice-body">
                      <span className="choice-title">{option.title}</span>
                      {option.note && <span className="choice-description">{option.note}</span>}
                    </span>
                  </label>
                ))}
                {paperOnly && (
                  <p className="choice-source">
                    이 검사는 종이(면담)로만 실시합니다. 상담사가 묻고 답을 입력합니다.
                  </p>
                )}
                {supervised && (
                  <p className="choice-source">이 검사는 상담사 옆에서만 실시합니다.</p>
                )}
                {mode === "paper" && (
                  // 이 날짜가 검사 이력의 실시일이 된다. min은 서버의 EARLIEST_ADMINISTERED_ON과 같다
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
                    <span id="administered-on-hint" className="muted">
                      시작 후에는 변경할 수 없습니다
                    </span>
                    {administeredOn === "" && (
                      <span className="form-error">실시일을 입력해 주세요</span>
                    )}
                  </div>
                )}
                {mode === "paper" &&
                  chosen !== null &&
                  // 이음노트에서 인쇄한 검사지만 사진으로 읽을 수 있다
                  (chosen.printable ? (
                    <>
                      <button
                        type="button"
                        className="line-button assess-sheet"
                        disabled={sheet === null || sheet.assessment_id !== chosen.id}
                        onClick={() => window.print()}
                      >
                        {chosen.name} 검사지 인쇄
                      </button>
                      {sheetError && <span className="form-error">{sheetError}</span>}
                    </>
                  ) : chosen.interview_sheet ? (
                    <>
                      <button
                        type="button"
                        className="line-button assess-sheet"
                        disabled={
                          interviewSheet === null || interviewSheet.assessment_id !== chosen.id
                        }
                        onClick={() => window.print()}
                      >
                        {chosen.name} 검사지 인쇄
                      </button>
                      {interviewSheetError?.id === chosen.id && (
                        <span className="form-error">{interviewSheetError.message}</span>
                      )}
                    </>
                  ) : chosen.interview ? null : ( // 검사지가 없는 면담형 검사
                    <p className="muted assess-sheet">
                      {chosen.name}는 아직 인쇄용 검사지가 없습니다. 학교에서 쓰던 종이로 실시하고
                      응답을 입력하세요.
                    </p>
                  ))}
                <p className="mode-class">
                  <Link to="/assess/class">학급 검사 (컴퓨터실에서 반 전체) →</Link>
                </p>
              </>
            )}
          </fieldset>
        </div>

        <div className="assess-start-actions">
          <button
            type="submit"
            className="fill-button"
            disabled={
              student === null ||
              assessmentId === "" ||
              starting ||
              (drawingKind === null && mode === "paper" && administeredOn === "")
            }
          >
            {starting
              ? "시작하는 중…"
              : drawingKind !== null
                ? "기록 시작"
                : mode === "paper"
                  ? "응답 입력 시작"
                  : mode === "remote"
                    ? "코드 발급"
                    : "검사 모드로 시작"}
          </button>
        </div>
        {error && <p className="form-error">{error}</p>}
        {/* 인쇄할 때만 보인다(assessment-sheet.css의 .assess-sheet-print) */}
        {mode === "paper" &&
          chosen?.printable &&
          sheet !== null &&
          sheet.assessment_id === chosen.id && (
            <div className="assess-sheet-print" aria-hidden="true">
              <AssessmentSheet
                layout={sheet}
                who={
                  student === null
                    ? null
                    : {
                        name: student.name,
                        seat: seatText(student.display_code),
                        date: administeredOn,
                      }
                }
              />
            </div>
          )}
        {mode === "paper" &&
          chosen?.interview_sheet &&
          interviewSheet !== null &&
          interviewSheet.assessment_id === chosen.id && (
            <div className="assess-sheet-print" aria-hidden="true">
              <InterviewSheet
                sheet={interviewSheet}
                who={
                  student === null
                    ? null
                    : {
                        name: student.name,
                        seat: seatText(student.display_code),
                        date: administeredOn,
                      }
                }
              />
            </div>
          )}
        {drawingKind !== null && (
          <div className="assess-sheet-print" aria-hidden="true">
            <DrawingSheet kind={drawingKind} />
          </div>
        )}
      </form>
      {/* form 안에 form이 들어가지 않도록 시작 양식 밖에 둔다 */}
      {recording && drawingKind !== null && student !== null && (
        <Modal
          labelledBy="drawing-record-title"
          onClose={() => setRecording(false)}
          className="form-modal drawing-modal"
        >
          <DrawingRecordForm
            titleId="drawing-record-title"
            studentId={student.id}
            kind={drawingKind}
            onSaved={() =>
              navigate(`/students/${student.id}`, { replace: location.key !== "default" })
            }
            onCancel={() => setRecording(false)}
          />
        </Modal>
      )}
    </>
  )
}

export default AssessStartPage
