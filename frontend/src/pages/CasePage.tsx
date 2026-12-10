import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useNavigate, useParams, useSearchParams } from "react-router"

import { CLASS_SESSION, HOME, RESULT, SCHEDULE, STUDENT_LIST, useGoBack } from "../back"
import { ApiError, discardNote, getCase, getStudentRuns, getStudentSchedule, restoreNote, updateCase, updateSchedule } from "../api"
import Pager from "../components/Pager"
import { pageCount } from "../paging"
import CaseSheet from "../components/CaseSheet"
import Clamp from "../components/Clamp"
import ConcernTag from "../components/ConcernTag"
import ConsentTag from "../components/ConsentTag"
import StatusTag from "../components/StatusTag"
import Formulation from "../components/Formulation"
import NoteForm from "../components/NoteForm"
import NoteGap from "../components/NoteGap"
import LogForm, { type LogTarget } from "../components/LogForm"
import Modal from "../components/Modal"
import PrintRange from "../components/PrintRange"
import { confirmLeave, useDraft } from "../draft"
import StudentInfo from "../components/StudentInfo"
import { clockText, dateText, nowISO, timeText, todayISO } from "../format"
import RunHistory from "../components/RunHistory"
import { CASE_SHEET_TITLE, FORMULATION_FIELDS, NOTE_HEAD_LABEL, NOTE_KIND_LABEL, NOTE_METHOD_LABEL, RISK_LABEL, SCHEDULE_KIND_LABEL, STATUS_LABEL, TRANSCRIPT_LINK_LABEL } from "../labels"
import type { CaseDetail, CaseUpdate, NoteOut, PrintSpan, RiskLevel, ScheduleItemOut, ScheduleStatus } from "../types"

const NOTES_PAGE = 10 // 상담일지는 열 건씩 쪽으로 (F18-g) — 회기 전에 다시 읽는 것은 지난 몇 번이고, 긴 상담도 화면이 끝없이 길어지지 않게. 쪽 번호는 목록 아래(Pager)

// 케이스 상세 화면: 학생 · 위험도 · 상태, 상담일지(최신순), 그 학생의 검사 이력. 화면 폭 1200px 이상이면 이름 줄 아래를 2단(두 열)으로 —
// 왼쪽 열은 이 케이스(상태 · 다음 일정 · 일지), 오른쪽 열은 이 학생의 검사 이력 · 추이. 화면 순서는 코드 순서 그대로 (F4-4-b, 결정 26)
// 위험도 · 상태는 머리에서 고르면 바로 저장되고, 종결도 여기서 한다 (4-5). 종결한 케이스는 읽기만 — 다시 온 학생은 새로 접수
// 케이스마다 새로 그린다(key) — '다시 접수'로 /cases/A → /cases/B로 갈 때 옛 화면의 상태(잠금 · 열어 둔 칸 · 옛 내용)가 남지 않게 (4-5 검토)
const CASE_PARENTS = [HOME, STUDENT_LIST, SCHEDULE, RESULT, CLASS_SESSION]   // 돌아가기가 갈 수 있는 앞 화면 (F18-f)

function CasePage() {
  const { caseId = "" } = useParams() // 주소 /cases/:caseId의 값 (글자). 타입상 없을 수도 있어서 빈 글자로 채워 둔다
  return <CaseView key={caseId} caseId={caseId} />
}

function CaseView({ caseId }: { caseId: string }) {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const scheduleId = searchParams.get("schedule") // 홈의 일정에서 '일지 쓰기'로 왔으면 그 일정 번호 — 일지를 저장하면 완료로 바꾼다 (4-7)
  const scheduleAt = searchParams.get("at") // 그 일정의 시각 — 새 일지의 상담 일시로
  const kindParam = searchParams.get("kind")
  const noteKind = kindParam === "guardian" || kindParam === "teacher" || kindParam === "other" ? kindParam : undefined // 일정의 관계가 일지의 관계로 (4-10 · 결정 64)
  const [detail, setDetail] = useState<CaseDetail | null>(null) // null = 아직 불러오는 중
  const [editingStudent, setEditingStudent] = useState(false) // '학생 정보' 칸이 열려 있는가 (4-9-d)
  const [error, setError] = useState("")
  const [reloadCount, setReloadCount] = useState(0) // 일지를 저장할 때마다 1씩 늘려서, 아래 효과가 다시 케이스를 불러오게 한다
  const [saveError, setSaveError] = useState("") // 위험도 · 상태 · 종결이 실패한 이유
  const [busy, setBusy] = useState(false) // 저장하는 동안 고르기 · 단추를 잠근다
  const [closing, setClosing] = useState(false) // 종결 창을 열었는가
  const [logOpen, setLogOpen] = useState(false) // '상담일지 추가' 창을 열었는가 (결정 69 — 양식은 창으로, 화면이 길어지지 않게)
  const [upcoming, setUpcoming] = useState<ScheduleItemOut[] | null>(null) // 이 학생의 앞으로 잡힌 일정 (가까운 순). null = 아직
  const [scheduleCount, setScheduleCount] = useState(0) // 일정을 잡거나 취소할 때마다 1씩 — 다음 일정을 다시 받는다
  const [upcomingError, setUpcomingError] = useState("") // 다음 일정을 못 받아 왔거나 취소가 실패한 이유 — '없음'으로 보이면 겹쳐 잡을 수 있어 따로 보인다
  const [notesPage, setNotesPage] = useState(0) // 상담일지 쪽 (0부터)
  const [printSpan, setPrintSpan] = useState<PrintSpan>(null) // 인쇄 창에서 고른 기간 (F22-j). null이면 전부
  const [printFormulation, setPrintFormulation] = useState(true) // 인쇄 창의 '사례개념화 포함' (F22-j). 서류에만 적용된다
  const [revealId, setRevealId] = useState<number | null>(null) // 방금 저장 · 되살린 일지 — 다른 쪽에 있으면(옛 날짜) 그 쪽을 보인다: 저장한 일지가 뒤쪽에 숨지 않게. 쪽을 넘기면 푼다
  const notesTop = useRef<HTMLDivElement>(null)

  // 처음 그려진 뒤, 그리고 reloadCount가 바뀔 때마다: 그 케이스를 다시 불러온다 (caseId가 바뀌면 부품 자체가 새로 그려진다)
  useEffect(() => {
    async function loadCase() {
      try {
        setDetail(await getCase(caseId))
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    loadCase()
  }, [caseId, reloadCount])

  // 케이스를 받은 뒤(그리고 일정을 잡거나 취소한 뒤): 이 학생의 다음 일정 (4-6)
  const studentId = detail?.student.id
  useEffect(() => {
    if (studentId === undefined) {
      return
    }
    getStudentSchedule(studentId)
      .then((items) => { setUpcoming(items); setUpcomingError("") })
      .catch((err) => setUpcomingError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [studentId, scheduleCount])

  // 다음 일정의 취소 · 완료: 모레 이후 일정은 홈의 오늘 · 내일에 안 보이니 여기서 바로 되돌릴 수 있어야 한다. 완료는 시각이 지난 것에만 (4-6 · 4-7)
  async function changeSchedule(item: ScheduleItemOut, status: ScheduleStatus) {
    if (status === "cancelled" && !window.confirm("이 일정을 취소할까요?")) {
      return
    }
    setUpcomingError("") // 다시 누르면 지난 실패 문구는 지운다 (홈과 같은 규칙)
    try {
      await updateSchedule(item.id, { status })
      setScheduleCount((count) => count + 1)
    } catch (err) {
      setUpcomingError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  // 일지를 쓰거나 고치거나 지운 뒤: 케이스를 다시 불러오게 한다
  function reload() {
    setReloadCount(reloadCount + 1)
  }

  // 고치거나 되살린 일지: 다시 불러오고, 그 일지가 다른 쪽에 있으면 그 쪽을 보인다
  function noteChanged(noteId: number) {
    setRevealId(noteId)
    reload()
  }

  // 종결한 상담에서 새 일지를 저장한 뒤 (결정 65): 학생 본인 일지였으면 새 상담이 열렸으니 그 화면으로, 아니면(보호자 · 교사) 그대로
  async function restarted() {
    try {
      const runs = await getStudentRuns(detail?.student.id ?? "")
      if (runs.student.case_id !== null && runs.student.case_id !== detail?.id) {
        navigate(`/cases/${runs.student.case_id}`, { replace: true })
        return
      }
    } catch {
      // 못 받아 와도 아래에서 다시 불러온다
    }
    setSearchParams({}, { replace: true })
    reload()
  }

  // 상담일지 추가 양식이 저장한 뒤 (결정 64): 일정에 붙인 일지면 noteSaved, 새 일정(과 일지)이면 케이스와 다음 일정을 다시 받는다
  function logSaved(result: { item: ScheduleItemOut | null; note: NoteOut | null }) {
    if (result.note) {
      noteSaved(result.note)
      return
    }
    if (result.item?.note_id) {
      noteChanged(result.item.note_id)
    } else {
      reload()
    }
    setScheduleCount((count) => count + 1)
  }

  // 상담일지 창 닫기 (결정 69): 적던 글은 창(Modal)과 취소 버튼이 먼저 묻는다(draft.ts). 홈의 ?schedule= 로 열렸으면 주소도 비운다
  function closeLog() {
    setLogOpen(false)
    if (scheduleId !== null) {
      setSearchParams({}, { replace: true })
    }
  }

  // 새 일지를 저장한 뒤: 홈의 일정에서 '일지 쓰기'로 왔으면 그 일정을 완료로 — 홈 '지난 일정'에서 빠진다. 주소의 ?schedule= 은 한 번만 쓴다 (4-7)
  async function noteSaved(saved: NoteOut) {
    noteChanged(saved.id)
    if (scheduleId === null) {
      return
    }
    setSearchParams({}, { replace: true })
    setScheduleCount((count) => count + 1)   // 일지가 그 일정에 붙어 완료가 됐다(결정 64, NoteForm이 일정 주소로 저장) — 다음 일정 목록을 다시 받는다
  }

  // 돌아가기(F18-f, back.ts): 거쳐 온 홈 · 학생 목록 · 일정 · 결과 화면으로, 그 밖의 화면에서 왔거나 앞 화면을 모르면 학생 목록으로. 학생 화면은 케이스가 있으면 여기로 넘기므로 부모가 아니다
  const goBack = useGoBack(CASE_PARENTS, "/students")

  // 위험도 · 상태 · 종결: 서버가 돌려준 케이스로 화면을 바꾼다. 성공했는지 돌려준다 (종결 칸을 닫을지 정하려고)
  async function change(changes: CaseUpdate): Promise<boolean> {
    setSaveError("")
    setBusy(true)
    try {
      setDetail(await updateCase(caseId, changes))
      return true
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      return false
    } finally {
      setBusy(false)
    }
  }

  if (error) {
    return (
      <section>
        <p className="form-error">{error}</p>
        <Link to="/students">← 학생 목록으로</Link>
      </section>
    )
  }
  if (detail === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const closed = detail.status === "closed"
  const sessions = detail.notes.filter((note) => note.kind === "student" && !note.pre_intake) // 회기 번호는 학생 회기만 센다 (4-10) — 접수 전 기록(F9-a2-①b)은 회기가 아니다. 목록은 최신순
  const lastSessionAt = detail.notes.find((note) => note.kind === "student")?.held_at ?? null // 마지막으로 학생과 상담한 일시(접수 전 기록도 학생과 했으면) — 관심군의 'N일 전' (F9-a2-②)
  const revealIndex = revealId === null ? -1 : detail.notes.findIndex((note) => note.id === revealId) // 방금 저장 · 되살린 일지의 자리 (없으면 -1)
  const notesCount = pageCount(detail.notes.length, NOTES_PAGE)
  const notesNow = Math.min(revealIndex >= 0 ? Math.floor(revealIndex / NOTES_PAGE) : notesPage, notesCount - 1) // 보이는 쪽 — 쪽이 없어졌으면 마지막 쪽
  const target: LogTarget | undefined = scheduleId === null ? undefined : { id: Number(scheduleId), starts_at: scheduleAt ?? nowISO(), relation: noteKind ?? "student" } // 홈 · 일정 화면의 '상담일지 작성'에서 왔으면 그 일정

  return (
    <section className="case case-wide">
      <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
      {/* 인쇄할 때만 나오는 서류 (F22-h): 화면에는 보이지 않는다. 종이에는 아래의 화면 대신 이 양식과 검사 이력의 표가 찍힌다 */}
      <CaseSheet student={detail.student} detail={detail} upcoming={upcoming} notes={detail.notes} sessions={sessions} span={printSpan} formulation={printFormulation} />

      <div className="case-head">
        <h2>{detail.student.name}</h2>
        <span className="muted student-seat">{detail.student.display_code}</span>
        <StatusTag student={detail.student} />
        {detail.case_no && <span className="muted case-no">{detail.case_no}</span>}  {/* 고유번호 (결정 65) — 나이스 상담제목 · 서식에 쓴다 */}
        <ConcernTag student={detail.student} />
        <NoteGap student={detail.student} lastNoteAt={lastSessionAt} today={todayISO()} full />
        <ConsentTag student={detail.student} />
        <button type="button" className="line-button student-info-button" aria-expanded={editingStudent} onClick={() => setEditingStudent((open) => !open)}>학생 정보</button>
        {/* 사례개념화를 적어 둔 케이스만 인쇄 창에서 '사례개념화 포함'을 고른다 */}
        <PrintRange seal={CASE_SHEET_TITLE} onSpan={setPrintSpan} onFormulation={FORMULATION_FIELDS.some(([key]) => (detail.formulation?.[key] ?? "").trim() !== "") ? setPrintFormulation : undefined} />
        {closed ? (
          <span className="risk" data-risk={detail.risk_level}>{RISK_LABEL[detail.risk_level]}</span>
        ) : (
          // 위험도: 고르면 바로 저장 — 고르는 것이 곧 기록. 색은 뱃지와 같다 (.risk[data-risk])
          <select
            className="risk risk-select"
            data-risk={detail.risk_level}
            value={detail.risk_level}
            aria-label="위험도"
            disabled={busy}
            onChange={(e) => change({ risk_level: e.target.value as RiskLevel })}
          >
            {(Object.keys(RISK_LABEL) as RiskLevel[]).map((level) => (
              <option key={level} value={level}>{RISK_LABEL[level]}</option>
            ))}
          </select>
        )}
        <Link className="fill-button start-assessment" to={`/assess?student=${detail.student.id}`}>검사 시작</Link>
      </div>
      {editingStudent && (
        // 학생 정보 (4-9-d): 이름 · 자리 · 생년월일 · 관심군 — 학생의 것이라 종결한 상담에서도 고칠 수 있다. 창으로 연다 (결정 69)
        <Modal labelledBy="student-info-title" onClose={() => setEditingStudent(false)} className="form-modal">
          <StudentInfo
            titleId="student-info-title"
            studentId={detail.student.id}
            onSaved={(saved) => { setDetail((current) => (current === null ? current : { ...current, student: { ...current.student, ...saved } })); setEditingStudent(false) }}
            onChanged={(saved) => setDetail((current) => (current === null ? current : { ...current, student: { ...current.student, ...saved } }))}
            onClose={() => setEditingStudent(false)}
          />
        </Modal>
      )}
      {/* 이름 줄 아래: 화면 폭 1200px 이상이면 2단(index.css .case-columns). 좁으면 감싸는 div가 없는 것과 같다(1단) */}
      <div className="case-columns">
        <div className="case-main">
          <p className="muted case-meta">
            {/* 상태는 진행중과 종결뿐 (결정 65, 다른 상담 도구와 같다). 종결은 되돌릴 수 없어서 칸을 열어 한 번 더 묻는다 */}
            {closed ? (
              <>
                {STATUS_LABEL.closed}, {dateText(detail.opened_at, todayISO())} 시작
                {detail.closed_at && <>, {dateText(detail.closed_at, todayISO())} 종결</>}
              </>
            ) : (
              <>
                <span><b className="case-status">{STATUS_LABEL.open}</b>, {dateText(detail.opened_at, todayISO())} 시작</span>
                <span className="case-meta-action"><button type="button" className="line-button" onClick={() => setClosing(true)} disabled={busy || closing}>종결</button></span>  {/* 인쇄할 땐 버튼을 뺀다 */}
              </>
            )}
          </p>
          <Formulation caseId={detail.id} value={detail.formulation} readOnly={closed} onSaved={(saved) => setDetail((current) => (current === null ? current : { ...current, formulation: saved.formulation }))} />
          {detail.summary && <Clamp lines={3} className="muted case-summary">{detail.summary}</Clamp>}  {/* 긴 요약은 세 줄만 보이고 '더 보기'로 (F22-f) */}
          {!closed && (upcoming !== null || upcomingError !== "") && (
            // 다음 일정(앞으로 잡힌 것 전부, 가까운 순) + 줄마다 취소 + '일정 추가' (4-6)
            // 못 받아 왔으면 '없음' 대신 이유를 보이고, 취소가 실패하면 목록은 그대로 두고 이유를 옆에 보인다 — 한 번 더 누를 수 있게 (홈과 같은 규칙)
            <div className="case-next">
              <span>다음 일정</span>
              {upcoming !== null && upcoming.length > 0 ? (
                <ul className="case-next-list">
                  {upcoming.map((item) => (
                    <li key={item.id}>
                      <span>
                        {dateText(item.starts_at, todayISO())} {clockText(item.starts_at)} {SCHEDULE_KIND_LABEL[item.kind] ?? item.kind}
                        {item.assessment_name && `, ${item.assessment_name}`}
                        {item.note && `, ${item.note}`}
                      </span>
                      {item.starts_at.slice(0, 16) <= nowISO() && (
                        <button type="button" className="line-button" onClick={() => changeSchedule(item, "done")}>완료</button>
                      )}
                      <button type="button" className="line-button" onClick={() => changeSchedule(item, "cancelled")}>취소</button>
                    </li>
                  ))}
                </ul>
              ) : upcomingError === "" ? (
                <span className="muted">없음</span>
              ) : null}
              {upcomingError && <span className="form-error">{upcomingError}</span>}
            </div>
          )}
          {saveError && <p className="form-error">{saveError}</p>}

          {closing && (
            // 종결은 창에서 (결정 69) — 되돌릴 수 없어서 한 번 더 묻는 셈
            <Modal labelledBy="case-close-title" onClose={() => setClosing(false)} className="form-modal">
              <CloseForm
                initial={detail.summary ?? ""}
                busy={busy}
                onCancel={() => setClosing(false)}
                onClose={async (summary) => {
                  if (await change({ status: "closed", summary })) {
                    setClosing(false)
                  }
                }}
              />
            </Modal>
          )}

          <div className="notes-head">
            <h3>상담일지</h3>
            <button type="button" className="line-button" onClick={() => setLogOpen(true)}>상담일지 추가</button>
          </div>
          {(logOpen || scheduleId !== null) && (
            // 상담일지 추가 (결정 64): 일정과 일지를 한 양식으로 — 앞날 일시에 '일지 함께 작성'을 끄면 일정만 잡힌다. 창으로 연다 (결정 69 — 화면이 길어지지 않게).
            // 홈 · 일정 화면의 '상담일지 작성'으로 왔으면(?schedule=) 바로 열려 그 일정에 붙인다. 종결한 상담에선 학생 본인 일지를 저장하면 새 상담이 시작된다 (결정 65) — 저장하면 새 상담 화면으로
            <Modal labelledBy="log-form-title" onClose={closeLog} className="form-modal">
              {closed ? (
                <LogForm key="restart" titleId="log-form-title" fixedStudent={detail.student} schedule={target} onSaved={() => { setLogOpen(false); restarted() }} onCancel={closeLog} />
              ) : (
                <LogForm key={`${scheduleAt ?? "new"}-${noteKind ?? "student"}`} titleId="log-form-title" fixedStudent={detail.student} history={detail.notes}
                  schedule={target} onSaved={(result) => { setLogOpen(false); logSaved(result) }} onCancel={closeLog} />
              )}
            </Modal>
          )}
          {detail.notes.length === 0 ? (
            <p className="muted">상담일지가 없습니다.</p>
          ) : (
            // 다른 쪽의 일지도 부품은 남겨 둔다(hidden — 화면엔 그리지 않고, 고치는 중이면 보인다): 위에 새 일지가 들어와 고치던 일지가 다음 쪽으로 밀려도 고치던 입력창과 적던 글이 사라지지 않게.
            // tabIndex -1 : 쪽을 넘기면 목록 머리로 올리면서 초점도 여기로 (Pager의 top)
            <div className="notes-pages" ref={notesTop} tabIndex={-1}>
              <ul className="note-list">
                {detail.notes.map((note, index) => (
                  <NoteItem key={note.id} studentName={detail.student.name}
                  caseId={caseId}
                  note={note}
                  session={sessions.includes(note) ? sessions.length - sessions.indexOf(note) : null}
                  readOnly={closed}
                  hidden={Math.floor(index / NOTES_PAGE) !== notesNow}
                  onSaved={noteChanged}
                  onChanged={reload}
                  />
                ))}
              </ul>
              <Pager page={notesNow} count={notesCount} onPage={(next) => { setRevealId(null); setNotesPage(next) }} label="상담일지 쪽" top={notesTop} />
            </div>
          )}
          {detail.discarded_notes.length > 0 && <DiscardedNotes notes={detail.discarded_notes} readOnly={closed} onChanged={reload} onRestored={noteChanged} />}
        </div>
        {/* 오른쪽 열(좁으면 아래) — 검사는 케이스가 아니라 학생에게 붙는다: 그 학생의 점수 추이(4-3) + 검사 이력 전체(2-5 ③-b).
            케이스와 이어 읽는 내용이라 따로 된 영역(aside)이 아니라 div */}
        <div className="case-side">
          <RunHistory studentId={detail.student.id} span={printSpan} />
        </div>
      </div>
    </section>
  )
}

// 종결 칸: 케이스 요약 한 줄(선택 — 접수 때 적은 사유가 미리 들어 있다)을 받고 종결한다. 되돌릴 수 없어서 칸을 열어 한 번 더 묻는 셈
function CloseForm({ initial, busy, onCancel, onClose }: {
  initial: string
  busy: boolean
  onCancel: () => void
  onClose: (summary: string) => void
}) {
  const [summary, setSummary] = useState(initial)
  useDraft(summary !== initial) // 적다 만 요약이 있으면 닫을 때 묻는다 (결정 69)

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    onClose(summary)
  }

  return (
    <form className="note-form case-close" onSubmit={handleSubmit}>
      <h3 id="case-close-title">종결</h3>
      <label>
        종결 요약
        <textarea value={summary} onChange={(e) => setSummary(e.target.value)} rows={3} maxLength={500} placeholder="예: 8회기 진행. 수면이 안정되고 결석이 줄어 종결. 보호자와 통화로 확인" />
      </label>
      <p className="muted">종결 후에는 읽기만 할 수 있습니다.</p>
      <div className="note-form-buttons">
        <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onCancel() }} disabled={busy}>취소</button>
        <button type="submit" className="fill-button" disabled={busy}>{busy ? "저장 중…" : "종결"}</button>
      </div>
    </form>
  )
}

// 일지 카드의 나이스 한 줄 (F9-a): 방법 · 걸린 시간 · 상담구분(· 한 줄). 시간 · 상담구분 · 한 줄이 다 비면(이행 전 일지) '아직 안 채움' 한 토막 —
// 지난 일지마다 긴 빈칸 설명이 붙지 않게(인쇄에선 뺀다). '기타'는 상담구분이 없다
function neisSummary(note: NoteOut): { text: string; empty: boolean } {
  const empty = note.minutes === null && note.neis_type === null && !note.neis_line
  if (empty) {
    return { text: "나이스 칸 비어 있음", empty }
  }
  const parts = [NOTE_METHOD_LABEL[note.method], note.minutes === null ? "시간 안 적음" : `${note.minutes}분`]
  if (note.kind !== "other") {
    parts.push(note.neis_type ?? "상담구분 없음")
  }
  if (note.neis_line) {
    parts.push(note.neis_line)
  }
  return { text: note.kind === "other" ? `나이스에 업로드하지 않음, ${parts.join(" ")}` : `나이스 ${parts[0]} ${parts[1]}${parts.slice(2).map((one) => `, ${one}`).join("")}`, empty }
}

// 일지 머리의 이름: 학생 회기는 'N회기', 접수 전 기록(F9-a2-①b — 케이스 없이 적어 두었다가 접수 때 붙은 기록 한 줄)은 '접수 전 기록 · 누구와', 그 밖은 누구와의 이름
function noteHead(note: NoteOut, session: number | null): string {
  if (session !== null) {
    return `${session}회기`
  }
  if (note.pre_intake) {
    return `접수 전 기록(${NOTE_KIND_LABEL[note.kind]})`
  }
  return NOTE_HEAD_LABEL[note.kind]
}

// 상담일지 한 건. "고치기"를 누르면 그 자리가 고치기 폼으로 바뀐다. 종결한 케이스에선 읽기만(열어 둔 고치기 칸도 닫힌다 — 서버도 409)
function NoteItem({ caseId, note, session, studentName, readOnly, hidden, onSaved, onChanged }: {
  caseId: string
  note: NoteOut
  session: number | null // 학생이면 회기 번호, 그 밖(보호자 · 담임/교사 · 기타)은 null
  studentName: string // 고치기 칸의 나이스 한 줄에 이름이 섞이면 경고 (F9-a)
  readOnly: boolean
  hidden: boolean // 다른 쪽에 있는가 — 그래도 고치는 중이면 보인다
  onSaved: (noteId: number) => void // 고친 뒤 부모에게 "다시 불러와 주세요"(그 일지가 다른 쪽으로 가면 그 쪽을 보인다)
  onChanged: () => void // 지운 뒤 부모에게 "다시 불러와 주세요"
}) {
  const [editing, setEditing] = useState(false) // 지금 고치는 중인가
  const [error, setError] = useState("")

  async function handleDelete() {
    // 묻지 않는다 — 진짜 지우지 않고(P5-5, 결정 4 — 공공기록물) 아래 '지운 일지'로 가서 한 번에 되살릴 수 있다. 되돌릴 수 없는 것만 한 번 묻는다(일정 취소 · 안 한 메모)
    try {
      await discardNote(note.id)
      onChanged()
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        onChanged() // 이미 지웠거나 그새 종결된 뒤 — 화면이 묵었으니 다시 받는다
        return
      }
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  if (hidden && !(editing && !readOnly)) {
    return null // 접힌 일지 — 고치는 중이면 창이 떠 있어야 하니 그린다
  }

  // tabIndex -1 : '이전 일지 N건 보기'를 누른 뒤 초점을 받을 수 있게 (Tab 순서엔 안 들어감). 고치기는 창으로 — 목록은 그대로 두고 위에 뜬다 (결정 69)
  return (
    <li className="note" data-kind={note.kind} data-pre-intake={note.pre_intake || undefined} tabIndex={-1}>
      <div className="note-when">
        {dateText(note.held_at, todayISO())} {timeText(note.held_at)}, {noteHead(note, session)}
      </div>
      {/* 버튼은 날짜 줄 바로 다음이다 (F22-f): 화면에서 날짜 줄의 오른쪽 끝에 놓여 줄 하나를 아낀다. 코드 순서와 화면 순서가 같다 */}
      {!readOnly && (
        <div className="note-actions">
          <button type="button" className="line-button" onClick={() => setEditing(true)}>수정</button>
          <button type="button" className="line-button" onClick={handleDelete}>삭제</button>
          {/* 축어록 (F12): 회기마다 하나 — 없으면 '축어록'(올리기 화면), 있으면 상태 글자. 접수 전 기록(한 줄)엔 두지 않는다 */}
          {!note.pre_intake && (
            <Link to={`/notes/${note.id}/transcript`} className="line-button note-transcript" data-status={note.transcript_status ?? undefined}>
              {note.transcript_status ? TRANSCRIPT_LINK_LABEL[note.transcript_status] : "축어록"}
            </Link>
          )}
        </div>
      )}
      {/* 긴 일지는 여섯 줄만 보이고 '더 보기'로 펼친다. 인쇄에는 전부 찍힌다 (F22-f) */}
      <Clamp lines={6} className="note-content">{note.content}</Clamp>
      {note.next_plan && <Clamp lines={2} className="note-plan">다음 계획: {note.next_plan}</Clamp>}
      <p className="note-neis" data-empty={neisSummary(note).empty}>{neisSummary(note).text}</p>
      {error && <p className="form-error">{error}</p>}
      {editing && !readOnly && (
        <Modal labelledBy="note-edit-title" onClose={() => setEditing(false)} className="form-modal">
          <NoteForm
            caseId={caseId}
            note={note}
            studentName={studentName}
            onSaved={(saved) => {
              setEditing(false)
              onSaved(saved.id)
            }}
            onCancel={() => setEditing(false)}
          />
        </Modal>
      )}
    </li>
  )
}

// 지운 일지 (P5-5, 결정 4): 진짜 지우지 않고 여기 남긴다 — 공공기록물은 앱이 임의로 폐기할 수 없다(공공기록물법 제27조). 접혀 있고, 펼치면 흐린 목록 + 되살리기(종결 전만)
function DiscardedNotes({ notes, readOnly, onChanged, onRestored }: {
  notes: NoteOut[]
  readOnly: boolean
  onChanged: () => void // 화면이 묵었을 때 다시 받기
  onRestored: (noteId: number) => void // 되살린 뒤 — 다시 받고, 그 일지가 접힌 자리로 가면 펼친다
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false) // 되살리기 연타 방지
  const [error, setError] = useState("")

  async function restore(note: NoteOut) {
    setError("")
    setBusy(true)
    try {
      await restoreNote(note.id)
      onRestored(note.id) // 되살아난 일지는 원래 자리(상담 일시 순)로 — 목록을 다시 받는다(옛 일지면 펼쳐서 보이게)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        onChanged() // 이미 되살렸거나 그새 종결된 뒤 — 화면이 묵었으니 다시 받는다
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="discarded-notes">
      <button type="button" className="link-button" aria-expanded={open} aria-controls="discarded-notes" onClick={() => setOpen(!open)}>
        {open ? "삭제한 일지 접기" : "삭제한 일지 보기"}
      </button>
      {open && (
        <ul id="discarded-notes" className="note-list">
          {notes.map((note) => (
            <li key={note.id} className="note note-discarded" data-kind={note.kind}>
              <div className="note-when">
                {dateText(note.held_at, todayISO())} {timeText(note.held_at)}, {noteHead(note, null)}{note.discarded_at && `, ${dateText(note.discarded_at, todayISO())} 삭제`}
              </div>
              {!readOnly && (
                <div className="note-actions">
                  <button type="button" className="line-button" disabled={busy} onClick={() => restore(note)}>복원</button>
                </div>
              )}
              <Clamp lines={6} className="note-content">{note.content}</Clamp>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="form-error">{error}</p>}
    </div>
  )
}

export default CasePage
