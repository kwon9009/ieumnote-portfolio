import { useEffect, useId, useRef, useState, type SubmitEvent, type ReactNode } from "react"

import {
  ApiError,
  createNote,
  getNeisTypes,
  updateNote,
  updateSchedule,
  writeScheduleLog,
} from "../api"
import { nowISO } from "../format"
import { NOTE_KIND_LABEL, NOTE_METHOD_LABEL } from "../labels"
import { confirmLeave, useDraft } from "../draft"
import {
  defaultMethod,
  lastMinutes,
  lastNeisType,
  LOG_EXAMPLE,
  mentionsNeisField,
  MINUTE_CHOICES,
  namesInLine,
  PLAN_EXAMPLE,
} from "../notes"
import AiDraft from "./AiDraft"
import type { DraftOut, NeisTypes, NoteKind, NoteMethod, NoteOut } from "../types"

// 분. 같은 대상의 지난 일지가 있으면 그 값을 쓴다
const DEFAULT_MINUTES: Record<NoteKind, number> = {
  student: 45,
  guardian: 20,
  teacher: 20,
  other: 20,
}

function defaultMinutes(history: NoteOut[], kind: NoteKind): number {
  return lastMinutes(history, kind) ?? DEFAULT_MINUTES[kind]
}

// 상담일지를 쓰고 고치는 양식. note가 있으면 그 일지를 고친다
function NoteForm({
  caseId,
  note,
  history = [],
  studentName,
  initialHeldAt,
  initialKind,
  scheduleId,
  aside,
  onSaved,
  onCancel,
}: {
  caseId: string
  scheduleId?: number // 예정 일정에 쓰는 일지면 그 일정의 번호
  note?: NoteOut
  history?: NoteOut[] // 이 케이스의 일지(최신순). 기본값에 쓴다
  studentName?: string // 나이스 문장에 들어 있으면 경고한다
  initialHeldAt?: string // "2026-10-24T14:00". 새로 쓸 때만
  initialKind?: NoteKind // 새로 쓸 때만. 비우면 학생
  aside?: ReactNode // 제목 줄 오른쪽에 놓을 것
  onSaved: (saved: NoteOut) => void
  onCancel?: () => void
}) {
  const firstKind: NoteKind = note ? note.kind : (initialKind ?? "student")
  const initial = note
    ? {
        heldAt: note.held_at.slice(0, 16),
        kind: note.kind,
        content: note.content,
        nextPlan: note.next_plan || "",
        method: note.method,
        minutes: note.minutes,
        neisType: note.neis_type ?? "",
        neisLine: note.neis_line ?? "",
      }
    : {
        heldAt: initialHeldAt ? initialHeldAt.slice(0, 16) : nowISO(),
        kind: firstKind,
        content: "",
        nextPlan: "",
        method: defaultMethod(firstKind),
        minutes: defaultMinutes(history, firstKind),
        neisType: lastNeisType(history, firstKind),
        neisLine: "",
      }
  const contentRef = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (initialHeldAt) {
      contentRef.current?.focus() // 일시는 채워져 있으므로 내용부터 적게 한다
    }
  }, [initialHeldAt])
  const [heldAt, setHeldAt] = useState(initial.heldAt)
  const [kind, setKind] = useState<NoteKind>(initial.kind)
  const [content, setContent] = useState(initial.content)
  const [nextPlan, setNextPlan] = useState(initial.nextPlan)
  const [method, setMethod] = useState<NoteMethod>(initial.method)
  // 방법을 직접 골랐으면 대상을 바꿔도 유지한다
  const [methodTouched, setMethodTouched] = useState(note !== undefined)
  const [minutes, setMinutes] = useState<number | null>(initial.minutes)
  const [neisType, setNeisType] = useState(initial.neisType)
  const [neisLine, setNeisLine] = useState(initial.neisLine)
  const [neisOpen, setNeisOpen] = useState(false)
  const [neisTypes, setNeisTypes] = useState<NeisTypes | null>(null)
  const [neisError, setNeisError] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const fieldsId = useId()

  useEffect(() => {
    if (neisOpen && neisTypes === null) {
      getNeisTypes()
        .then(setNeisTypes)
        .catch(() =>
          setNeisError("상담구분 목록을 불러오지 못했습니다. 잠시 뒤 '변경'을 다시 눌러 주세요."),
        )
    }
  }, [neisOpen, neisTypes])

  // 대상을 바꾸면 직접 고치지 않은 값만 새 대상의 기본값으로 바꾼다
  function changeKind(value: NoteKind) {
    if (!methodTouched) {
      setMethod(defaultMethod(value))
    }
    if (minutes === defaultMinutes(history, kind)) {
      setMinutes(defaultMinutes(history, value))
    }
    setNeisType(
      note ? (value === note.kind ? (note.neis_type ?? "") : "") : lastNeisType(history, value),
    )
    setKind(value)
  }

  const dirty = note
    ? content !== note.content ||
      nextPlan !== (note.next_plan || "") ||
      heldAt !== note.held_at.slice(0, 16) ||
      kind !== note.kind ||
      method !== note.method ||
      minutes !== note.minutes ||
      neisType !== (note.neis_type ?? "") ||
      neisLine !== (note.neis_line ?? "")
    : content.trim() !== "" || nextPlan.trim() !== "" || neisLine.trim() !== ""
  useDraft(dirty)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      let saved: NoteOut
      if (note) {
        // null은 '바꾸지 않음'이라 지운 칸은 빈 문자열로 보낸다
        saved = await updateNote(note.id, {
          held_at: heldAt,
          kind,
          content,
          next_plan: nextPlan,
          method,
          minutes,
          neis_type: neisType,
          neis_line: neisLine.trim(),
        })
      } else if (scheduleId !== undefined) {
        // 일시나 대상을 고쳤으면 일정을 먼저 맞춘 뒤 일지를 붙인다
        if (heldAt !== (initialHeldAt ?? "") || kind !== (initialKind ?? "student")) {
          await updateSchedule(scheduleId, { starts_at: heldAt, relation: kind })
        }
        saved = await writeScheduleLog(scheduleId, {
          content,
          next_plan: nextPlan || null,
          method,
          minutes,
          neis_type: neisType || null,
          neis_line: neisLine.trim() || null,
        })
      } else {
        saved = await createNote(caseId, {
          held_at: heldAt,
          kind,
          content,
          next_plan: nextPlan || null,
          method,
          minutes,
          neis_type: neisType || null,
          neis_line: neisLine.trim() || null,
        })
        setContent("")
        setNextPlan("")
        setNeisLine("")
        setKind("student") // 보호자 상담이 이어서 잘못 저장되지 않게 학생으로 되돌린다
        setMethod(defaultMethod("student"))
        setMethodTouched(false)
        setMinutes(defaultMinutes([saved, ...history], "student"))
        setNeisType(lastNeisType([saved, ...history], "student"))
        setNeisOpen(false)
      }
      onSaved(saved)
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."
      setError(message)
      if (mentionsNeisField(message)) {
        setNeisOpen(true) // 서버가 거절한 칸이 보이게 펼친다
      }
    } finally {
      setSaving(false)
    }
  }

  // 상세 일지는 바꾸고, 간결 일지는 비어 있을 때만 채운다
  function applyDraft(draft: DraftOut) {
    setContent(draft.content)
    if (neisLine.trim() === "" && draft.neis_line) setNeisLine(draft.neis_line)
    contentRef.current?.focus()
  }

  const lineWarning =
    neisLine && namesInLine(neisLine, studentName)
      ? "간결 일지에는 이름이나 학년반을 넣지 않습니다."
      : ""
  const blocked = note !== undefined && minutes === null // 상담 시간은 한번 적으면 비울 수 없다
  const typesForKind = neisTypes?.kinds[kind]?.types ?? []
  const group = neisTypes?.kinds[kind]?.group
  const minutesText = blocked
    ? "시간을 비울 수 없습니다. 수정할 값을 적어 주세요"
    : minutes === null
      ? "시간 안 적음"
      : `${minutes}분`
  const summary =
    kind === "other"
      ? `${NOTE_METHOD_LABEL[method]} ${minutesText}, 나이스에 업로드하지 않음`
      : `${NOTE_METHOD_LABEL[method]} ${minutesText}, ${neisType || "상담구분 없음"}, ${neisLine.trim() ? "간결 일지 적음" : "간결 일지 자동"}`

  return (
    <form className="note-form" onSubmit={handleSubmit}>
      <div className="note-form-head">
        <h3 id="note-edit-title">{note ? "상담일지 수정" : "상담일지 추가"}</h3>
        {aside}
      </div>
      <label>
        상담 일시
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
              name="kind"
              value={value}
              checked={kind === value}
              onChange={() => changeKind(value)}
            />
            {NOTE_KIND_LABEL[value]}
          </label>
        ))}
      </fieldset>
      <label>
        상세 일지 <span className="field-note">나이스 엑셀 파일에는 기록되지 않습니다</span>
        <textarea
          ref={contentRef}
          value={content}
          onChange={(e) => setContent(e.target.value)}
          rows={5}
          required
          placeholder={LOG_EXAMPLE}
        />
      </label>
      <AiDraft
        target={{ case_id: caseId, note_id: note?.id }}
        memo={content}
        kind={kind}
        neisType={neisType}
        disabled={saving}
        onApply={applyDraft}
      />
      <label>
        다음 계획
        <input
          value={nextPlan}
          onChange={(e) => setNextPlan(e.target.value)}
          placeholder={PLAN_EXAMPLE}
        />
      </label>
      <div className="note-neis-row">
        <span className="note-neis-label">나이스</span>
        <span className="note-neis-summary">{summary}</span>
        <button
          type="button"
          className="link-button"
          aria-expanded={neisOpen}
          aria-controls={fieldsId}
          onClick={() => setNeisOpen(!neisOpen)}
        >
          {neisOpen ? "접기" : "변경"}
        </button>
      </div>
      {neisOpen && (
        <div className="note-neis-fields" id={fieldsId}>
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
          <fieldset className="note-minutes">
            <legend>상담 시간</legend>
            {MINUTE_CHOICES.map((choice) => (
              <button
                key={choice}
                type="button"
                className="chip"
                aria-pressed={minutes === choice}
                onClick={() => setMinutes(choice)}
              >
                {choice}분
              </button>
            ))}
            <label className="note-minutes-own">
              직접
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
              />
            </label>
          </fieldset>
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
            <p className="muted note-neis-none">기타는 나이스에 업로드하지 않습니다.</p>
          )}
          <label>
            나이스용 간결 일지
            <input
              value={neisLine}
              maxLength={200}
              onChange={(e) => setNeisLine(e.target.value)}
              placeholder="비우면 자동 입력"
            />
          </label>
          {neisError && <p className="form-error">{neisError}</p>}
        </div>
      )}
      {lineWarning && (
        <p className="note-neis-warn" role="status">
          {lineWarning}
        </p>
      )}
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        {onCancel && (
          <button
            type="button"
            className="line-button"
            onClick={() => {
              if (confirmLeave()) onCancel?.()
            }}
          >
            취소
          </button>
        )}
        <button type="submit" className="fill-button" disabled={saving || blocked}>
          {saving ? "저장 중…" : "저장"}
        </button>
      </div>
    </form>
  )
}

export default NoteForm
