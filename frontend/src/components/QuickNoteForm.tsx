import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, createStudentNote, getNeisTypes, updateNote } from "../api"
import { nowISO } from "../format"
import { NOTE_KIND_LABEL, NOTE_METHOD_LABEL } from "../labels"
import type { NeisTypes, NoteKind, NoteMethod, NoteOut } from "../types"
import { confirmLeave, useDraft } from "../draft"
import { defaultMethod, namesInLine, QUICK_MINUTES } from "../notes"
import KeepWords from "./KeepWords"

export function quickNoteSummary(note: NoteOut): string {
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
  return note.kind === "other"
    ? `나이스에 업로드하지 않음, ${parts.join(" ")}`
    : `나이스 ${parts[0]} ${parts[1]}${parts
        .slice(2)
        .map((one) => `, ${one}`)
        .join("")}`
}

// 케이스 없이 적는 짧은 기록. 나중에 접수하면 그 케이스에 붙는다
// note가 있으면 그 기록을 고친다
function QuickNoteForm({
  studentId,
  studentName,
  studentLabel,
  titleId,
  note,
  onSaved,
  onCancel,
}: {
  studentId: number | string
  studentName: string // 나이스 문장에 들어 있으면 경고한다
  studentLabel: string // "강하루 2-1-07"
  titleId?: string // 창 제목의 id
  note?: NoteOut
  onSaved: (saved: NoteOut) => void
  onCancel: () => void
}) {
  const initial = note
    ? {
        heldAt: note.held_at.slice(0, 16),
        kind: note.kind,
        method: note.method,
        minutes: note.minutes,
        neisType: note.neis_type ?? "",
        neisLine: note.neis_line ?? "",
        content: note.content,
      }
    : {
        heldAt: nowISO(),
        kind: "student" as NoteKind,
        method: "in_person" as NoteMethod,
        minutes: QUICK_MINUTES as number | null,
        neisType: "",
        neisLine: "",
        content: "",
      }
  const [heldAt, setHeldAt] = useState(initial.heldAt)
  const [kind, setKind] = useState<NoteKind>(initial.kind)
  const [method, setMethod] = useState<NoteMethod>(initial.method)
  // 방법을 직접 골랐으면 대상을 바꿔도 유지한다
  const [methodTouched, setMethodTouched] = useState(note !== undefined)
  const [minutes, setMinutes] = useState<number | null>(initial.minutes)
  const [neisType, setNeisType] = useState(initial.neisType)
  const [neisLine, setNeisLine] = useState(initial.neisLine)
  const [content, setContent] = useState(initial.content)
  const [neisTypes, setNeisTypes] = useState<NeisTypes | null>(null)
  const [listError, setListError] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  useDraft(content !== initial.content || neisLine !== initial.neisLine)

  useEffect(() => {
    getNeisTypes()
      .then(setNeisTypes)
      .catch(() => setListError("상담구분 목록을 불러오지 못했습니다. 비운 채 저장할 수 있습니다."))
  }, [])

  // 저장된 대상으로 돌아오면 저장된 상담구분을 되살린다
  function changeKind(value: NoteKind) {
    if (!methodTouched) {
      setMethod(defaultMethod(value))
    }
    setNeisType(note && value === note.kind ? (note.neis_type ?? "") : "")
    setKind(value)
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      const saved = note
        ? // null은 '바꾸지 않음'이라 지운 칸은 빈 문자열로 보낸다
          await updateNote(note.id, {
            held_at: heldAt,
            kind,
            content,
            method,
            minutes,
            neis_type: neisType,
            neis_line: neisLine.trim(),
          })
        : await createStudentNote(studentId, {
            held_at: heldAt,
            kind,
            content,
            next_plan: null,
            method,
            minutes,
            neis_type: neisType || null,
            neis_line: neisLine.trim() || null,
          })
      onSaved(saved)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  const blocked = note !== undefined && minutes === null // 상담 시간은 한번 적으면 비울 수 없다
  const typesForKind = neisTypes?.kinds[kind]?.types ?? []
  const group = neisTypes?.kinds[kind]?.group
  const lineWarning =
    neisLine && namesInLine(neisLine, studentName)
      ? "간결 일지에는 이름이나 학년반을 넣지 않습니다."
      : ""

  return (
    <form className="note-form quick-note" onSubmit={handleSubmit}>
      <h3 id={titleId}>
        {note ? "빠른 상담일지 수정" : "빠른 상담일지"}{" "}
        <span className="muted">
          <KeepWords text={studentLabel} />
        </span>
      </h3>
      <div className="quick-note-row">
        <label>
          일시
          <input
            type="datetime-local"
            value={heldAt}
            onChange={(e) => setHeldAt(e.target.value)}
            required
          />
        </label>
        <fieldset className="note-kind">
          <legend>관계</legend>
          {(Object.keys(NOTE_KIND_LABEL) as NoteKind[]).map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="quick-kind"
                value={value}
                checked={kind === value}
                onChange={() => changeKind(value)}
              />
              {NOTE_KIND_LABEL[value]}
            </label>
          ))}
        </fieldset>
      </div>
      <div className="quick-note-row">
        <label>
          방법
          <select
            value={method}
            onChange={(e) => {
              setMethod(e.target.value as NoteMethod)
              setMethodTouched(true)
            }}
          >
            {(Object.keys(NOTE_METHOD_LABEL) as NoteMethod[]).map((value) => (
              <option key={value} value={value}>
                {NOTE_METHOD_LABEL[value]}
              </option>
            ))}
          </select>
        </label>
        <label>
          상담 시간
          <span className="quick-note-unit">
            {/* 1보다 작은 값은 적지 않은 것으로 본다 */}
            <input
              type="number"
              min={1}
              max={600}
              value={minutes ?? ""}
              onChange={(e) =>
                setMinutes(
                  e.target.value !== "" && Number(e.target.value) >= 1
                    ? Number(e.target.value)
                    : null,
                )
              }
            />{" "}
            분
          </span>
        </label>
        {kind !== "other" ? (
          <label>
            상담구분{group ? ` (${group})` : ""}
            <select
              value={neisType}
              onChange={(e) => setNeisType(e.target.value)}
              disabled={neisTypes === null}
            >
              <option value="">선택</option>
              {typesForKind.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span className="muted quick-note-none">기타는 나이스에 업로드하지 않습니다</span>
        )}
      </div>
      <label>
        나이스용 간결 일지
        <input
          value={neisLine}
          maxLength={200}
          onChange={(e) => setNeisLine(e.target.value)}
          placeholder="비우면 자동 입력"
        />
      </label>
      <label>
        메모 <span className="field-note">나이스 엑셀 파일에는 기록되지 않습니다</span>
        <input
          value={content}
          onChange={(e) => setContent(e.target.value)}
          required
          placeholder="내용 한 줄"
        />
      </label>
      {lineWarning && (
        <p className="note-neis-warn" role="status">
          {lineWarning}
        </p>
      )}
      {blocked && <p className="muted">시간을 입력해 주세요</p>}
      {listError && <p className="form-error">{listError}</p>}
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button
          type="button"
          className="line-button"
          onClick={() => {
            if (confirmLeave()) onCancel()
          }}
          disabled={saving}
        >
          취소
        </button>
        <button type="submit" className="fill-button" disabled={saving || blocked}>
          {saving ? "저장 중…" : "저장"}
        </button>
      </div>
    </form>
  )
}

export default QuickNoteForm
