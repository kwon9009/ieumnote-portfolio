import { useEffect, useState } from "react"
import { Link, useParams } from "react-router"

import { ApiError, getCase } from "../api"
import NoteForm from "../components/NoteForm"
import { RISK_LABEL, STATUS_LABEL } from "../labels"
import type { CaseDetail, NoteOut } from "../types"

// 케이스 상세 화면: 학생 · 위험도 · 상태와 상담일지(최신순)
function CasePage() {
  const { caseId = "" } = useParams() // 주소 /cases/:caseId의 값 (글자). 타입상 없을 수도 있어서 빈 글자로 채워 둔다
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

    if (error) {
    return (
      <section>
        <p className="form-error">{error}</p>
        <Link to="/students">← 학생 목록으로</Link>
      </section>
    )
  }
  if (detail === null) {
    return <p className="muted">케이스를 불러오는 중…</p>
  }

    return (
    <section className="case">
      <Link to="/students">← 학생 목록으로</Link>

      <div className="case-head">
        <h2>{detail.student.display_code}</h2>
        <span className="risk" data-risk={detail.risk_level}>{RISK_LABEL[detail.risk_level]}</span>
      </div>
      <p className="muted">
        {STATUS_LABEL[detail.status]} · {detail.opened_at.slice(0, 10)} 시작
        {detail.closed_at && <span> · {detail.closed_at.slice(0, 10)} 종결</span>}
      </p>
      {detail.summary && <p>{detail.summary}</p>}
        <NoteForm caseId={caseId} onSaved={() => setReloadCount(reloadCount + 1)} />
      <h3>상담 일지 · {detail.notes.length}건</h3>
      {detail.notes.length === 0 ? (
        <p className="muted">아직 상담일지가 없습니다.</p>
      ) : (
        <ul className="note-list">
          {detail.notes.map((note, index) => (
            <NoteItem key={note.id} note={note} session={detail.notes.length - index} />
          ))}
        </ul>
      )}
    </section>
  )
}

// 상담일지 한 건. 최신순이라 맨 위가 가장 큰 회기 번호
function NoteItem({ note, session }: { note: NoteOut; session: number }) {
  return (
    <li className="note">
      <div className="note-when">
        {note.held_at.slice(0, 16).replace("T", " ")} · {session}회기
      </div>
      <p className="note-content">{note.content}</p>
      {note.next_plan && <p className="note-plan">다음 계획 — {note.next_plan}</p>}
    </li>
  )
}

export default CasePage
