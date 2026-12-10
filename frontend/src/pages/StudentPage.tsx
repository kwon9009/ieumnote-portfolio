import { useEffect, useRef, useState } from "react"
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router"

import { ApiError, discardNote, getStudentNotes, getStudentRuns } from "../api"
import { CASE, CLASS_SESSION, HOME, RESULT, SCHEDULE, STUDENT_LIST, dropVisit, useGoBack } from "../back"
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

const STUDENT_PARENTS = [HOME, STUDENT_LIST, SCHEDULE, CASE, RESULT, CLASS_SESSION]   // 돌아가기가 갈 수 있는 앞 화면 (F18-f)
const NOTES_PAGE = 10 // 기록은 열 건씩 쪽으로 (F18-g)

// 기록은 상담 일시 순(최근 먼저), 같은 시각이면 나중에 적은 것 — 서버의 목록과 같은 순서
function sortNotes(notes: NoteOut[]): NoteOut[] {
  return [...notes].sort((a, b) => b.held_at.localeCompare(a.held_at) || b.id - a.id)
}

// 학생 화면 — 케이스가 한 번도 없던 학생: 검사 이력(상담 없이 검사만 하는 학생, 2-5 ①-b) + 접수 (4-5) + 케이스 없이 적은 기록 한 줄 (F9-a2-①b, 결정 53)
// 케이스가 있는 학생은 케이스 화면이 같은 표를 보여 주므로 그리로 보낸다 (학생 목록의 코드 링크와 같은 규칙; 종결한 케이스면 그 화면의 '다시 접수'로)
function StudentPage() {
  const { studentId = "" } = useParams() // 주소 /students/:studentId의 값 (글자)
  const navigate = useNavigate()
  const location = useLocation()
  const [data, setData] = useState<StudentRuns | null>(null) // null = 아직 불러오는 중
  const [editingStudent, setEditingStudent] = useState(false) // '학생 정보' 칸이 열려 있는가 (4-9-d)
  const [error, setError] = useState("")
  const [notes, setNotes] = useState<NoteOut[] | null>(null) // 케이스 없이 적은 기록(최근 먼저). null = 아직
  const [notesError, setNotesError] = useState("")
  const [recording, setRecording] = useState(false) // 빠른 상담일지 양식을 열었는가
  const [searchParams, setSearchParams] = useSearchParams()
  const scheduleId = searchParams.get("schedule") // 홈 · 일정 화면의 '상담일지 작성'에서 왔으면 그 일정 번호 (4-7)
  const scheduleAt = searchParams.get("at")
  const kindParam = searchParams.get("kind")
  const noteKind = kindParam === "guardian" || kindParam === "teacher" || kindParam === "other" ? kindParam : undefined
  const [notesVersion, setNotesVersion] = useState(0) // 저장할 때마다 1씩 — 기록 목록을 다시 받는다 (결정 64: 일지는 일정 주소로 저장된다)
  const [notesPage, setNotesPage] = useState(0) // 기록 쪽 (0부터)
  const [printSpan, setPrintSpan] = useState<PrintSpan>(null) // 인쇄 창에서 고른 기간 (F22-j). null이면 전부
  const notesTop = useRef<HTMLDivElement>(null)

  useEffect(() => {
    async function load() {
      try {
        setData(await getStudentRuns(studentId)) // 학생 기본 정보와 검사 이력이 한 번에 온다
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId])

  // 케이스가 없는 학생일 때만 기록을 받는다 — 케이스가 있으면 아래에서 케이스 화면으로 보내니 묻지 않는다(열람 기록도 남기지 않게)
  const caseless = data !== null && data.student.case_id === null
  useEffect(() => {
    if (!caseless) {
      return
    }
    let stale = false
    getStudentNotes(studentId).then((rows) => { if (!stale) setNotes(rows) }, () => { if (!stale) setNotesError("기록을 불러오지 못했습니다.") })
    return () => {
      stale = true
    }
  }, [caseless, studentId, notesVersion])

  // 일지를 저장한 뒤 (결정 65): 학생 본인 일지였으면 상담이 시작됐으니 그 화면으로(홈의 ?schedule= 는 쓰였으니 지운다), 아니면 기록 목록만 다시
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

  // 외부 검사 결과를 적거나 고치거나 지운 뒤 (F10): 이력을 다시 받는다
  async function reloadRuns() {
    try {
      setData(await getStudentRuns(studentId))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  // 돌아가기(F18-f, back.ts): 거쳐 온 홈 · 학생 목록 · 일정 · 케이스 · 결과 화면으로, 그 밖의 화면에서 왔거나 앞 화면을 모르면 학생 목록으로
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
    dropVisit(`/students/${studentId}${location.search}`) // 거쳐 간 화면이 아니다 — 케이스 화면의 돌아가기가 여기로 왔다가 다시 넘겨지지 않게 (F18-f)
    return <Navigate to={`/cases/${data.student.case_id}${location.search}`} replace /> // replace : 뒤로 가기로 이 화면에 돌아오지 않게. 홈 일정의 ?schedule=&at= 는 그대로 넘긴다 (4-7)
  }

  return (
    <section className="case">
      <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
      {/* 인쇄할 때만 나오는 서류 (F22-h): 화면에는 보이지 않는다. 종이에는 아래의 화면 대신 이 양식과 검사 이력의 표가 찍힌다 */}
      {notes !== null && <CaseSheet student={data.student} notes={notes} span={printSpan} />}
      <div className="case-head">
        <h2>{data.student.name}</h2>
        <span className="muted student-seat">{data.student.display_code}</span>
        <StatusTag student={data.student} />
        <ConcernTag student={data.student} />
        <ConsentTag student={data.student} />
        <button type="button" className="line-button student-info-button" aria-expanded={editingStudent} onClick={() => setEditingStudent((open) => !open)}>학생 정보</button>
        <PrintRange seal={CASE_SHEET_TITLE} onSpan={setPrintSpan} />
        <Link className="fill-button start-assessment" to={`/assess?student=${data.student.id}`}>검사 시작</Link>
      </div>
      {editingStudent && (
        <Modal labelledBy="student-info-title" onClose={() => setEditingStudent(false)} className="form-modal">
          <StudentInfo
            titleId="student-info-title"
            studentId={data.student.id}
            onSaved={(saved) => { setData((current) => (current === null ? current : { ...current, student: { ...current.student, ...saved } })); setEditingStudent(false) }}
            onChanged={(saved) => setData((current) => (current === null ? current : { ...current, student: { ...current.student, ...saved } }))}
            onClose={() => setEditingStudent(false)}
          />
        </Modal>
      )}
      {/* 홈 · 일정 화면의 '상담일지 작성'으로 왔으면(?schedule=) 그 일정에 붙는 양식 (결정 64 · 65): 학생 본인 일지면 그 순간 상담이 시작되어 새 상담 화면으로 */}
      {scheduleId !== null && (
        <Modal labelledBy="log-form-title" onClose={() => setSearchParams({}, { replace: true })} className="form-modal">
          <LogForm key={scheduleId} titleId="log-form-title" fixedStudent={data.student}
            schedule={{ id: Number(scheduleId), starts_at: scheduleAt ?? nowISO(), relation: noteKind ?? "student" }}
            onSaved={afterLog} onCancel={() => setSearchParams({}, { replace: true })} />
        </Modal>
      )}
      {/* 기록 한 줄 (F9-a2-①b, 결정 53): 케이스를 열지 않고 적어 둔 기록 — 담임 상의 · 보호자 전화 · 복도에서 잠깐. 나이스 줄엔 들어가고, 접수하면 그 케이스의 '접수 전 기록'이 된다 */}
      <div className="quick-notes">
        <div className="quick-notes-head">
          <h3>상담일지</h3>
          <button type="button" className="line-button" aria-expanded={recording} onClick={() => setRecording((open) => !open)}>빠른 상담일지</button>
        </div>
        {recording && (
          <Modal labelledBy="quick-note-title" onClose={() => setRecording(false)} className="form-modal">
            <LogForm
              fixedStudent={data.student}
              quick
              titleId="quick-note-title"
              onSaved={() => { setRecording(false); afterLog() }}
              onCancel={() => setRecording(false)}
            />
          </Modal>
        )}
        {notesError && <p className="form-error">{notesError}</p>}
        {notes !== null && notes.length === 0 && !recording && <p className="muted">기록이 없습니다.</p>}
        {notes !== null && notes.length > 0 && (
          // tabIndex -1 : 쪽을 넘기면 목록 머리로 올리면서 초점도 여기로 (Pager의 top)
          <div className="notes-pages" ref={notesTop} tabIndex={-1}>
            <ul className="note-list">
              {pageSlice(notes, Math.min(notesPage, pageCount(notes.length, NOTES_PAGE) - 1), NOTES_PAGE).map((note) => (
                <QuickNoteItem
                  key={note.id}
                  note={note}
                  student={data.student}
                  onSaved={(saved) => setNotes((current) => sortNotes((current ?? []).map((one) => (one.id === saved.id ? saved : one))))}
                  onDiscarded={() => setNotes((current) => (current ?? []).filter((one) => one.id !== note.id))}
                />
              ))}
            </ul>
            <Pager page={Math.min(notesPage, pageCount(notes.length, NOTES_PAGE) - 1)} count={pageCount(notes.length, NOTES_PAGE)} onPage={setNotesPage} label="상담일지 쪽" top={notesTop} />
          </div>
        )}
      </div>
      <RunTable runs={data.runs} external={data.external_results} drawings={data.drawing_records} studentId={data.student.id} onChanged={reloadRuns} span={printSpan} />
    </section>
  )
}

// 기록 한 줄 한 건 — '고치기'는 같은 작은 양식을 창으로 열고(결정 69), '지우기'는 묻지 않는다(폐기 대기 — 접수하면 그 케이스의 '지운 일지'에서 되살릴 수 있다, P5-5)
function QuickNoteItem({ note, student, onSaved, onDiscarded }: {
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
      <div className="note-when">{dateText(note.held_at, todayISO())} {timeText(note.held_at)}, {NOTE_KIND_LABEL[note.kind]}</div>
      {/* 버튼은 날짜 줄 바로 다음이다 (F22-f): 화면에서 날짜 줄의 오른쪽 끝에 놓인다 */}
      <div className="note-actions">
        <button type="button" className="line-button" onClick={() => setEditing(true)}>수정</button>
        <button type="button" className="line-button" onClick={handleDelete}>삭제</button>
      </div>
      <Clamp lines={6} className="note-content">{note.content}</Clamp>
      <p className="note-neis">{quickNoteSummary(note)}</p>
      {error && <p className="form-error">{error}</p>}
      {editing && (
        // 고치기는 창으로 (결정 69)
        <Modal labelledBy="quick-note-edit-title" onClose={() => setEditing(false)} className="form-modal">
          <QuickNoteForm
            studentId={student.id}
            studentName={student.name}
            studentLabel={studentLabel(student)}
            note={note}
            titleId="quick-note-edit-title"
            onSaved={(saved) => { setEditing(false); onSaved(saved) }}
            onCancel={() => setEditing(false)}
          />
        </Modal>
      )}
    </li>
  )
}

export default StudentPage
