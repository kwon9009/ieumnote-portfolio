import { useEffect, useRef, useState } from "react"
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router"

import { ApiError, discardNote, getStudentNotes, getStudentRuns } from "../api"
import {
  CASE,
  CLASS_SESSION,
  HOME,
  RESULT,
  SCHEDULE,
  STUDENT_LIST,
  dropVisit,
  useGoBack,
} from "../back"
import CaseSheet from "../components/CaseSheet"
import Clamp from "../components/Clamp"
import ConcernTag from "../components/ConcernTag"
import ConsentTag from "../components/ConsentTag"
import StatusTag from "../components/StatusTag"
import LogForm from "../components/LogForm"
import Modal from "../components/Modal"
import Pager from "../components/Pager"
import QuickNoteForm, { quickNoteSummary } from "../components/QuickNoteForm"
import PrintRange from "../components/PrintRange"
import { RunTable } from "../components/RunHistory"
import StudentInfo from "../components/StudentInfo"
import { dateText, nowISO, studentLabel, timeText, todayISO } from "../format"
import { CASE_SHEET_TITLE, NOTE_KIND_LABEL } from "../labels"
import { pageCount, pageSlice } from "../paging"
import type { NoteOut, PrintSpan, StudentBrief, StudentRuns } from "../types"

const STUDENT_PARENTS = [HOME, STUDENT_LIST, SCHEDULE, CASE, RESULT, CLASS_SESSION] // 돌아갈 수 있는 앞 화면
const NOTES_PAGE = 10 // 한 페이지의 기록 수

// 서버와 같은 순서. 같은 시각이면 나중에 적은 것이 먼저
function sortNotes(notes: NoteOut[]): NoteOut[] {
  return [...notes].sort((a, b) => b.held_at.localeCompare(a.held_at) || b.id - a.id)
}

// 케이스가 없는 학생의 화면. 검사 이력과 케이스 없이 적은 기록을 보여 주고 접수한다
// 케이스가 있으면 케이스 화면으로 보낸다
function StudentPage() {
  const { studentId = "" } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [data, setData] = useState<StudentRuns | null>(null) // null이면 불러오는 중
  const [editingStudent, setEditingStudent] = useState(false)
  const [error, setError] = useState("")
  // 케이스 없이 적은 기록(최신순). null이면 불러오는 중
  const [notes, setNotes] = useState<NoteOut[] | null>(null)
  const [notesError, setNotesError] = useState("")
  const [recording, setRecording] = useState(false)
  const [searchParams, setSearchParams] = useSearchParams()
  const scheduleId = searchParams.get("schedule") // 홈이나 일정 화면에서 왔으면 그 일정의 번호
  const scheduleAt = searchParams.get("at")
  const kindParam = searchParams.get("kind")
  const noteKind =
    kindParam === "guardian" || kindParam === "teacher" || kindParam === "other"
      ? kindParam
      : undefined
  const [notesVersion, setNotesVersion] = useState(0) // 저장할 때마다 1씩 늘려 기록을 다시 받는다
  const [notesPage, setNotesPage] = useState(0) // 0부터
  const [printSpan, setPrintSpan] = useState<PrintSpan>(null) // 인쇄 창에서 고른 기간. null이면 전부
  const notesTop = useRef<HTMLDivElement>(null)

  useEffect(() => {
    async function load() {
      try {
        setData(await getStudentRuns(studentId))
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId])

  // 케이스가 있으면 케이스 화면으로 보내므로 받지 않는다(열람 기록도 남지 않는다)
  const caseless = data !== null && data.student.case_id === null
  useEffect(() => {
    if (!caseless) {
      return
    }
    let stale = false
    getStudentNotes(studentId).then(
      (rows) => {
        if (!stale) setNotes(rows)
      },
      () => {
        if (!stale) setNotesError("기록을 불러오지 못했습니다.")
      },
    )
    return () => {
      stale = true
    }
  }, [caseless, studentId, notesVersion])

  // 학생 일지를 저장하면 케이스가 새로 생기므로 그 화면으로 옮긴다
  async function afterLog() {
    try {
      const fresh = await getStudentRuns(studentId)
      if (fresh.student.case_id !== null) {
        navigate(`/cases/${fresh.student.case_id}`, { replace: location.key !== "default" })
        return
      }
      setData(fresh)
    } catch {
      // 아래에서 기록만 다시 받는다
    }
    setSearchParams({}, { replace: true })
    setNotesVersion((count) => count + 1)
  }

  async function reloadRuns() {
    try {
      setData(await getStudentRuns(studentId))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  const goBack = useGoBack(STUDENT_PARENTS, "/students")

  if (error) {
    return (
      <section>
        <p className="form-error">{error}</p>
        <Link to="/students">← 학생 목록으로</Link>
      </section>
    )
  }
  if (data === null) {
    return <p className="muted">불러오는 중…</p>
  }
  if (data.student.case_id !== null) {
    // 케이스 화면에서 돌아올 때 여기로 왔다가 다시 넘어가지 않게 한다
    dropVisit(`/students/${studentId}${location.search}`)
    // 홈 일정에서 온 ?schedule=과 ?at=은 그대로 넘긴다
    return <Navigate to={`/cases/${data.student.case_id}${location.search}`} replace />
  }

  return (
    <section className="case">
      <button type="button" className="link-button" onClick={() => goBack()}>
        ← 돌아가기
      </button>
      {/* 인쇄할 때만 보이는 서류 */}
      {notes !== null && <CaseSheet student={data.student} notes={notes} span={printSpan} />}
      <div className="case-head">
        <h2>{data.student.name}</h2>
        <span className="muted student-seat">{data.student.display_code}</span>
        <StatusTag student={data.student} />
        <ConcernTag student={data.student} />
        <ConsentTag student={data.student} />
        <button
          type="button"
          className="line-button student-info-button"
          aria-expanded={editingStudent}
          onClick={() => setEditingStudent((open) => !open)}
        >
          학생 정보
        </button>
        <PrintRange seal={CASE_SHEET_TITLE} onSpan={setPrintSpan} />
        <Link className="fill-button start-assessment" to={`/assess?student=${data.student.id}`}>
          검사 시작
        </Link>
      </div>
      {editingStudent && (
        <Modal
          labelledBy="student-info-title"
          onClose={() => setEditingStudent(false)}
          className="form-modal"
        >
          <StudentInfo
            titleId="student-info-title"
            studentId={data.student.id}
            onSaved={(saved) => {
              setData((current) =>
                current === null
                  ? current
                  : { ...current, student: { ...current.student, ...saved } },
              )
              setEditingStudent(false)
            }}
            onChanged={(saved) =>
              setData((current) =>
                current === null
                  ? current
                  : { ...current, student: { ...current.student, ...saved } },
              )
            }
            onClose={() => setEditingStudent(false)}
          />
        </Modal>
      )}
      {/* 예정 일정에 쓰는 일지. 학생 상담이면 저장할 때 케이스가 생긴다 */}
      {scheduleId !== null && (
        <Modal
          labelledBy="log-form-title"
          onClose={() => setSearchParams({}, { replace: true })}
          className="form-modal"
        >
          <LogForm
            key={scheduleId}
            titleId="log-form-title"
            fixedStudent={data.student}
            schedule={{
              id: Number(scheduleId),
              starts_at: scheduleAt ?? nowISO(),
              relation: noteKind ?? "student",
            }}
            onSaved={afterLog}
            onCancel={() => setSearchParams({}, { replace: true })}
          />
        </Modal>
      )}
      <div className="quick-notes">
        <div className="quick-notes-head">
          <h3>상담일지</h3>
          <button
            type="button"
            className="line-button"
            aria-expanded={recording}
            onClick={() => setRecording((open) => !open)}
          >
            빠른 상담일지
          </button>
        </div>
        {recording && (
          <Modal
            labelledBy="quick-note-title"
            onClose={() => setRecording(false)}
            className="form-modal"
          >
            <LogForm
              fixedStudent={data.student}
              quick
              titleId="quick-note-title"
              onSaved={() => {
                setRecording(false)
                afterLog()
              }}
              onCancel={() => setRecording(false)}
            />
          </Modal>
        )}
        {notesError && <p className="form-error">{notesError}</p>}
        {notes !== null && notes.length === 0 && !recording && (
          <p className="muted">기록이 없습니다.</p>
        )}
        {notes !== null && notes.length > 0 && (
          <div className="notes-pages" ref={notesTop} tabIndex={-1}>
            <ul className="note-list">
              {pageSlice(
                notes,
                Math.min(notesPage, pageCount(notes.length, NOTES_PAGE) - 1),
                NOTES_PAGE,
              ).map((note) => (
                <QuickNoteItem
                  key={note.id}
                  note={note}
                  student={data.student}
                  onSaved={(saved) =>
                    setNotes((current) =>
                      sortNotes((current ?? []).map((one) => (one.id === saved.id ? saved : one))),
                    )
                  }
                  onDiscarded={() =>
                    setNotes((current) => (current ?? []).filter((one) => one.id !== note.id))
                  }
                />
              ))}
            </ul>
            <Pager
              page={Math.min(notesPage, pageCount(notes.length, NOTES_PAGE) - 1)}
              count={pageCount(notes.length, NOTES_PAGE)}
              onPage={setNotesPage}
              label="상담일지 쪽"
              top={notesTop}
            />
          </div>
        )}
      </div>
      <RunTable
        runs={data.runs}
        external={data.external_results}
        drawings={data.drawing_records}
        studentId={data.student.id}
        onChanged={reloadRuns}
        span={printSpan}
      />
    </section>
  )
}

// 지운 기록은 접수한 뒤 케이스의 '지운 일지'에서 되살릴 수 있어 확인을 묻지 않는다
function QuickNoteItem({
  note,
  student,
  onSaved,
  onDiscarded,
}: {
  note: NoteOut
  student: StudentBrief
  onSaved: (saved: NoteOut) => void
  onDiscarded: () => void
}) {
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState("")

  async function handleDelete() {
    try {
      await discardNote(note.id)
      onDiscarded()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  return (
    <li className="note" data-kind={note.kind}>
      <div className="note-when">
        {dateText(note.held_at, todayISO())} {timeText(note.held_at)}, {NOTE_KIND_LABEL[note.kind]}
      </div>
      <div className="note-actions">
        <button type="button" className="line-button" onClick={() => setEditing(true)}>
          수정
        </button>
        <button type="button" className="line-button" onClick={handleDelete}>
          삭제
        </button>
      </div>
      <Clamp lines={6} className="note-content">
        {note.content}
      </Clamp>
      <p className="note-neis">{quickNoteSummary(note)}</p>
      {error && <p className="form-error">{error}</p>}
      {editing && (
        <Modal
          labelledBy="quick-note-edit-title"
          onClose={() => setEditing(false)}
          className="form-modal"
        >
          <QuickNoteForm
            studentId={student.id}
            studentName={student.name}
            studentLabel={studentLabel(student)}
            note={note}
            titleId="quick-note-edit-title"
            onSaved={(saved) => {
              setEditing(false)
              onSaved(saved)
            }}
            onCancel={() => setEditing(false)}
          />
        </Modal>
      )}
    </li>
  )
}

export default StudentPage
