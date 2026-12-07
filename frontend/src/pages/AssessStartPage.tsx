import { useEffect, useState, type SubmitEvent } from "react"
import { Link, useLocation, useNavigate, useSearchParams } from "react-router"

import AssessmentSheet from "../components/AssessmentSheet"
import DrawingRecordForm from "../components/DrawingRecordForm"
import DrawingSheet from "../components/DrawingSheet"
import InterviewSheet from "../components/InterviewSheet"
import Modal from "../components/Modal"
import { ApiError, createRunCode, getAssessments, getInterviewSheet, getRoster, getSheet, getStudents, startRun } from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, STUDENT_LIST, useGoBack } from "../back"
import { KIND_FULL, KIND_LABEL, isDrawingKind } from "../drawing"
import StudentLabel from "../components/StudentLabel"
import { seatText, studentMatches, todayISO } from "../format"
import { RISK_LABEL } from "../labels"
import type { AssessmentListItem, DrawingKind, InterviewSheetData, RunMode, SheetLayout } from "../types"

// 실시 방식 (DEV_FLOW 결정 5): 종이(A, 2-6)와 화면(B, 2-5). 학급(C, F7)은 반을 고르는 다른 화면(/assess/class)으로 가는 링크 한 줄
// '다른 기기에서 실시'(F6, 결정 72)는 화면 실시(onscreen)를 학생 기기에서 여는 것 — 서버의 방식은 onscreen이고, 코드 화면으로 간다
// 설명 글은 두지 않는다 — 제목이 할 일을 말하고, 상담사가 미리 알아야 할 한 가지(비밀번호 · 코드)만 note로
type StartMode = RunMode | "remote"

const MODES: { mode: StartMode; title: string; note?: string }[] = [
  { mode: "paper", title: "종이 실시 (회수한 응답을 입력)" },
  { mode: "onscreen", title: "화면 실시 (학생이 이 화면에서 답함)", note: "끝낼 때 상담사 비밀번호가 필요합니다" },
  { mode: "remote", title: "다른 기기에서 실시 (태블릿, 휴대폰, 옆 PC)", note: "6자리 코드를 학생 기기에서 칩니다" },
]

// 그림검사(HTP · KFD, F18-f, 결정 92)도 검사 목록에서 고른다 — 실시가 아니라 기록이므로 서버의 검사 목록이 아니라 여기 상수. 값은 "drawing:htp" 꼴
const DRAWINGS: { kind: DrawingKind; meta: string }[] = [
  { kind: "htp", meta: "집, 나무, 사람 그림" },
  { kind: "kfd", meta: "가족 그림" },
]
const DRAWING_PREFIX = "drawing:"
const PARENTS = [HOME, STUDENT_LIST, STUDENT, CASE, SCHEDULE, CLASS_SESSION]   // 돌아가기가 갈 수 있는 앞 화면 (F18-f)

// 고르기 목록의 한 줄: 내 담당 학생(위험도)과 담당 없는 학생('담당 없음' — 검사를 시작하면 내 학생이 된다, 결정 17). 다른 선생님의 학생은 목록에 없다(서버가 404)
type Candidate = { id: number; display_code: string; name: string; meta: string }

// 검사 시작 화면(⑩): 학생 · 검사 · 실시 방식을 고르고 시작한다 (design/AssessStart.dc.html)
// 두 길로 들어온다 — 케이스 · 학생 목록에서(/assess?student=12: 학생이 정해진 채로) / 위쪽 메뉴의 '검사 시작'(/assess: 학생부터 고른다)
// 홈의 재검사 일정에서 '검사 시작'으로 오면 ?assessment=phq_a 까지 — 검사도 고른 채로 (4-7)
// 검사는 케이스가 아니라 학생에게 붙는다 — 상담 없이 검사만 하는 학생도 있으므로 (운영 가이드의 '심리검사' 신청)
// 그림검사(HTP · KFD)를 고르면 실시 방식 대신 '기록지 인쇄'가 보이고, '기록 시작'이 기록 양식을 연다(F18-f) — 저장하면 그 학생 화면으로.
// 기록지 인쇄는 검사지와 같은 방식 — 화면에 숨겨 두고 인쇄 창에서만 찍는다. 새 탭을 열지 않는다(F18-h, 결정 94 — 2026-11-04 검사지 리뷰와 같은 규칙)
function AssessStartPage() {
  const [searchParams] = useSearchParams() // 주소의 ?student=12 부분
  const preselected = searchParams.get("student") // "12" 또는 null(메뉴로 들어옴)
  const preAssessment = searchParams.get("assessment") // 재검사 일정에서 왔으면 그 검사 (4-7)
  const navigate = useNavigate()
  const location = useLocation()
  const goBack = useGoBack(PARENTS, preselected === null ? "/students" : `/students/${preselected}`)
  const [students, setStudents] = useState<Candidate[] | null>(null) // 고를 수 있는 학생: 내 담당 + 담당 없는 학생. null = 아직 불러오는 중
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null)
  const [studentId, setStudentId] = useState<number | null>(null) // 고른 학생
  const [picking, setPicking] = useState(false) // 학생 고르기 목록을 펼쳤는가
  const [query, setQuery] = useState("") // 이름 · 학년-반 찾기 칸
  const [assessmentId, setAssessmentId] = useState("") // 고른 검사. "" = 아직 안 고름. "drawing:htp" = 그림검사
  const [mode, setMode] = useState<StartMode>("onscreen")
  const [administeredOn, setAdministeredOn] = useState(todayISO()) // 종이 입력만: 학생이 답한 날 (기본 오늘, 오늘 이후 불가)
  const [loadError, setLoadError] = useState("") // 화면을 못 불러왔을 때
  const [error, setError] = useState("") // 시작을 못 했을 때
  const [starting, setStarting] = useState(false) // 보내는 중이면 버튼을 잠근다 (같은 검사를 두 번 시작하지 않게)
  const [recording, setRecording] = useState(false) // 그림검사 기록 양식이 열려 있는가 (F18-f)
  const [sheet, setSheet] = useState<SheetLayout | null>(null) // 종이 실시의 인쇄용 검사지(배치표) — 고른 검사의 것일 때만 쓴다
  const [sheetError, setSheetError] = useState("")
  const [interviewSheet, setInterviewSheet] = useState<InterviewSheetData | null>(null) // 면담형 검사의 면담 검사지 (F23-b). 고른 검사의 것일 때만 쓴다
  const [interviewSheetError, setInterviewSheetError] = useState<{ id: string; message: string } | null>(null) // 어느 검사의 면담 검사지를 못 받았는가. 그 검사를 고른 동안만 보인다
  const drawingKind: DrawingKind | null = assessmentId.startsWith(DRAWING_PREFIX) && isDrawingKind(assessmentId.slice(DRAWING_PREFIX.length)) ? assessmentId.slice(DRAWING_PREFIX.length) as DrawingKind : null
  // 종이(면담)로만 실시하는 검사(F18-c, 결정 89)를 고르면 실시 방식을 종이로 — 화면 · 다른 기기 줄은 흐려진다
  const paperOnly = (assessments ?? []).some((one) => one.id === assessmentId && !one.modes.includes("onscreen"))
  useEffect(() => {
    if (paperOnly && mode !== "paper") setMode("paper")
  }, [paperOnly, mode])
  // 상담사 옆에서만 실시하는 검사(F23-e, P4 Screener)를 고르면 다른 기기 줄이 흐려진다. 다른 기기를 골라 둔 채였으면 고르는 순간 화면 실시로 옮긴다(아래 검사 고르기)
  const supervised = (assessments ?? []).some((one) => one.id === assessmentId && one.supervised)

  // 처음 그려진 뒤(그리고 ?student= 가 바뀌면): 내 학생 목록과 검사 목록을 함께 불러온다
  useEffect(() => {
    async function load() {
      try {
        // Promise.all : 세 요청을 동시에 보내고, 모두 끝날 때까지 기다린다. 전교생은 못 받아도 내 담당으로는 시작할 수 있어야 한다
        const [myStudents, roster, list] = await Promise.all([getStudents(), getRoster().catch(() => []), getAssessments()])
        const mineIds = new Set(myStudents.map((one) => one.id))
        const candidates: Candidate[] = [
          ...myStudents.map((one) => ({ id: one.id, display_code: one.display_code, name: one.name, meta: one.latest_case ? RISK_LABEL[one.latest_case.risk_level] : "케이스 없음" })),
          ...roster.filter((one) => one.counselor_name === null && !mineIds.has(one.id))
            .map((one) => ({ id: one.id, display_code: one.display_code, name: one.name, meta: "담당 없음" })),
        ]
        setStudents(candidates)
        setAssessments(list)
        if (preAssessment !== null && list.some((one) => one.id === preAssessment)) {
          setAssessmentId(preAssessment) // 재검사 일정의 검사 — 쓸 수 있는 검사일 때만 (아니면 그냥 고르게 둔다)
        }
        if (preselected === null) {
          setPicking(true) // 메뉴로 들어왔다 — 학생부터 고른다
        } else if (candidates.some((one) => String(one.id) === preselected)) {
          setStudentId(Number(preselected))
        } else {
          setLoadError("학생을 찾을 수 없습니다.") // 없는 학생이든 남의 학생이든 똑같이 (서버의 404와 같은 원칙)
        }
      } catch (err) {
        setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [preselected, preAssessment])

  // 종이 실시에서 인쇄용 검사지가 있는 검사를 고르면 배치표를 받아 둔다 — '검사지 인쇄'가 이 화면에서 바로 인쇄 창을 연다(2026-11-04 리뷰: 새 탭 없이)
  const printableId = mode === "paper" && assessments?.find((one) => one.id === assessmentId)?.printable ? assessmentId : ""
  useEffect(() => {
    if (printableId === "") {
      return
    }
    let stale = false
    setSheetError("")
    getSheet(printableId)
      .then((layout) => { if (!stale) setSheet(layout) })
      .catch((err) => { if (!stale) setSheetError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => { stale = true }
  }, [printableId])

  // 면담 검사지가 있는 검사(P4 Screener)를 고르면 검사지에 찍을 것을 받아 둔다 (F23-b). 위의 검사지와 같은 방식이다: '검사지 인쇄'가 이 화면에서 바로 인쇄 창을 연다
  const interviewSheetId = mode === "paper" && assessments?.find((one) => one.id === assessmentId)?.interview_sheet ? assessmentId : ""
  useEffect(() => {
    if (interviewSheetId === "") {
      return
    }
    let stale = false
    getInterviewSheet(interviewSheetId)
      .then((data) => { if (!stale) { setInterviewSheet(data); setInterviewSheetError(null) } })
      .catch((err) => { if (!stale) setInterviewSheetError({ id: interviewSheetId, message: err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다." }) })
    return () => { stale = true }
  }, [interviewSheetId])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (studentId === null) {
      return
    }
    if (drawingKind !== null) {
      setRecording(true) // 그림검사: 서버에 실시를 만들지 않는다 — 기록 양식을 열고, 저장하면 학생 화면으로 (F18-f)
      return
    }
    setError("")
    setStarting(true)
    try {
      const run = await startRun(studentId, assessmentId, mode === "remote" ? "onscreen" : mode, administeredOn) // 학생 · 검사 · 방식 (+ 종이면 실시일). 시작 시각은 서버가
      if (mode === "remote") {
        await createRunCode(String(run.id)) // 코드를 만들고 코드 화면으로 (F6)
        navigate(`/runs/${run.id}/code`, { replace: location.key !== "default" })
        return
      }
      // 종이(A)면 상담사의 응답 입력 화면(2-6)으로, 화면(B)이면 학생 검사 화면(⑦)으로.
      // replace : 시작 화면은 거쳐 가는 단계 — 다음 화면의 '← 돌아가기'와 '이 실시 지우기'(4-2-c) 뒤의 이동이 케이스 · 학생 화면으로 바로 가게.
      // 주소를 직접 쳐서 연 첫 페이지면(앞 항목이 없으면) 그대로 둔다
      navigate(mode === "paper" ? `/runs/${run.id}/paper` : `/runs/${run.id}/take`, { replace: location.key !== "default" })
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
  const chosen = assessments.find((one) => one.id === assessmentId) ?? null // 고른 검사 — 종이 실시면 인쇄용 검사지가 있는지 본다 (F8)
  // 이름이나 학년-반을 쳐야 목록이 나온다 (F22-e, 요구 사항 2026-11-13). 학생이 옆에서 볼 수 있는 화면이라 처음부터 이름을 늘어놓지 않는다
  const searching = query.trim() !== ""
  const matches = searching ? students.filter((one) => studentMatches(one, query)) : [] // 이름 또는 자리('2-1' = 2학년 1반)

  return (
    <>
    <form className="assess-start" onSubmit={handleSubmit}>
      <div className="assess-start-head">
        <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
        <h2>검사 시작</h2>
      </div>

      {/* fieldset + legend : 라디오 묶음에 이름을 붙인다 — 화면 낭독기가 "1 · 학생"이라고 읽는다 */}
      <fieldset className="assess-start-student">
        <legend>1. 학생</legend>
        {student !== null && !picking ? (
          <div className="picked-student">
            <span className="choice-name"><StudentLabel student={student} /></span>
            <button type="button" className="line-button" onClick={() => setPicking(true)}>다른 학생 선택</button>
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
                    // 접기는 onClick에서: 이미 고른 학생을 다시 누르면 값이 그대로라 onChange가 불리지 않는다
                    onClick={() => setPicking(false)}
                  />
                  <span className="choice-name"><StudentLabel student={one} /></span>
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
          {assessments.map((assessment) => (
            <label key={assessment.id} className="choice" data-selected={assessment.id === assessmentId}>
              <input
                type="radio"
                name="assessment"
                value={assessment.id}
                checked={assessment.id === assessmentId}
                onChange={() => {
                  setAssessmentId(assessment.id)
                  if (assessment.supervised && mode === "remote") setMode("onscreen") // 상담사 옆에서만 실시하는 검사는 다른 기기에서 열 수 없다 (F23-e)
                }}
              />
              <span className="choice-name">{assessment.name}</span>
              <span className="choice-meta">
                {/* 예: "우울, 9문항, 약 5분" — 없는 칸은 빼고 잇는다 */}
                {[assessment.topic, `${assessment.item_count}문항`, assessment.minutes && `약 ${assessment.minutes}분`, !assessment.builtin && "등록 검사"]
                  .filter(Boolean).join(", ")}
                {/* 표시는 설명 글 끝에 붙어 같이 흐른다 (F22-f): 좁은 칸에서 표시만 따로 한 줄을 쓰지 않게 */}
                {assessment.has_crisis_item && <span className="badge-crisis">위기 문항 포함</span>}
              </span>
            </label>
          ))}
          {/* 그림검사 (F18-f): 채점이 아니라 기록 — 고르면 아래 실시 방식 대신 기록지 인쇄가 보인다 */}
          {DRAWINGS.map((drawing) => (
            <label key={drawing.kind} className="choice choice-drawing" data-selected={assessmentId === DRAWING_PREFIX + drawing.kind}>
              <input
                type="radio"
                name="assessment"
                value={DRAWING_PREFIX + drawing.kind}
                checked={assessmentId === DRAWING_PREFIX + drawing.kind}
                onChange={() => setAssessmentId(DRAWING_PREFIX + drawing.kind)}
              />
              <span className="choice-name">{KIND_LABEL[drawing.kind]} 그림검사</span>
              <span className="choice-meta">{drawing.meta}</span>
            </label>
          ))}
          {/* 고른 검사의 출처 · 사용 조건 한 줄 (F18-b, 결정 88) — 공개 검사는 출처를 함께 보인다 */}
          {chosen?.source && <p className="choice-source">{chosen.source}</p>}
          {drawingKind !== null && <p className="choice-source">{KIND_FULL[drawingKind]}. 그림 사진과 물은 것을 기록합니다. 채점은 없습니다.</p>}
        </fieldset>

        <fieldset>
          <legend>{drawingKind !== null ? "3. 기록" : "3. 실시 방식"}</legend>
          {drawingKind !== null ? (
            // 그림검사: 종이에 그리게 한 뒤 기록한다 — 손으로 적을 기록지(자체 양식, F18-c)는 이 화면에서 바로 인쇄 창(아래 .assess-sheet-print에 숨겨 둔 기록지만 찍힌다)
            <>
              <p className="choice-source">종이에 그리게 한 뒤 '기록 시작'을 누르면 사진과 기록을 적는 창이 열립니다.</p>
              <button type="button" className="line-button assess-sheet" onClick={() => window.print()}>{KIND_LABEL[drawingKind]} 기록지 인쇄</button>
            </>
          ) : (
            <>
          {MODES.map((option) => (
            <label key={option.mode} className="choice choice-mode" data-selected={option.mode === mode}>
              <input
                type="radio"
                name="mode"
                value={option.mode}
                checked={option.mode === mode}
                disabled={(paperOnly && option.mode !== "paper") || (supervised && option.mode === "remote")}
                onChange={() => setMode(option.mode)}
              />
              <span className="choice-body">
                <span className="choice-title">{option.title}</span>
                {option.note && <span className="choice-description">{option.note}</span>}
              </span>
            </label>
          ))}
          {paperOnly && <p className="choice-source">이 검사는 종이(면담)로만 실시합니다. 상담사가 묻고 답을 입력합니다.</p>}
          {supervised && <p className="choice-source">이 검사는 상담사 옆에서만 실시합니다.</p>}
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
              <span id="administered-on-hint" className="muted">시작 후에는 바꿀 수 없습니다</span>
              {administeredOn === "" && <span className="form-error">실시일을 입력해 주세요</span>}
            </div>
          )}
          {mode === "paper" && chosen !== null && (
            // 인쇄용 검사지 (F8, 결정 29): 이음노트가 인쇄한 검사지만 사진으로 읽는다. 이 화면에서 바로 인쇄 창을 연다 — 고른 학생 · 실시일이 검사지에 채워지고, 학생이 없으면 빈 양식
            chosen.printable ? (
              <>
                <button type="button" className="line-button assess-sheet" disabled={sheet === null || sheet.assessment_id !== chosen.id} onClick={() => window.print()}>{chosen.name} 검사지 인쇄</button>
                {sheetError && <span className="form-error">{sheetError}</span>}
              </>
            ) : chosen.interview_sheet ? (
              // 면담 검사지 (F23-b): 상담사가 종이로 뽑아 묻고 손으로 적은 뒤 '응답 입력 시작'으로 옮긴다. 학생을 골랐으면 이름과 실시일이 채워지고, 없으면 빈 양식
              <>
                <button type="button" className="line-button assess-sheet" disabled={interviewSheet === null || interviewSheet.assessment_id !== chosen.id} onClick={() => window.print()}>{chosen.name} 검사지 인쇄</button>
                {interviewSheetError?.id === chosen.id && <span className="form-error">{interviewSheetError.message}</span>}
              </>
            ) : chosen.interview ? null : (   // 검사지가 없는 면담형 검사(F23-a)는 뽑을 종이가 없다. 위의 한 줄로 충분하다
              <p className="muted assess-sheet">{chosen.name}는 아직 인쇄용 검사지가 없습니다. 학교에서 쓰던 종이로 실시하고 응답을 입력하세요.</p>
            )
          )}
          {/* 학급 실시(방식 C, F7): 학생이 아니라 반을 고르므로 다른 화면 — 여기선 가는 길만 */}
          <p className="mode-class"><Link to="/assess/class">학급 실시 (컴퓨터실에서 반 전체) →</Link></p>
            </>
          )}
        </fieldset>
      </div>

      <div className="assess-start-actions">
        {/* 단추 위 안내 · '취소' · 바닥글은 두지 않는다 — 제목과 단추가 할 일을 말한다 (4-2-d) */}
        <button type="submit" className="fill-button" disabled={student === null || assessmentId === "" || starting || (drawingKind === null && mode === "paper" && administeredOn === "")}>
          {starting ? "시작하는 중…" : drawingKind !== null ? "기록 시작" : mode === "paper" ? "응답 입력 시작" : mode === "remote" ? "코드 발급" : "검사 모드로 시작"}
        </button>
      </div>
      {error && <p className="form-error">{error}</p>}
      {/* 인쇄에만 찍히는 검사지 — 화면에선 숨긴다(index.css .assess-sheet-print). 학생을 골랐으면 이름 · 학년/반 · 실시일을 채워서 */}
      {mode === "paper" && chosen?.printable && sheet !== null && sheet.assessment_id === chosen.id && (
        <div className="assess-sheet-print" aria-hidden="true">
          <AssessmentSheet layout={sheet} who={student === null ? null : { name: student.name, seat: seatText(student.display_code), date: administeredOn }} />
        </div>
      )}
      {/* 면담 검사지 (F23-b): 검사지와 같은 자리에 숨겨 두고 인쇄 창에서만 찍는다 */}
      {mode === "paper" && chosen?.interview_sheet && interviewSheet !== null && interviewSheet.assessment_id === chosen.id && (
        <div className="assess-sheet-print" aria-hidden="true">
          <InterviewSheet sheet={interviewSheet} who={student === null ? null : { name: student.name, seat: seatText(student.display_code), date: administeredOn }} />
        </div>
      )}
      {/* 그림검사 기록지 — 검사지와 같은 자리에 숨겨 두고 인쇄 창에서만 찍는다. 새 탭을 열지 않는다 (F18-h, 결정 94) */}
      {drawingKind !== null && (
        <div className="assess-sheet-print" aria-hidden="true">
          <DrawingSheet kind={drawingKind} />
        </div>
      )}
    </form>
    {/* 그림검사 기록 양식 (F18-d, F18-f): 시작 화면의 form 밖에 — 양식 안의 form이 겹치지 않게. 저장하면 그 학생 화면으로(케이스가 있으면 케이스 화면이 받는다) */}
    {recording && drawingKind !== null && student !== null && (
      <Modal labelledBy="drawing-record-title" onClose={() => setRecording(false)} className="form-modal drawing-modal">
        <DrawingRecordForm
          titleId="drawing-record-title"
          studentId={student.id}
          kind={drawingKind}
          onSaved={() => navigate(`/students/${student.id}`, { replace: location.key !== "default" })}
          onCancel={() => setRecording(false)}
        />
      </Modal>
    )}
    </>
  )
}

export default AssessStartPage
