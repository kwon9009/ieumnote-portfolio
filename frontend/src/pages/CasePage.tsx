import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router"

import { ApiError, deleteNote, getCase } from "../api"
import NoteForm from "../components/NoteForm"
import { dateText, timeText, todayISO } from "../format"
import RunHistory from "../components/RunHistory"
import { RISK_LABEL, STATUS_LABEL } from "../labels"
import type { CaseDetail, NoteOut } from "../types"

// 케이스 상세 화면: 학생 · 위험도 · 상태, 그 학생의 검사 이력, 상담일지(최신순)
function CasePage() {
  const { caseId = "" } = useParams() // 주소 /cases/:caseId의 값 (글자). 타입상 없을 수도 있어서 빈 글자로 채워 둔다
  const navigate = useNavigate()
  const location = useLocation()
  const [detail, setDetail] = useState<CaseDetail | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("")
  const [reloadCount, setReloadCount] = useState(0) // 일지를 저장할 때마다 1씩 늘려서, 아래 효과가 다시 케이스를 불러오게 한다

  // 처음 그려진 뒤, 그리고 caseId나 reloadCount가 바뀔 때마다: 그 케이스를 다시 불러온다
  useEffect(() => {
    async function loadCase() {
      try {
        setDetail(await getCase(caseId))
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    loadCase()
  }, [caseId, reloadCount]) // caseId나 reloadCount가 바뀌면 다시 불러온다

  // 일지를 쓰거나 고치거나 지운 뒤: 케이스를 다시 불러오게 한다
    function reload() {
        setReloadCount(reloadCount + 1)
    }

  // 돌아가기: 들어온 곳으로(홈 · 학생 목록 · 결과 화면). 주소를 직접 쳐서 연 첫 페이지면 학생 목록으로 — 다른 화면의 '← 돌아가기'와 같은 규칙
  function goBack() {
    if (location.key === "default") {
      navigate("/students")
    } else {
      navigate(-1)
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

    return (
    <section className="case">
      <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>

      <div className="case-head">
        <h2>{detail.student.display_code}</h2>
        <span className="risk" data-risk={detail.risk_level}>{RISK_LABEL[detail.risk_level]}</span>
        <Link className="start-assessment" to={`/assess?student=${detail.student.id}`}>검사 시작</Link>
      </div>
      <p className="muted">
        {STATUS_LABEL[detail.status]} · {dateText(detail.opened_at, todayISO())} 접수
        {detail.closed_at && <span> · {dateText(detail.closed_at, todayISO())} 종결</span>}
      </p>
      {detail.summary && <p className="muted">{detail.summary}</p>}
      {/* 상담일지가 먼저 — 회기 전엔 지난 일지 · 다음 계획을 읽고 쓴다. 검사는 아래 (4-2-d 검토) */}
        <NoteForm caseId={caseId} onSaved={reload} />
      <h3>상담일지 · {detail.notes.length}건</h3>
      {detail.notes.length === 0 ? (
        <p className="muted">상담일지가 없습니다.</p>
      ) : (
        <ul className="note-list">
          {detail.notes.map((note, index) => (
            <NoteItem key={note.id}
            caseId={caseId}
            note={note} 
            session={detail.notes.length - index} 
            onChanged={reload}
            />
          ))}
        </ul>
      )}
      {/* 검사는 케이스가 아니라 학생에게 붙는다 — 그 학생의 점수 추이(4-3) + 검사 이력 전체(2-5 ③-b) */}
      <RunHistory studentId={detail.student.id} />
    </section>
  )
}

// 상담일지 한 건. "고치기"를 누르면 그 자리가 고치기 폼으로 바뀐다
function NoteItem({ caseId, note, session, onChanged }: {
  caseId: string
  note: NoteOut
  session: number
  onChanged: () => void // 고치거나 지운 뒤 부모에게 "다시 불러와 주세요"
}) {
  const [editing, setEditing] = useState(false) // 지금 고치는 중인가
  const [error, setError] = useState("")

  async function handleDelete() {
    // 진짜로 지운다(MVP는 진짜 삭제). 되돌릴 수 없으니 한 번 더 묻는다
    if (!window.confirm("이 상담일지를 지울까요? 지우면 되돌릴 수 없습니다.")) {
      return
    }
    try {
      await deleteNote(note.id)
      onChanged()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
}

  if (editing) {
    return (
      <li className="note">
        <NoteForm
          caseId={caseId}
          note={note}
          onSaved={() => {
            setEditing(false)
            onChanged()
          }}
          onCancel={() => setEditing(false)}
        />
      </li>
    )
  }

  return (
    <li className="note">
      <div className="note-when">
        {dateText(note.held_at, todayISO())} {timeText(note.held_at)} · {session}회기
      </div>
      <p className="note-content">{note.content}</p>
      {note.next_plan && <p className="note-plan">다음 계획 — {note.next_plan}</p>}
      <div className="note-actions">
        <button type="button" onClick={() => setEditing(true)}>고치기</button>
        <button type="button" onClick={handleDelete}>지우기</button>
      </div>
      {error && <p className="form-error">{error}</p>}
    </li>
  )
}


export default CasePage
