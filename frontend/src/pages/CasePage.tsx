import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router"

import { ApiError, discardNote, getCase, getStudentSchedule, restoreNote, updateCase, updateSchedule } from "../api"
import ConcernTag from "../components/ConcernTag"
import ConsentTag from "../components/ConsentTag"
import IntakeForm from "../components/IntakeForm"
import NoteForm from "../components/NoteForm"
import NoteGap from "../components/NoteGap"
import ScheduleForm from "../components/ScheduleForm"
import StudentInfo from "../components/StudentInfo"
import { clockText, dateText, nowISO, timeText, todayISO } from "../format"
import RunHistory from "../components/RunHistory"
import SoonTag from "../components/SoonTag"
import { NOTE_HEAD_LABEL, NOTE_KIND_LABEL, NOTE_METHOD_LABEL, RISK_LABEL, SCHEDULE_KIND_LABEL, STATUS_LABEL } from "../labels"
import type { CaseDetail, CaseStatus, CaseUpdate, NoteOut, RiskLevel, ScheduleItemOut, ScheduleStatus } from "../types"

const NOTES_SHOWN = 5 // 상담일지는 최근 5건부터 — 회기 전에 다시 읽는 것은 지난 몇 번. 그 전 것은 '이전 일지 N건 보기' (F4-2)

// 케이스 상세 화면: 학생 · 위험도 · 상태, 상담일지(최신순), 그 학생의 검사 이력. 화면 폭 1200px 이상이면 이름 줄 아래를 2단(두 열)으로 —
// 왼쪽 열은 이 케이스(상태 · 다음 일정 · 일지), 오른쪽 열은 이 학생의 검사 이력 · 추이. 화면 순서는 코드 순서 그대로 (F4-4-b, 결정 26)
// 위험도 · 상태는 머리에서 고르면 바로 저장되고, 종결도 여기서 한다 (4-5). 종결한 케이스는 읽기만 — 다시 온 학생은 새로 접수
// 케이스마다 새로 그린다(key) — '다시 접수'로 /cases/A → /cases/B로 갈 때 옛 화면의 상태(잠금 · 열어 둔 칸 · 옛 내용)가 남지 않게 (4-5 검토)
function CasePage() {
  const { caseId = "" } = useParams() // 주소 /cases/:caseId의 값 (글자). 타입상 없을 수도 있어서 빈 글자로 채워 둔다
  return <CaseView key={caseId} caseId={caseId} />
}

function CaseView({ caseId }: { caseId: string }) {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const scheduleId = searchParams.get("schedule") // 홈의 일정에서 '일지 쓰기'로 왔으면 그 일정 번호 — 일지를 저장하면 완료로 바꾼다 (4-7)
  const scheduleAt = searchParams.get("at") // 그 일정의 시각 — 새 일지의 상담 일시로
  const noteKind = searchParams.get("kind") === "guardian" ? ("guardian" as const) : undefined // 보호자 상담 일정에서 왔으면 일지 구분도 보호자 상담 (4-10)
  const [detail, setDetail] = useState<CaseDetail | null>(null) // null = 아직 불러오는 중
  const [editingStudent, setEditingStudent] = useState(false) // '학생 정보' 칸이 열려 있는가 (4-9-d)
  const [error, setError] = useState("")
  const [reloadCount, setReloadCount] = useState(0) // 일지를 저장할 때마다 1씩 늘려서, 아래 효과가 다시 케이스를 불러오게 한다
  const [saveError, setSaveError] = useState("") // 위험도 · 상태 · 종결이 실패한 이유
  const [busy, setBusy] = useState(false) // 저장하는 동안 고르기 · 단추를 잠근다
  const [closing, setClosing] = useState(false) // 종결 칸을 열었는가
  const [reopening, setReopening] = useState(false) // 종결한 케이스에서 '다시 접수' 칸을 열었는가
  const [noteDraft, setNoteDraft] = useState(false) // 새 상담일지 칸에 적던 글이 있는가 — 종결하기 전에 한 번 묻는다
  const [upcoming, setUpcoming] = useState<ScheduleItemOut[] | null>(null) // 이 학생의 앞으로 잡힌 일정 (가까운 순). null = 아직
  const [scheduling, setScheduling] = useState(false) // '일정 추가' 칸을 열었는가
  const [scheduleCount, setScheduleCount] = useState(0) // 일정을 잡거나 취소할 때마다 1씩 — 다음 일정을 다시 받는다
  const [upcomingError, setUpcomingError] = useState("") // 다음 일정을 못 받아 왔거나 취소가 실패한 이유 — '없음'으로 보이면 겹쳐 잡을 수 있어 따로 보인다
  const [allNotes, setAllNotes] = useState(false) // '이전 일지 N건 보기'를 눌렀는가. 접기는 두지 않는다
  const [revealId, setRevealId] = useState<number | null>(null) // 방금 저장 · 되살린 일지 — 여섯째 뒤로 가면(옛 날짜) 모두 펼친다: 저장한 일지가 '이전 일지' 뒤로 숨지 않게
  const notesList = useRef<HTMLUListElement>(null)
  // 펼치면 초점을 처음 드러난 일지로 — 누른 단추가 사라지며 초점이 화면 맨 위로 떨어지지 않게 (ScheduleRow의 focusAfter와 같은 까닭)
  useEffect(() => {
    if (allNotes) {
      (notesList.current?.children[NOTES_SHOWN] as HTMLElement | undefined)?.focus()
    }
  }, [allNotes])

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

  // 고치거나 되살린 일지: 다시 불러오고, 그 일지가 여섯째 뒤면 모두 펼친다
  function noteChanged(noteId: number) {
    setRevealId(noteId)
    reload()
  }

  // 새 일지를 저장한 뒤: 홈의 일정에서 '일지 쓰기'로 왔으면 그 일정을 완료로 — 홈 '지난 일정'에서 빠진다. 주소의 ?schedule= 은 한 번만 쓴다 (4-7)
  async function noteSaved(saved: NoteOut) {
    noteChanged(saved.id)
    if (scheduleId === null) {
      return
    }
    setSearchParams({}, { replace: true })
    try {
      await updateSchedule(Number(scheduleId), { status: "done" })
      setScheduleCount((count) => count + 1)
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  // 돌아가기: 들어온 곳으로(홈 · 학생 목록 · 결과 화면). 주소를 직접 쳐서 연 첫 페이지면 학생 목록으로 — 다른 화면의 '← 돌아가기'와 같은 규칙
  function goBack() {
    if (location.key === "default") {
      navigate("/students")
    } else {
      navigate(-1)
    }
  }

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
  const notesOpen = allNotes || (revealId !== null && detail.notes.findIndex((note) => note.id === revealId) >= NOTES_SHOWN) // 이전 일지까지 보이는가

  return (
    <section className="case case-wide">
      <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>

      <div className="case-head">
        <h2>{detail.student.name}</h2>
        <span className="muted student-seat">{detail.student.display_code}</span>
        <ConcernTag student={detail.student} />
        <NoteGap student={detail.student} lastNoteAt={lastSessionAt} today={todayISO()} full />
        <ConsentTag student={detail.student} />
        <button type="button" className="line-button student-info-button" aria-expanded={editingStudent} onClick={() => setEditingStudent((open) => !open)}>학생 정보</button>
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
      {/* 이름 줄 아래: 화면 폭 1200px 이상이면 2단(index.css .case-columns). 좁으면 감싸는 div가 없는 것과 같다(1단) */}
      <div className="case-columns">
        <div className="case-main">
          {editingStudent && (
            // 학생 정보 (4-9-d): 이름 · 자리 · 생년월일 · 관심군 — 학생의 것이라 종결한 케이스에서도 고칠 수 있다
            <StudentInfo
              studentId={detail.student.id}
              onSaved={(saved) => { setDetail((current) => (current === null ? current : { ...current, student: { ...current.student, ...saved } })); setEditingStudent(false) }}
              onClose={() => setEditingStudent(false)}
            />
          )}
          <p className="muted case-meta">
            {closed ? (
              <>
                {STATUS_LABEL.closed} · {dateText(detail.opened_at, todayISO())} 접수
                {detail.closed_at && <> · {dateText(detail.closed_at, todayISO())} 종결</>}
              </>
            ) : (
              <>
                {/* 상태: 진행 중 ↔ 모니터링. 종결은 따로 — 되돌릴 수 없어서 칸을 열어 한 번 더 묻는다 */}
                <select
                  className="status-select"
                  value={detail.status}
                  aria-label="상태"
                  disabled={busy}
                  onChange={(e) => change({ status: e.target.value as CaseStatus })}
                >
                  <option value="open">{STATUS_LABEL.open}</option>
                  <option value="monitoring">{STATUS_LABEL.monitoring}</option>
                </select>
                {" · "}{dateText(detail.opened_at, todayISO())} 접수
                <span className="case-meta-action">{" · "}<button type="button" className="line-button" onClick={() => setClosing(true)} disabled={busy || closing}>종결하기</button></span>  {/* 인쇄할 땐 버튼과 앞의 ' · '를 함께 뺀다 */}
              </>
            )}
          </p>
          {detail.summary && <p className="muted case-summary">{detail.summary}</p>}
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
                        {dateText(item.starts_at, todayISO())} {clockText(item.starts_at)} · {SCHEDULE_KIND_LABEL[item.kind] ?? item.kind}
                        {item.assessment_name && ` · ${item.assessment_name}`}
                        {item.note && ` · ${item.note}`}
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
              {!scheduling && (
                <div className="case-next-add">
                  <button type="button" className="line-button" onClick={() => setScheduling(true)}>일정 추가</button>
                </div>
              )}
            </div>
          )}
          {!closed && scheduling && (
            <ScheduleForm
              fixedStudent={detail.student}
              onSaved={() => { setScheduling(false); setScheduleCount((count) => count + 1) }}
              onCancel={() => setScheduling(false)}
            />
          )}
          {saveError && <p className="form-error">{saveError}</p>}

          {closing && (
            <CloseForm
              initial={detail.summary ?? ""}
              busy={busy}
              onCancel={() => setClosing(false)}
              onClose={async (summary) => {
                // 새 상담일지 칸에 적던 글은 종결하면 사라진다(칸이 닫힌다) — 저장하지 않은 글이 있으면 한 번 묻는다
                if (noteDraft && !window.confirm("적던 상담일지가 있습니다. 저장하지 않고 종결할까요?")) {
                  return
                }
                if (await change({ status: "closed", summary })) {
                  setClosing(false)
                }
              }}
            />
          )}

          {closed ? (
            // 종결한 케이스엔 일지를 더 쓰지 않는다. 다시 온 학생은 새 케이스로 — 접수 사유를 적을 수 있게 같은 접수 칸을 연다
            reopening ? (
              <IntakeForm
                studentId={detail.student.id}
                title="다시 접수"
                onOpened={(newCaseId) => navigate(`/cases/${newCaseId}${location.search}`, { replace: true })} // replace : 뒤로 가기가 종결 화면으로 돌아오지 않게. ?schedule=&at= 는 새 케이스로 (4-7)
                onCancel={() => setReopening(false)}
              />
            ) : (
              <div className="case-closed-actions">
                <button type="button" className="line-button" onClick={() => setReopening(true)}>다시 접수</button>
              </div>
            )
          ) : (
            // 상담일지가 먼저 — 회기 전엔 지난 일지 · 다음 계획을 읽고 쓴다. 검사는 오른쪽 열(좁으면 아래) (4-2-d 검토 · F4-4-b)
            <NoteForm key={`${scheduleAt ?? "new"}-${noteKind ?? "student"}`} caseId={caseId} history={detail.notes} studentName={detail.student.name} initialHeldAt={scheduleAt ?? undefined} initialKind={noteKind} onSaved={noteSaved} onDirtyChange={setNoteDraft} aside={<><SoonTag name="ai_draft" /><SoonTag name="transcript" /></>} />
          )}
          <h3>상담일지 · {detail.notes.length}건</h3>
          {detail.notes.length === 0 ? (
            <p className="muted">상담일지가 없습니다.</p>
          ) : (
            // 접힌 일지도 부품은 남겨 둔다(hidden — 화면엔 그리지 않고, 고치는 중이면 보인다): 위에 새 일지가 들어와 고치던 일지가 여섯째로 밀려도 고치던 입력창과 적던 글이 사라지지 않게
            <ul className="note-list" ref={notesList}>
              {detail.notes.map((note, index) => (
                <NoteItem key={note.id} studentName={detail.student.name}
                caseId={caseId}
                note={note}
                session={sessions.includes(note) ? sessions.length - sessions.indexOf(note) : null}
                readOnly={closed}
                hidden={!notesOpen && index >= NOTES_SHOWN}
                onSaved={noteChanged}
                onChanged={reload}
                />
              ))}
            </ul>
          )}
          {!notesOpen && detail.notes.length > NOTES_SHOWN && (
            <button type="button" className="link-button notes-more" onClick={() => setAllNotes(true)}>이전 일지 {detail.notes.length - NOTES_SHOWN}건 보기</button>
          )}
          {detail.discarded_notes.length > 0 && <DiscardedNotes notes={detail.discarded_notes} readOnly={closed} onChanged={reload} onRestored={noteChanged} />}
        </div>
        {/* 오른쪽 열(좁으면 아래) — 검사는 케이스가 아니라 학생에게 붙는다: 그 학생의 점수 추이(4-3) + 검사 이력 전체(2-5 ③-b).
            케이스와 이어 읽는 내용이라 따로 된 영역(aside)이 아니라 div */}
        <div className="case-side">
          <RunHistory studentId={detail.student.id} />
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

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    onClose(summary)
  }

  return (
    <form className="note-form case-close" onSubmit={handleSubmit}>
      <h3>종결</h3>
      <label>
        케이스 요약 (선택)
        <textarea value={summary} onChange={(e) => setSummary(e.target.value)} rows={3} maxLength={500} />
      </label>
      <p className="muted">종결하면 이 케이스는 읽기만 할 수 있습니다. 다시 온 학생은 새로 접수합니다.</p>
      <div className="note-form-buttons">
        <button type="submit" className="fill-button" disabled={busy}>{busy ? "저장 중…" : "종결하기"}</button>
        <button type="button" className="line-button" onClick={onCancel} disabled={busy}>취소</button>
      </div>
    </form>
  )
}

// 일지 카드의 나이스 한 줄 (F9-a): 방법 · 걸린 시간 · 상담구분(· 한 줄). 시간 · 상담구분 · 한 줄이 다 비면(이행 전 일지) '아직 안 채움' 한 토막 —
// 지난 일지마다 긴 빈칸 설명이 붙지 않게(인쇄에선 뺀다). '기타'는 상담구분이 없다
function neisSummary(note: NoteOut): { text: string; empty: boolean } {
  const empty = note.minutes === null && note.neis_type === null && !note.neis_line
  if (empty) {
    return { text: "나이스 · 아직 안 채움", empty }
  }
  const parts = [NOTE_METHOD_LABEL[note.method], note.minutes === null ? "시간 안 적음" : `${note.minutes}분`]
  if (note.kind !== "other") {
    parts.push(note.neis_type ?? "상담구분 없음")
  }
  if (note.neis_line) {
    parts.push(note.neis_line)
  }
  return { text: `${note.kind === "other" ? "나이스 분류 없음" : "나이스"} · ${parts.join(" · ")}`, empty }
}

// 일지 머리의 이름: 학생 회기는 'N회기', 접수 전 기록(F9-a2-①b — 케이스 없이 적어 두었다가 접수 때 붙은 기록 한 줄)은 '접수 전 기록 · 누구와', 그 밖은 누구와의 이름
function noteHead(note: NoteOut, session: number | null): string {
  if (session !== null) {
    return `${session}회기`
  }
  if (note.pre_intake) {
    return `접수 전 기록 · ${NOTE_KIND_LABEL[note.kind]}`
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
  hidden: boolean // '이전 일지' 뒤로 접혀 있는가 — 그래도 고치는 중이면 보인다
  onSaved: (noteId: number) => void // 고친 뒤 부모에게 "다시 불러와 주세요"(그 일지가 접힌 자리로 가면 펼친다)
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
    return null
  }

  // tabIndex -1 : '이전 일지 N건 보기'를 누른 뒤 초점을 받을 수 있게 (Tab 순서엔 안 들어감)
  if (editing && !readOnly) {
    return (
      <li className="note" tabIndex={-1}>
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
      </li>
    )
  }

  return (
    <li className="note" data-kind={note.kind} data-pre-intake={note.pre_intake || undefined} tabIndex={-1}>
      <div className="note-when">
        {dateText(note.held_at, todayISO())} {timeText(note.held_at)} · {noteHead(note, session)}
      </div>
      <p className="note-content">{note.content}</p>
      {note.next_plan && <p className="note-plan">다음 계획 — {note.next_plan}</p>}
      <p className="note-neis" data-empty={neisSummary(note).empty}>{neisSummary(note).text}</p>
      {!readOnly && (
        <div className="note-actions">
          <button type="button" className="line-button" onClick={() => setEditing(true)}>고치기</button>
          <button type="button" className="line-button" onClick={handleDelete}>지우기</button>
        </div>
      )}
      {error && <p className="form-error">{error}</p>}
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
        {open ? "지운 일지 접기" : `지운 일지 ${notes.length}건 보기`}
      </button>
      {open && (
        <ul id="discarded-notes" className="note-list">
          {notes.map((note) => (
            <li key={note.id} className="note note-discarded" data-kind={note.kind}>
              <div className="note-when">
                {dateText(note.held_at, todayISO())} {timeText(note.held_at)} · {noteHead(note, null)}{note.discarded_at && ` · ${dateText(note.discarded_at, todayISO())} 지움`}
              </div>
              <p className="note-content">{note.content}</p>
              {!readOnly && (
                <div className="note-actions">
                  <button type="button" className="line-button" disabled={busy} onClick={() => restore(note)}>되살리기</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {error && <p className="form-error">{error}</p>}
    </div>
  )
}

export default CasePage
