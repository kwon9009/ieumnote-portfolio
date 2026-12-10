// NoteForm.tsx: 상담 기록 폼 — 새로 쓰기와 고치기를 같이 맡는다

import { useEffect, useId, useRef, useState, type SubmitEvent, type ReactNode } from "react"

import { ApiError, createNote, getNeisTypes, updateNote, updateSchedule, writeScheduleLog } from "../api"
import { nowISO } from "../format"
import { NOTE_KIND_LABEL, NOTE_METHOD_LABEL } from "../labels"
import { confirmLeave, useDraft } from "../draft"
import AiDraft from "./AiDraft"
import { LOG_EXAMPLE, PLAN_EXAMPLE } from "./LogForm"
import type { DraftOut, NeisTypes, NoteKind, NoteMethod, NoteOut } from "../types"

const MINUTE_CHOICES = [10, 20, 30, 45, 50, 60] // 걸린 시간 선택 버튼(담임 상의 10분 · 보호자 전화 20분 · 회기 45~60분) — 그 밖은 '직접'
// '누구와'마다 첫 기본값: 학생은 수업 한 시간(중학교 기준 — 학교급 설정은 F14 학교별 프로필에서), 그 밖은 20분. 같은 '누구와'의 지난 일지가 있으면 그 값이 먼저
const DEFAULT_MINUTES: Record<NoteKind, number> = { student: 45, guardian: 20, teacher: 20, other: 20 }
const SEAT_CODE = /(?<!\d)\d-\d{1,2}-\d{1,2}(?!\d)/ // '2-1-07' 꼴(앞뒤에 숫자가 더 붙은 날짜 2026-11-05는 아님) — 나이스 한 줄에 학생 코드가 섞이면 경고
const CLASS_WORDS = /\d학년 ?\d{1,2}반/ // '2학년 1반' 꼴 — 가이드는 학년-반도 개인식별정보로 본다
const PARTICLES = "(가|이|는|은|을|를|와|과|의|에게|도|랑)" // 이름만 부르는 꼴('하루가 …')을 잡는다 — '하루 종일'은 잡지 않게 조사가 붙을 때만
const NEIS_FIELD_WORDS = ["걸린 시간", "나이스 한 줄", "상담구분", "방법을"] // 서버 422 문장이 이 칸을 가리키면 접힌 묶음을 펼쳐 보여 준다

// 방법 기본값은 '누구와'에 따라 — 보호자는 전화가 흔하다
function defaultMethod(kind: NoteKind): NoteMethod {
  return kind === "guardian" ? "phone" : "in_person"
}

// 새로 쓸 때의 기본값은 같은 '누구와'의 지난 일지에서(목록은 최신순): 걸린 시간 · 상담구분.
// 접수 전 기록(F9-a2-①b — 복도에서 잠깐 10분 같은 짧은 기록)은 빼고 본다 — 케이스의 첫 회기 기본값이 10분이 되지 않게
function lastMinutes(history: NoteOut[], kind: NoteKind): number {
  return history.find((note) => note.kind === kind && !note.pre_intake && note.minutes !== null)?.minutes ?? DEFAULT_MINUTES[kind]
}

function lastNeisType(history: NoteOut[], kind: NoteKind): string {
  return history.find((note) => note.kind === kind && !note.pre_intake && note.neis_type !== null)?.neis_type ?? ""
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
}

// 나이스 한 줄에 이름 · 학생 코드가 섞였나 — 나이스엔 개인식별정보를 적지 않는다. 경고만, 저장은 막지 않는다(다른 학생 이름은 F9-b 내보내기가 전교생 이름으로 다시 본다).
// 기록 한 줄 양식(QuickNoteForm, F9-a2-①b)도 같은 검사를 쓴다
export function namesInLine(line: string, studentName: string | undefined): boolean {
  if (SEAT_CODE.test(line) || CLASS_WORDS.test(line)) {
    return true
  }
  if (!studentName || studentName.length < 2) {
    return false
  }
  if (line.includes(studentName)) {
    return true
  }
  const given = studentName.length >= 3 ? studentName.slice(1) : studentName // 성을 뺀 이름('하루') + 조사
  return new RegExp(escapeRegExp(given) + PARTICLES).test(line)
}

// 상담 기록 폼. note가 있으면 그 일지를 고치는 폼, 없으면 새 일지를 쓰는 폼
// 저장에 성공하면 onSaved(저장된 일지)로 부모에게 알린다. onCancel을 주면 "취소" 버튼이 생긴다
// initialHeldAt을 주면(홈의 일정에서 '일지 쓰기'로 왔을 때 그 일정의 시각) 상담 일시를 그 값으로 채우고 내용 칸에 바로 커서를 둔다 (4-7)
// initialKind를 주면(보호자 상담 일정에서 왔을 때) '누구와'를 그 값으로 — 회기는 학생만 센다 (4-10, 결정 18)
// 나이스 묶음 (F9-a, 결정 37): 글 칸 아래 접힌 한 줄 — 방법 · 걸린 시간 · 상담구분 · 나이스 한 줄. 기본값이 미리 채워져 확인만 하고 저장한다('바꾸기'로 펼친다).
// 비워도 저장은 막지 않는다 — 내보내기(F9-b)가 '채울 줄'로 보여 준다
function NoteForm({ caseId, note, history = [], studentName, initialHeldAt, initialKind, scheduleId, aside, onSaved, onCancel }: {
  caseId: string
  scheduleId?: number // 예정 일정에서 '상담일지 작성'으로 왔으면 그 일정 번호 — 일지를 그 일정에 붙인다(일정은 완료가 된다, 결정 64)
  note?: NoteOut // ?: 는 "안 줘도 됨" — 새로 쓸 때는 주지 않는다
  history?: NoteOut[] // 이 케이스의 살아 있는 일지(최신순) — 새로 쓸 때 걸린 시간 · 상담구분 기본값을 같은 '누구와'의 지난 일지에서 (F9-a)
  studentName?: string // 나이스 한 줄에 이름이 섞이면 경고 (F9-a)
  initialHeldAt?: string // "2026-10-24T14:00" — 새로 쓸 때만
  initialKind?: NoteKind // 새로 쓸 때만 — 비우면 학생
  aside?: ReactNode // 제목 줄 오른쪽 — F1 때 '준비 중' 표시 자리였다. 지금은 비어 있다(AI 초안은 F13에서 칸 아래 버튼으로, 축어록은 F12 링크로)
  onSaved: (saved: NoteOut) => void // 케이스 화면이 그 일지가 '이전 일지' 뒤로 숨는지 본다 (F4-2)
  onCancel?: () => void
}) {
  // 처음 칸에 넣을 값: 고치기면 그 일지의 값, 새로 쓰기면 (일정의 시각 또는) 지금 시각과 빈칸 + 같은 '누구와'의 지난 회기 나이스 값
  const firstKind: NoteKind = note ? note.kind : initialKind ?? "student"
  const initial = note
    ? { heldAt: note.held_at.slice(0, 16), kind: note.kind, content: note.content, nextPlan: note.next_plan || "",
        method: note.method, minutes: note.minutes, neisType: note.neis_type ?? "", neisLine: note.neis_line ?? "" }
    : { heldAt: initialHeldAt ? initialHeldAt.slice(0, 16) : nowISO(), kind: firstKind, content: "", nextPlan: "",
        method: defaultMethod(firstKind), minutes: lastMinutes(history, firstKind), neisType: lastNeisType(history, firstKind), neisLine: "" }
  const contentRef = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (initialHeldAt) {
      contentRef.current?.focus() // 일정에서 왔으면 일시는 채워져 있으니 바로 내용부터
    }
  }, [initialHeldAt])
  const [heldAt, setHeldAt] = useState(initial.heldAt)
  const [kind, setKind] = useState<NoteKind>(initial.kind)
  const [content, setContent] = useState(initial.content)
  const [nextPlan, setNextPlan] = useState(initial.nextPlan)
  const [method, setMethod] = useState<NoteMethod>(initial.method)
  const [methodTouched, setMethodTouched] = useState(note !== undefined) // 상담사가 방법을 직접 골랐으면(고치기는 저장된 값이 그것) '누구와'를 바꿔도 따라 바꾸지 않는다
  const [minutes, setMinutes] = useState<number | null>(initial.minutes)
  const [neisType, setNeisType] = useState(initial.neisType)
  const [neisLine, setNeisLine] = useState(initial.neisLine)
  const [neisOpen, setNeisOpen] = useState(false) // 나이스 묶음을 펼쳤는가 — 평소엔 한 줄 요약
  const [neisTypes, setNeisTypes] = useState<NeisTypes | null>(null) // 상담구분 목록(서버의 data/neis_types.json) — 펼칠 때 한 번 받는다
  const [neisError, setNeisError] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false) // 보내는 중이면 버튼을 잠근다 (두 번 저장 방지)
  const fieldsId = useId()

  useEffect(() => {
    if (neisOpen && neisTypes === null) {
      getNeisTypes().then(setNeisTypes).catch(() => setNeisError("상담구분 목록을 불러오지 못했습니다. 잠시 뒤 '변경'을 다시 눌러 주세요."))
    }
  }, [neisOpen, neisTypes])

  // '누구와'를 바꾸면 방법 · 걸린 시간 기본값과 상담구분 목록이 바뀐다 — 상담사가 손대지 않은 값만 따라 바꾼다.
  // 새로 쓰기면 같은 '누구와'의 지난 값을, 고치기면 저장된 '누구와'로 돌아올 때 저장된 상담구분을 되살리고 그 밖엔 비운다(새 목록에서 다시 고른다)
  function changeKind(value: NoteKind) {
    if (!methodTouched) {
      setMethod(defaultMethod(value))
    }
    if (minutes === lastMinutes(history, kind)) {
      setMinutes(lastMinutes(history, value))
    }
    setNeisType(note ? (value === note.kind ? note.neis_type ?? "" : "") : lastNeisType(history, value))
    setKind(value)
  }

  // 저장하지 않은 글이 있는가: 새로 쓰기면 뭔가 적었는지, 고치기면 원래 값과 달라졌는지
  const dirty = note
    ? content !== note.content || nextPlan !== (note.next_plan || "") || heldAt !== note.held_at.slice(0, 16) || kind !== note.kind
      || method !== note.method || minutes !== note.minutes || neisType !== (note.neis_type ?? "") || neisLine !== (note.neis_line ?? "")
    : content.trim() !== "" || nextPlan.trim() !== "" || neisLine.trim() !== ""
  useDraft(dirty) // 창을 닫거나 다른 화면으로 갈 때 묻는다 (결정 69)

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      let saved: NoteOut
      if (note) {
        // 고치기: 다음 계획 · 상담구분 · 한 줄을 지웠으면 ""를 보내야 지워진다 (null은 '안 바꿈' — 1-4 ③). 걸린 시간은 비울 수 없다(아래 blocked)
        saved = await updateNote(note.id, { held_at: heldAt, kind, content, next_plan: nextPlan, method, minutes, neis_type: neisType, neis_line: neisLine.trim() })
      } else if (scheduleId !== undefined) {
        // 일정에 붙는 일지 (결정 64): 일시 · 관계를 고쳤으면 일정을 먼저 맞추고, 일지는 일정에 붙인다 — 일정이 곧 완료
        if (heldAt !== (initialHeldAt ?? "") || kind !== (initialKind ?? "student")) {
          await updateSchedule(scheduleId, { starts_at: heldAt, relation: kind })
        }
        saved = await writeScheduleLog(scheduleId, { content, next_plan: nextPlan || null, method, minutes, neis_type: neisType || null, neis_line: neisLine.trim() || null })
      } else {
        saved = await createNote(caseId, { held_at: heldAt, kind, content, next_plan: nextPlan || null, method, minutes, neis_type: neisType || null, neis_line: neisLine.trim() || null })
        setContent("") // 새로 쓰기만: 저장했으니 칸을 비운다 (일시는 그대로 둔다)
        setNextPlan("")
        setNeisLine("")
        setKind("student") // 다음 일지는 학생부터 — 보호자 상담이 이어서 잘못 찍히지 않게
        setMethod(defaultMethod("student"))
        setMethodTouched(false)
        setMinutes(lastMinutes([saved, ...history], "student")) // 다음 회기의 기본값은 방금 값(같은 '누구와'일 때)
        setNeisType(lastNeisType([saved, ...history], "student"))
        setNeisOpen(false)
      }
      onSaved(saved)
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."
      setError(message)
      if (NEIS_FIELD_WORDS.some((word) => message.includes(word))) {
        setNeisOpen(true) // 서버가 나이스 칸을 거절했으면 접힌 묶음을 펼쳐 어느 칸인지 보이게
      }
    } finally {
      setSaving(false)
    }
  }

  // AI 초안을 칸에 넣는다 (F13): 상세 일지는 바꾸고, 간결 일지는 비어 있을 때만 채운다(다음 계획은 상담사 몫). 저장은 상담사가 고친 뒤 '저장'으로
  function applyDraft(draft: DraftOut) {
    setContent(draft.content)
    if (neisLine.trim() === "" && draft.neis_line) setNeisLine(draft.neis_line)
    contentRef.current?.focus()
  }

  const lineWarning = neisLine && namesInLine(neisLine, studentName)
    ? "간결 일지에는 이름이나 학년반을 넣지 않습니다."
    : ""
  const blocked = note !== undefined && minutes === null // 고치기에서 걸린 시간을 지운 채로는 저장하지 않는다(서버는 '비울 수 없음' — 보낸 빈 값은 '안 바꿈'이 된다)
  const typesForKind = neisTypes?.kinds[kind]?.types ?? []
  const group = neisTypes?.kinds[kind]?.group
  const minutesText = blocked ? "시간을 비울 수 없습니다. 수정할 값을 적어 주세요" : minutes === null ? "시간 안 적음" : `${minutes}분`
  const summary = kind === "other"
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
      {/* 누구와 (4-10 · F9-a, 결정 38): 학생 · 보호자 · 담임/교사 · 기타 — 회기 번호는 학생만, 나이스 중분류(개인상담 · 학부모상담 · 교원 자문)가 여기서 정해진다 */}
      <fieldset className="note-kind">
        <legend>관계</legend>
        {(Object.keys(NOTE_KIND_LABEL) as NoteKind[]).map((value) => (
          <label key={value}>
            <input type="radio" name="kind" value={value} checked={kind === value} onChange={() => changeKind(value)} />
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
      <AiDraft target={{ case_id: caseId, note_id: note?.id }} memo={content} kind={kind} neisType={neisType} disabled={saving} onApply={applyDraft} />
      <label>
        다음 계획
        <input value={nextPlan} onChange={(e) => setNextPlan(e.target.value)} placeholder={PLAN_EXAMPLE} />
      </label>
      {/* 나이스 묶음: 접힌 한 줄 — 확인만 하고 저장, 다를 때만 '바꾸기' */}
      <div className="note-neis-row">
        <span className="note-neis-label">나이스</span>
        <span className="note-neis-summary">{summary}</span>
        <button type="button" className="link-button" aria-expanded={neisOpen} aria-controls={fieldsId} onClick={() => setNeisOpen(!neisOpen)}>
          {neisOpen ? "접기" : "변경"}
        </button>
      </div>
      {neisOpen && (
        <div className="note-neis-fields" id={fieldsId}>
          <label>
            방법
            <select value={method} onChange={(e) => { setMethod(e.target.value as NoteMethod); setMethodTouched(true) }}>
              {(Object.keys(NOTE_METHOD_LABEL) as NoteMethod[]).map((value) => <option key={value} value={value}>{NOTE_METHOD_LABEL[value]}</option>)}
            </select>
          </label>
          <fieldset className="note-minutes">
            <legend>상담 시간</legend>
            {MINUTE_CHOICES.map((choice) => (
              <button key={choice} type="button" className="chip" aria-pressed={minutes === choice} onClick={() => setMinutes(choice)}>{choice}분</button>
            ))}
            <label className="note-minutes-own">
              직접
              {/* 1분보다 작게 치면(0 · 빈칸) '시간 안 적음' — 0분 상담은 없다 */}
              <input type="number" min={1} max={600} value={minutes ?? ""} onChange={(e) => setMinutes(e.target.value !== "" && Number(e.target.value) >= 1 ? Number(e.target.value) : null)} />
            </label>
          </fieldset>
          {kind !== "other" ? (
            <label>
              상담구분{group ? ` (${group})` : ""}
              <select value={neisType} onChange={(e) => setNeisType(e.target.value)} disabled={neisTypes === null}>
                <option value="">선택</option>
                {typesForKind.map((value) => <option key={value} value={value}>{value}</option>)}
              </select>
            </label>
          ) : (
            <p className="muted note-neis-none">기타는 나이스에 업로드하지 않습니다.</p>
          )}
          <label>
            나이스용 간결 일지
            <input value={neisLine} maxLength={200} onChange={(e) => setNeisLine(e.target.value)} placeholder="비우면 자동 입력" />
          </label>
          {neisError && <p className="form-error">{neisError}</p>}
        </div>
      )}
      {lineWarning && <p className="note-neis-warn" role="status">{lineWarning}</p>}
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        {onCancel && (
          <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onCancel?.() }}>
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
