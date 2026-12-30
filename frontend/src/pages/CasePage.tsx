import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useNavigate, useParams, useSearchParams } from "react-router"

import { CLASS_SESSION, HOME, RESULT, SCHEDULE, STUDENT_LIST, useGoBack } from "../back"
import {
  ApiError,
  discardNote,
  getCase,
  getStudentRuns,
  getStudentSchedule,
  restoreNote,
  updateCase,
  updateSchedule,
} from "../api"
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
import {
  CASE_SHEET_TITLE,
  FORMULATION_FIELDS,
  NOTE_HEAD_LABEL,
  NOTE_KIND_LABEL,
  NOTE_METHOD_LABEL,
  RISK_LABEL,
  SCHEDULE_KIND_LABEL,
  STATUS_LABEL,
  TRANSCRIPT_LINK_LABEL,
} from "../labels"
import type {
  CaseDetail,
  CaseUpdate,
  NoteOut,
  PrintSpan,
  RiskLevel,
  ScheduleItemOut,
  ScheduleStatus,
} from "../types"

const NOTES_PAGE = 10 // 한 페이지의 일지 수

const CASE_PARENTS = [HOME, STUDENT_LIST, SCHEDULE, RESULT, CLASS_SESSION] // 돌아갈 수 있는 앞 화면

// 케이스 화면. 위험도와 상태는 고르면 바로 저장하고, 종결한 케이스는 읽기만 한다
// 다른 케이스로 옮길 때 앞 케이스의 상태가 남지 않도록 key로 새로 그린다
function CasePage() {
  const { caseId = "" } = useParams()
  return <CaseView key={caseId} caseId={caseId} />
}

function CaseView({ caseId }: { caseId: string }) {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  // 홈의 일정에서 왔으면 그 일정의 번호. 일지를 저장하면 완료로 바꾼다
  const scheduleId = searchParams.get("schedule")
  const scheduleAt = searchParams.get("at") // 그 일정의 시각. 새 일지의 상담 일시로 쓴다
  const kindParam = searchParams.get("kind")
  const noteKind =
    kindParam === "guardian" || kindParam === "teacher" || kindParam === "other"
      ? kindParam
      : undefined
  const [detail, setDetail] = useState<CaseDetail | null>(null) // null이면 불러오는 중
  const [editingStudent, setEditingStudent] = useState(false)
  const [error, setError] = useState("")
  const [reloadCount, setReloadCount] = useState(0) // 일지를 저장할 때마다 1씩 늘려 케이스를 다시 불러온다
  const [saveError, setSaveError] = useState("")
  const [busy, setBusy] = useState(false)
  const [closing, setClosing] = useState(false)
  const [logOpen, setLogOpen] = useState(false)
  // 이 학생의 예정 일정(가까운 순). null이면 불러오는 중
  const [upcoming, setUpcoming] = useState<ScheduleItemOut[] | null>(null)
  const [scheduleCount, setScheduleCount] = useState(0) // 일정을 잡거나 취소할 때마다 1씩 늘려 다시 불러온다
  // 받지 못했는데 '없음'으로 보이면 일정을 겹쳐 잡을 수 있어 따로 알린다
  const [upcomingError, setUpcomingError] = useState("")
  const [notesPage, setNotesPage] = useState(0) // 0부터
  const [printSpan, setPrintSpan] = useState<PrintSpan>(null) // 인쇄 창에서 고른 기간. null이면 전부
  const [printFormulation, setPrintFormulation] = useState(true) // 서류에만 적용된다
  // 방금 저장하거나 되살린 일지. 다른 페이지에 있으면 그 페이지를 보여 준다
  const [revealId, setRevealId] = useState<number | null>(null)
  const notesTop = useRef<HTMLDivElement>(null)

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

  const studentId = detail?.student.id
  useEffect(() => {
    if (studentId === undefined) {
      return
    }
    getStudentSchedule(studentId)
      .then((items) => {
        setUpcoming(items)
        setUpcomingError("")
      })
      .catch((err) =>
        setUpcomingError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."),
      )
  }, [studentId, scheduleCount])

  // 모레부터의 일정은 홈에 보이지 않아 여기서도 취소할 수 있게 한다
  async function changeSchedule(item: ScheduleItemOut, status: ScheduleStatus) {
    if (status === "cancelled" && !window.confirm("이 일정을 취소할까요?")) {
      return
    }
    setUpcomingError("")
    try {
      await updateSchedule(item.id, { status })
      setScheduleCount((count) => count + 1)
    } catch (err) {
      setUpcomingError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  function reload() {
    setReloadCount(reloadCount + 1)
  }

  function noteChanged(noteId: number) {
    setRevealId(noteId)
    reload()
  }

  // 종결한 케이스에서 학생 일지를 저장하면 새 케이스가 열리므로 그 화면으로 옮긴다
  async function restarted() {
    try {
      const runs = await getStudentRuns(detail?.student.id ?? "")
      if (runs.student.case_id !== null && runs.student.case_id !== detail?.id) {
        navigate(`/cases/${runs.student.case_id}`, { replace: true })
        return
      }
    } catch {
      // 아래에서 다시 불러온다
    }
    setSearchParams({}, { replace: true })
    reload()
  }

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

  // 홈에서 ?schedule=로 열었으면 주소도 비운다
  function closeLog() {
    setLogOpen(false)
    if (scheduleId !== null) {
      setSearchParams({}, { replace: true })
    }
  }

  // 홈의 일정에서 왔으면 그 일정을 완료로 바꾼다. 주소의 ?schedule=은 한 번만 쓴다
  async function noteSaved(saved: NoteOut) {
    noteChanged(saved.id)
    if (scheduleId === null) {
      return
    }
    setSearchParams({}, { replace: true })
    setScheduleCount((count) => count + 1)
  }

  // 학생 화면은 케이스가 있으면 이 화면으로 넘기므로 넣지 않는다
  const goBack = useGoBack(CASE_PARENTS, "/students")

  // 성공했는지 돌려준다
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
  // 회기 번호는 학생 회기만 센다(접수 전 기록 제외). 최신순
  const sessions = detail.notes.filter((note) => note.kind === "student" && !note.pre_intake)
  // 접수 전 기록도 포함한다
  const lastSessionAt = detail.notes.find((note) => note.kind === "student")?.held_at ?? null
  // 없으면 -1
  const revealIndex =
    revealId === null ? -1 : detail.notes.findIndex((note) => note.id === revealId)
  const notesCount = pageCount(detail.notes.length, NOTES_PAGE)
  // 일지를 지워 페이지가 없어졌으면 마지막 페이지로
  const notesNow = Math.min(
    revealIndex >= 0 ? Math.floor(revealIndex / NOTES_PAGE) : notesPage,
    notesCount - 1,
  )
  const target: LogTarget | undefined =
    scheduleId === null
      ? undefined
      : {
          id: Number(scheduleId),
          starts_at: scheduleAt ?? nowISO(),
          relation: noteKind ?? "student",
        }

  return (
    <section className="case case-wide">
      <button type="button" className="link-button" onClick={() => goBack()}>
        ← 돌아가기
      </button>
      {/* 인쇄할 때만 보이는 서류 */}
      <CaseSheet
        student={detail.student}
        detail={detail}
        upcoming={upcoming}
        notes={detail.notes}
        sessions={sessions}
        span={printSpan}
        formulation={printFormulation}
      />

      <div className="case-head">
        <h2>{detail.student.name}</h2>
        <span className="muted student-seat">{detail.student.display_code}</span>
        <StatusTag student={detail.student} />
        {detail.case_no && <span className="muted case-no">{detail.case_no}</span>}{" "}
        {/* 나이스 상담제목과 서식에 쓰는 번호 */}
        <ConcernTag student={detail.student} />
        <NoteGap student={detail.student} lastNoteAt={lastSessionAt} today={todayISO()} full />
        <ConsentTag student={detail.student} />
        <button
          type="button"
          className="line-button student-info-button"
          aria-expanded={editingStudent}
          onClick={() => setEditingStudent((open) => !open)}
        >
          학생 정보
        </button>
        <PrintRange
          seal={CASE_SHEET_TITLE}
          onSpan={setPrintSpan}
          onFormulation={
            FORMULATION_FIELDS.some(([key]) => (detail.formulation?.[key] ?? "").trim() !== "")
              ? setPrintFormulation
              : undefined
          }
        />
        {closed ? (
          <span className="risk" data-risk={detail.risk_level}>
            {RISK_LABEL[detail.risk_level]}
          </span>
        ) : (
          <select
            className="risk risk-select"
            data-risk={detail.risk_level}
            value={detail.risk_level}
            aria-label="위험도"
            disabled={busy}
            onChange={(e) => change({ risk_level: e.target.value as RiskLevel })}
          >
            {(Object.keys(RISK_LABEL) as RiskLevel[]).map((level) => (
              <option key={level} value={level}>
                {RISK_LABEL[level]}
              </option>
            ))}
          </select>
        )}
        <Link className="fill-button start-assessment" to={`/assess?student=${detail.student.id}`}>
          검사 시작
        </Link>
      </div>
      {editingStudent && (
        // 학생 정보는 종결한 케이스에서도 고칠 수 있다
        <Modal
          labelledBy="student-info-title"
          onClose={() => setEditingStudent(false)}
          className="form-modal"
        >
          <StudentInfo
            titleId="student-info-title"
            studentId={detail.student.id}
            onSaved={(saved) => {
              setDetail((current) =>
                current === null
                  ? current
                  : { ...current, student: { ...current.student, ...saved } },
              )
              setEditingStudent(false)
            }}
            onChanged={(saved) =>
              setDetail((current) =>
                current === null
                  ? current
                  : { ...current, student: { ...current.student, ...saved } },
              )
            }
            onClose={() => setEditingStudent(false)}
          />
        </Modal>
      )}
      {/* 1000px 이상이면 2단(index.css의 .case-columns) */}
      <div className="case-columns">
        <div className="case-main">
          <p className="muted case-meta">
            {closed ? (
              <>
                {STATUS_LABEL.closed}, {dateText(detail.opened_at, todayISO())} 시작
                {detail.closed_at && <>, {dateText(detail.closed_at, todayISO())} 종결</>}
              </>
            ) : (
              <>
                <span>
                  <b className="case-status">{STATUS_LABEL.open}</b>,{" "}
                  {dateText(detail.opened_at, todayISO())} 시작
                </span>
                <span className="case-meta-action">
                  <button
                    type="button"
                    className="line-button"
                    onClick={() => setClosing(true)}
                    disabled={busy || closing}
                  >
                    종결
                  </button>
                </span>
              </>
            )}
          </p>
          <Formulation
            caseId={detail.id}
            value={detail.formulation}
            readOnly={closed}
            onSaved={(saved) =>
              setDetail((current) =>
                current === null ? current : { ...current, formulation: saved.formulation },
              )
            }
          />
          {detail.summary && (
            <Clamp lines={3} className="muted case-summary">
              {detail.summary}
            </Clamp>
          )}
          {!closed && (upcoming !== null || upcomingError !== "") && (
            <div className="case-next">
              <span>다음 일정</span>
              {upcoming !== null && upcoming.length > 0 ? (
                <ul className="case-next-list">
                  {upcoming.map((item) => (
                    <li key={item.id}>
                      <span>
                        {dateText(item.starts_at, todayISO())} {clockText(item.starts_at)}{" "}
                        {SCHEDULE_KIND_LABEL[item.kind] ?? item.kind}
                        {item.assessment_name && `, ${item.assessment_name}`}
                        {item.note && `, ${item.note}`}
                      </span>
                      {item.starts_at.slice(0, 16) <= nowISO() && (
                        <button
                          type="button"
                          className="line-button"
                          onClick={() => changeSchedule(item, "done")}
                        >
                          완료
                        </button>
                      )}
                      <button
                        type="button"
                        className="line-button"
                        onClick={() => changeSchedule(item, "cancelled")}
                      >
                        취소
                      </button>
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
            <Modal
              labelledBy="case-close-title"
              onClose={() => setClosing(false)}
              className="form-modal"
            >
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
            <button type="button" className="line-button" onClick={() => setLogOpen(true)}>
              상담일지 추가
            </button>
          </div>
          {(logOpen || scheduleId !== null) && (
            <Modal labelledBy="log-form-title" onClose={closeLog} className="form-modal">
              {closed ? (
                <LogForm
                  key="restart"
                  titleId="log-form-title"
                  fixedStudent={detail.student}
                  schedule={target}
                  onSaved={() => {
                    setLogOpen(false)
                    restarted()
                  }}
                  onCancel={closeLog}
                />
              ) : (
                <LogForm
                  key={`${scheduleAt ?? "new"}-${noteKind ?? "student"}`}
                  titleId="log-form-title"
                  fixedStudent={detail.student}
                  history={detail.notes}
                  schedule={target}
                  onSaved={(result) => {
                    setLogOpen(false)
                    logSaved(result)
                  }}
                  onCancel={closeLog}
                />
              )}
            </Modal>
          )}
          {detail.notes.length === 0 ? (
            <p className="muted">상담일지가 없습니다.</p>
          ) : (
            // 다른 페이지의 일지도 그려 두고 숨긴다. 고치던 일지가 다음 페이지로 밀려도 입력한 글이 남는다
            <div className="notes-pages" ref={notesTop} tabIndex={-1}>
              <ul className="note-list">
                {detail.notes.map((note, index) => (
                  <NoteItem
                    key={note.id}
                    studentName={detail.student.name}
                    caseId={caseId}
                    note={note}
                    session={
                      sessions.includes(note) ? sessions.length - sessions.indexOf(note) : null
                    }
                    readOnly={closed}
                    hidden={Math.floor(index / NOTES_PAGE) !== notesNow}
                    onSaved={noteChanged}
                    onChanged={reload}
                  />
                ))}
              </ul>
              <Pager
                page={notesNow}
                count={notesCount}
                onPage={(next) => {
                  setRevealId(null)
                  setNotesPage(next)
                }}
                label="상담일지 쪽"
                top={notesTop}
              />
            </div>
          )}
          {detail.discarded_notes.length > 0 && (
            <DiscardedNotes
              notes={detail.discarded_notes}
              readOnly={closed}
              onChanged={reload}
              onRestored={noteChanged}
            />
          )}
        </div>
        {/* 검사는 케이스가 아니라 학생에게 붙는다 */}
        <div className="case-side">
          <RunHistory studentId={detail.student.id} span={printSpan} />
        </div>
      </div>
    </section>
  )
}

// 종결 양식. 접수할 때 적은 사유가 요약에 미리 들어 있다
function CloseForm({
  initial,
  busy,
  onCancel,
  onClose,
}: {
  initial: string
  busy: boolean
  onCancel: () => void
  onClose: (summary: string) => void
}) {
  const [summary, setSummary] = useState(initial)
  useDraft(summary !== initial)

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    onClose(summary)
  }

  return (
    <form className="note-form case-close" onSubmit={handleSubmit}>
      <h3 id="case-close-title">종결</h3>
      <label>
        종결 요약
        <textarea
          value={summary}
          onChange={(e) => setSummary(e.target.value)}
          rows={3}
          maxLength={500}
          placeholder="예: 8회기 진행. 수면이 안정되고 결석이 줄어 종결. 보호자와 통화로 확인"
        />
      </label>
      <p className="muted">종결 후에는 읽기만 할 수 있습니다.</p>
      <div className="note-form-buttons">
        <button
          type="button"
          className="line-button"
          onClick={() => {
            if (confirmLeave()) onCancel()
          }}
          disabled={busy}
        >
          취소
        </button>
        <button type="submit" className="fill-button" disabled={busy}>
          {busy ? "저장 중…" : "종결"}
        </button>
      </div>
    </form>
  )
}

// 일지 아래에 보이는 나이스 내용. 적은 것이 없으면 '아직 안 채움'
function neisSummary(note: NoteOut): { text: string; empty: boolean } {
  const empty = note.minutes === null && note.neis_type === null && !note.neis_line
  if (empty) {
    return { text: "나이스 칸 비어 있음", empty }
  }
  const parts = [
    NOTE_METHOD_LABEL[note.method],
    note.minutes === null ? "시간 안 적음" : `${note.minutes}분`,
  ]
  if (note.kind !== "other") {
    parts.push(note.neis_type ?? "상담구분 없음")
  }
  if (note.neis_line) {
    parts.push(note.neis_line)
  }
  return {
    text:
      note.kind === "other"
        ? `나이스에 업로드하지 않음, ${parts.join(" ")}`
        : `나이스 ${parts[0]} ${parts[1]}${parts
            .slice(2)
            .map((one) => `, ${one}`)
            .join("")}`,
    empty,
  }
}

// 학생 상담은 "3회기", 그 밖의 상담과 접수 전 기록은 대상의 이름
function noteHead(note: NoteOut, session: number | null): string {
  if (session !== null) {
    return `${session}회기`
  }
  if (note.pre_intake) {
    return `접수 전 기록(${NOTE_KIND_LABEL[note.kind]})`
  }
  return NOTE_HEAD_LABEL[note.kind]
}

function NoteItem({
  caseId,
  note,
  session,
  studentName,
  readOnly,
  hidden,
  onSaved,
  onChanged,
}: {
  caseId: string
  note: NoteOut
  session: number | null // 학생 상담이 아니면 null
  studentName: string // 나이스 문장에 이름이 있으면 경고한다
  readOnly: boolean
  hidden: boolean // 다른 페이지에 있는지. 고치는 중이면 그래도 보인다
  onSaved: (noteId: number) => void
  onChanged: () => void
}) {
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")

  async function handleDelete() {
    // 지워도 아래 '지운 일지'에서 되살릴 수 있어 확인을 묻지 않는다
    try {
      await discardNote(note.id)
      onChanged()
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        onChanged() // 다른 창에서 이미 지웠거나 종결했으면 화면을 다시 불러온다
        return
      }
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  if (hidden && !(editing && !readOnly)) {
    return null // 고치는 중이면 창이 떠 있어야 하므로 그린다
  }

  return (
    <li
      className="note"
      data-kind={note.kind}
      data-pre-intake={note.pre_intake || undefined}
      tabIndex={-1}
    >
      <div className="note-when">
        {dateText(note.held_at, todayISO())} {timeText(note.held_at)}, {noteHead(note, session)}
      </div>
      {!readOnly && (
        <div className="note-actions">
          <button type="button" className="line-button" onClick={() => setEditing(true)}>
            수정
          </button>
          <button type="button" className="line-button" onClick={handleDelete}>
            삭제
          </button>
          {/* 축어록은 회기마다 하나. 접수 전 기록에는 두지 않는다 */}
          {!note.pre_intake && (
            <Link
              to={`/notes/${note.id}/transcript`}
              className="line-button note-transcript"
              data-status={note.transcript_status ?? undefined}
            >
              {note.transcript_status ? TRANSCRIPT_LINK_LABEL[note.transcript_status] : "축어록"}
            </Link>
          )}
        </div>
      )}
      <Clamp lines={6} className="note-content">
        {note.content}
      </Clamp>
      {note.next_plan && (
        <Clamp lines={2} className="note-plan">
          다음 계획: {note.next_plan}
        </Clamp>
      )}
      <p className="note-neis" data-empty={neisSummary(note).empty}>
        {neisSummary(note).text}
      </p>
      {error && <p className="form-error">{error}</p>}
      {editing && !readOnly && (
        <Modal
          labelledBy="note-edit-title"
          onClose={() => setEditing(false)}
          className="form-modal"
        >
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

// 지운 일지는 실제로 삭제하지 않고 폐기 대기로 남긴다(공공기록물 관리에 관한 법률 제27조)
function DiscardedNotes({
  notes,
  readOnly,
  onChanged,
  onRestored,
}: {
  notes: NoteOut[]
  readOnly: boolean
  onChanged: () => void
  onRestored: (noteId: number) => void
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  async function restore(note: NoteOut) {
    setError("")
    setBusy(true)
    try {
      await restoreNote(note.id)
      onRestored(note.id)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        onChanged() // 다른 창에서 이미 되살렸거나 종결했으면 화면을 다시 불러온다
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="discarded-notes">
      <button
        type="button"
        className="link-button"
        aria-expanded={open}
        aria-controls="discarded-notes"
        onClick={() => setOpen(!open)}
      >
        {open ? "삭제한 일지 접기" : "삭제한 일지 보기"}
      </button>
      {open && (
        <ul id="discarded-notes" className="note-list">
          {notes.map((note) => (
            <li key={note.id} className="note note-discarded" data-kind={note.kind}>
              <div className="note-when">
                {dateText(note.held_at, todayISO())} {timeText(note.held_at)},{" "}
                {noteHead(note, null)}
                {note.discarded_at && `, ${dateText(note.discarded_at, todayISO())} 삭제`}
              </div>
              {!readOnly && (
                <div className="note-actions">
                  <button
                    type="button"
                    className="line-button"
                    disabled={busy}
                    onClick={() => restore(note)}
                  >
                    복원
                  </button>
                </div>
              )}
              <Clamp lines={6} className="note-content">
                {note.content}
              </Clamp>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="form-error">{error}</p>}
    </div>
  )
}

export default CasePage
