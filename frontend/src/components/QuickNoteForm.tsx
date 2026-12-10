// QuickNoteForm.tsx: 케이스 없는 학생의 '기록 한 줄' (F9-a2-①b, 결정 38 · 53) — 새로 적기와 고치기를 같이 맡는다

import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, createStudentNote, getNeisTypes, updateNote } from "../api"
import { nowISO } from "../format"
import { NOTE_KIND_LABEL, NOTE_METHOD_LABEL } from "../labels"
import type { NeisTypes, NoteKind, NoteMethod, NoteOut } from "../types"
import { confirmLeave, useDraft } from "../draft"
import KeepWords from "./KeepWords"
import { namesInLine } from "./NoteForm"

const QUICK_MINUTES = 10 // 기본 걸린 시간 — 복도 · 교무실에서 잠깐(담임 상의 · 보호자 전화). 회기(45분)는 케이스에서 쓴다

// 방법 기본값은 '누구와'에 따라 — 보호자는 전화가 흔하다 (NoteForm과 같은 규칙)
function defaultMethod(kind: NoteKind): NoteMethod {
  return kind === "guardian" ? "phone" : "in_person"
}

// 기록 한 줄의 나이스 요약 — 학생 화면의 기록 목록에 흐린 한 줄(케이스 화면의 일지 요약과 같은 말). '기타'는 상담구분이 없다
export function quickNoteSummary(note: NoteOut): string {
  const parts = [NOTE_METHOD_LABEL[note.method], note.minutes === null ? "시간 안 적음" : `${note.minutes}분`]
  if (note.kind !== "other") {
    parts.push(note.neis_type ?? "상담구분 없음")
  }
  if (note.neis_line) {
    parts.push(note.neis_line)
  }
  return note.kind === "other" ? `나이스에 업로드하지 않음, ${parts.join(" ")}` : `나이스 ${parts[0]} ${parts[1]}${parts.slice(2).map((one) => `, ${one}`).join("")}`
}

// 기록 한 줄 (결정 53): 학생 목록 · 전교생 찾기의 줄에서 '기록'을 누르면 창으로, 학생 화면에선 그 자리에 — 누구와 · 방법 · 걸린 시간 · 상담구분 · 나이스 한 줄 · 메모 한 줄.
// 다른 상담 도구 '빠른 상담일지'의 축소판: 상세 일지 칸(상담 내용 · 다음 계획)은 두지 않는다 — 상세 기록은 케이스에서. 케이스를 만들지 않고 저장하고, 나이스 줄엔 들어가며,
// 나중에 접수하면 그 케이스의 '접수 전 기록'으로 붙는다. 담당 없는 학생이면 적는 내가 담당이 된다(결정 17). note가 있으면 그 기록을 고치는 양식
function QuickNoteForm({ studentId, studentName, studentLabel, titleId, note, onSaved, onCancel }: {
  studentId: number | string
  studentName: string // 나이스 한 줄에 이름이 섞이면 경고 (F9-a)
  studentLabel: string // 제목의 '강하루 2-1-07' — 어느 학생의 기록인지 창에서도 보이게
  titleId?: string // 창(Modal)이 제목을 창 이름으로 읽게
  note?: NoteOut // 있으면 고치기
  onSaved: (saved: NoteOut) => void
  onCancel: () => void
}) {
  const initial = note
    ? { heldAt: note.held_at.slice(0, 16), kind: note.kind, method: note.method, minutes: note.minutes, neisType: note.neis_type ?? "", neisLine: note.neis_line ?? "", content: note.content }
    : { heldAt: nowISO(), kind: "student" as NoteKind, method: "in_person" as NoteMethod, minutes: QUICK_MINUTES as number | null, neisType: "", neisLine: "", content: "" }
  const [heldAt, setHeldAt] = useState(initial.heldAt)
  const [kind, setKind] = useState<NoteKind>(initial.kind)
  const [method, setMethod] = useState<NoteMethod>(initial.method)
  const [methodTouched, setMethodTouched] = useState(note !== undefined) // 방법을 직접 골랐으면 '누구와'를 바꿔도 따라 바꾸지 않는다
  const [minutes, setMinutes] = useState<number | null>(initial.minutes)
  const [neisType, setNeisType] = useState(initial.neisType)
  const [neisLine, setNeisLine] = useState(initial.neisLine)
  const [content, setContent] = useState(initial.content)
  const [neisTypes, setNeisTypes] = useState<NeisTypes | null>(null) // 상담구분 목록(서버의 data/neis_types.json) — 열 때 한 번
  const [listError, setListError] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 저장 방지)
  useDraft(content !== initial.content || neisLine !== initial.neisLine) // 적던 글이 있으면 닫을 때 묻는다 (결정 69)

  useEffect(() => {
    getNeisTypes().then(setNeisTypes).catch(() => setListError("상담구분 목록을 불러오지 못했습니다. 비운 채 저장할 수 있습니다."))
  }, [])

  // '누구와'를 바꾸면 방법 기본값과 상담구분 목록이 바뀐다 — 고치기에서 저장된 '누구와'로 돌아오면 저장된 상담구분을 되살린다
  function changeKind(value: NoteKind) {
    if (!methodTouched) {
      setMethod(defaultMethod(value))
    }
    setNeisType(note && value === note.kind ? note.neis_type ?? "" : "")
    setKind(value)
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      const saved = note
        // 고치기: 상담구분 · 한 줄을 지웠으면 ""를 보내야 지워진다 (null은 '안 바꿈')
        ? await updateNote(note.id, { held_at: heldAt, kind, content, method, minutes, neis_type: neisType, neis_line: neisLine.trim() })
        : await createStudentNote(studentId, { held_at: heldAt, kind, content, next_plan: null, method, minutes, neis_type: neisType || null, neis_line: neisLine.trim() || null })
      onSaved(saved) // 부모가 창 · 양식을 닫는다
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") // 진행 중 케이스가 있으면 서버의 409 문구가 그대로
      setSaving(false)
    }
  }

  const blocked = note !== undefined && minutes === null // 고치기에서 걸린 시간을 지운 채로는 저장하지 않는다(서버는 '비울 수 없음')
  const typesForKind = neisTypes?.kinds[kind]?.types ?? []
  const group = neisTypes?.kinds[kind]?.group
  const lineWarning = neisLine && namesInLine(neisLine, studentName)
    ? "간결 일지에는 이름이나 학년반을 넣지 않습니다."
    : ""

  return (
    <form className="note-form quick-note" onSubmit={handleSubmit}>
      <h3 id={titleId}>{note ? "빠른 상담일지 수정" : "빠른 상담일지"} <span className="muted"><KeepWords text={studentLabel} /></span></h3>
      <div className="quick-note-row">
        <label>
          일시
          <input type="datetime-local" value={heldAt} onChange={(e) => setHeldAt(e.target.value)} required />
        </label>
        <fieldset className="note-kind">
          <legend>관계</legend>
          {(Object.keys(NOTE_KIND_LABEL) as NoteKind[]).map((value) => (
            <label key={value}>
              <input type="radio" name="quick-kind" value={value} checked={kind === value} onChange={() => changeKind(value)} />
              {NOTE_KIND_LABEL[value]}
            </label>
          ))}
        </fieldset>
      </div>
      <div className="quick-note-row">
        <label>
          방법
          <select value={method} onChange={(e) => { setMethod(e.target.value as NoteMethod); setMethodTouched(true) }}>
            {(Object.keys(NOTE_METHOD_LABEL) as NoteMethod[]).map((value) => <option key={value} value={value}>{NOTE_METHOD_LABEL[value]}</option>)}
          </select>
        </label>
        <label>
          상담 시간
          <span className="quick-note-unit">
            {/* 1분보다 작게 치면(0 · 빈칸) '시간 안 적음' — 0분 상담은 없다 */}
            <input type="number" min={1} max={600} value={minutes ?? ""} onChange={(e) => setMinutes(e.target.value !== "" && Number(e.target.value) >= 1 ? Number(e.target.value) : null)} /> 분
          </span>
        </label>
        {kind !== "other" ? (
          <label>
            상담구분{group ? ` (${group})` : ""}
            <select value={neisType} onChange={(e) => setNeisType(e.target.value)} disabled={neisTypes === null}>
              <option value="">선택</option>
              {typesForKind.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
        ) : (
          <span className="muted quick-note-none">기타는 나이스에 업로드하지 않습니다</span>
        )}
      </div>
      <label>
        나이스용 간결 일지
        <input value={neisLine} maxLength={200} onChange={(e) => setNeisLine(e.target.value)} placeholder="비우면 자동 입력" />
      </label>
      <label>
        메모 <span className="field-note">나이스 엑셀 파일에는 기록되지 않습니다</span>
        <input value={content} onChange={(e) => setContent(e.target.value)} required placeholder="내용 한 줄" />
      </label>
      {lineWarning && <p className="note-neis-warn" role="status">{lineWarning}</p>}
      {blocked && <p className="muted">시간을 입력해 주세요</p>}
      {listError && <p className="form-error">{listError}</p>}
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onCancel() }} disabled={saving}>취소</button>
        <button type="submit" className="fill-button" disabled={saving || blocked}>{saving ? "저장 중…" : "저장"}</button>
      </div>
    </form>
  )
}

export default QuickNoteForm
