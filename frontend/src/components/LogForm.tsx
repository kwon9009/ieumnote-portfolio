import { useEffect, useId, useMemo, useRef, useState, type SubmitEvent } from "react"

import {
  ApiError,
  createSchedule,
  getAssessments,
  getNeisTypes,
  updateSchedule,
  writeScheduleLog,
} from "../api"
import { nowISO, scheduleRange, shiftDate, todayISO } from "../format"
import { NOTE_KIND_LABEL, NOTE_METHOD_LABEL, SCHEDULE_KIND_LABEL } from "../labels"
import type {
  AssessmentListItem,
  DraftOut,
  LogCreate,
  NeisTypes,
  NoteKind,
  NoteMethod,
  NoteOut,
  ScheduleItemOut,
  ScheduleKind,
} from "../types"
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
  QUICK_MINUTES,
} from "../notes"
import { periodsOf, useSettings } from "../settings"
import AiDraft from "./AiDraft"
import StudentLabel from "./StudentLabel"
import StudentSearch from "./StudentSearch"

const KINDS: ScheduleKind[] = ["student", "program", "admin", "other"]
const RELATIONS: NoteKind[] = ["student", "guardian", "teacher", "other"]
// 분
const DEFAULT_MINUTES: Record<NoteKind, number> = {
  student: 60,
  guardian: 20,
  teacher: 20,
  other: 20,
}

export type FixedStudent = { id: number; display_code: string; name: string }
export type LogTarget = { id: number; starts_at: string; relation: NoteKind | null } // 일지를 붙일 예정 일정

function defaultStartsAt(): string {
  return `${shiftDate(todayISO(), 1)}T14:00`
}

function defaultMinutes(history: NoteOut[], relation: NoteKind, quick: boolean): number {
  return quick ? QUICK_MINUTES : (lastMinutes(history, relation) ?? DEFAULT_MINUTES[relation])
}

// 일정과 상담일지를 한 번에 적는 양식
// 내담자별만 일지를 함께 쓰고(그러면 일정은 완료된다), 나머지 유형은 일정만 잡는다
function LogForm({
  students = [],
  fixedStudent,
  history = [],
  initialStartsAt,
  schedule,
  quick = false,
  titleId,
  onSaved,
  onCancel,
}: {
  students?: FixedStudent[] // 고를 수 있는 학생
  fixedStudent?: FixedStudent // 정해진 학생. 유형은 내담자별로 고정된다
  history?: NoteOut[] // 이 학생의 일지(최신순). 상담 시간과 상담구분의 기본값에 쓴다
  initialStartsAt?: string // 일정 화면에서 누른 날짜
  schedule?: LogTarget // 예정 일정에 일지를 쓸 때. 저장하면 일정이 완료된다
  quick?: boolean // 빠른 상담일지. 지금 시각, 10분, 일지 함께 쓰기로 시작한다
  titleId?: string // 창 제목의 id
  onSaved: (result: { item: ScheduleItemOut | null; note: NoteOut | null }) => void
  onCancel?: () => void
}) {
  const fixedKind = fixedStudent !== undefined || schedule !== undefined
  const periods = periodsOf(useSettings())
  const firstRelation: NoteKind = schedule?.relation ?? "student"
  const firstStartsAt = schedule
    ? schedule.starts_at.slice(0, 16)
    : initialStartsAt
      ? initialStartsAt.slice(0, 16)
      : fixedKind || quick
        ? nowISO()
        : defaultStartsAt()
  const [kind, setKind] = useState<ScheduleKind>("student")
  const [relation, setRelation] = useState<NoteKind>(firstRelation)
  const [studentId, setStudentId] = useState(fixedStudent ? String(fixedStudent.id) : "")
  const [title, setTitle] = useState("")
  const [startsAt, setStartsAt] = useState(firstStartsAt)
  const [minutes, setMinutes] = useState<number | null>(
    defaultMinutes(history, firstRelation, quick),
  )
  const [assessmentId, setAssessmentId] = useState("")
  const [memo, setMemo] = useState("")
  // 지난 시각이면 일지를 함께 쓰고, 앞날이면 일정만 잡는다
  const [withLog, setWithLog] = useState(
    schedule !== undefined || quick || firstStartsAt <= nowISO(),
  )
  const [withLogTouched, setWithLogTouched] = useState(false)
  const [content, setContent] = useState("")
  const [nextPlan, setNextPlan] = useState("")
  const [method, setMethod] = useState<NoteMethod>(defaultMethod(firstRelation))
  const [methodTouched, setMethodTouched] = useState(false)
  const [neisType, setNeisType] = useState(lastNeisType(history, firstRelation))
  const [neisLine, setNeisLine] = useState("")
  const [neisOpen, setNeisOpen] = useState(false)
  const [neisTypes, setNeisTypes] = useState<NeisTypes | null>(null)
  const [assessments, setAssessments] = useState<AssessmentListItem[] | null>(null)
  const [neisError, setNeisError] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const fieldsId = useId()
  const contentRef = useRef<HTMLTextAreaElement>(null)
  const range = scheduleRange(todayISO())
  const isStudent = kind === "student"
  const withTest = (kind === "student" || kind === "program") && !quick && !schedule
  const options = useMemo(
    () =>
      [...students].sort((a, b) =>
        a.display_code.localeCompare(b.display_code, "ko", { numeric: true }),
      ),
    [students],
  )

  useEffect(() => {
    if (schedule) {
      contentRef.current?.focus() // 일시는 채워져 있으므로 내용부터 적게 한다
    }
  }, [schedule])
  useEffect(() => {
    if (withTest && assessments === null) {
      getAssessments()
        .then(setAssessments)
        .catch(() => setAssessments([]))
    }
  }, [withTest, assessments])
  useEffect(() => {
    if (neisOpen && neisTypes === null) {
      getNeisTypes()
        .then(setNeisTypes)
        .catch(() =>
          setNeisError("상담구분 목록을 불러오지 못했습니다. 잠시 뒤 '변경'을 다시 눌러 주세요."),
        )
    }
  }, [neisOpen, neisTypes])

  useDraft(true) // 글을 적지 않았어도 고른 값이 사라지므로 닫을 때 묻는다

  function changeRelation(value: NoteKind) {
    if (!methodTouched) {
      setMethod(defaultMethod(value))
    }
    if (minutes === defaultMinutes(history, relation, quick)) {
      setMinutes(defaultMinutes(history, value, quick))
    }
    setNeisType(lastNeisType(history, value))
    setRelation(value)
  }

  function changeStartsAt(value: string) {
    setStartsAt(value)
    if (!withLogTouched && !schedule && !quick) {
      setWithLog(value !== "" && value <= nowISO())
    }
  }

  function resetLogFields() {
    setContent("")
    setNextPlan("")
    setNeisLine("")
    setMemo("")
    setTitle("")
    const keep = relation === "student" // 상담 대상이 같으면 방금 적은 값을 다음 기본값으로 쓴다
    setRelation("student") // 보호자 상담이 이어서 잘못 저장되지 않게 학생으로 되돌린다
    setMethod(defaultMethod("student"))
    setMethodTouched(false)
    setMinutes(keep ? minutes : defaultMinutes(history, "student", quick))
    setNeisType(keep ? neisType : lastNeisType(history, "student"))
    setNeisOpen(false)
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    const log: LogCreate = {
      content,
      next_plan: nextPlan || null,
      method,
      minutes,
      neis_type: neisType || null,
      neis_line: neisLine.trim() || null,
    }
    try {
      if (schedule) {
        if (
          startsAt !== schedule.starts_at.slice(0, 16) ||
          relation !== (schedule.relation ?? "student")
        ) {
          await updateSchedule(schedule.id, { starts_at: startsAt, relation })
        }
        const note = await writeScheduleLog(schedule.id, log)
        onSaved({ item: null, note })
        return
      }
      const item = await createSchedule({
        kind,
        relation: isStudent ? relation : null,
        starts_at: startsAt,
        minutes,
        student_id: isStudent ? Number(studentId) : null,
        title: isStudent ? null : title.trim(),
        assessment_id: withTest && assessmentId !== "" ? assessmentId : null,
        note: memo.trim() || null,
        log: isStudent && withLog ? log : null,
      })
      resetLogFields()
      onSaved({ item, note: null })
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
    neisLine &&
    namesInLine(
      neisLine,
      fixedStudent?.name ?? options.find((s) => String(s.id) === studentId)?.name,
    )
      ? "간결 일지에는 이름이나 학년반을 넣지 않습니다."
      : ""
  const typesForRelation = neisTypes?.kinds[relation]?.types ?? []
  const group = neisTypes?.kinds[relation]?.group
  const minutesText = minutes === null ? "시간 안 적음" : `${minutes}분`
  const summary =
    relation === "other"
      ? `${NOTE_METHOD_LABEL[method]} ${minutesText}, 나이스에 업로드하지 않음`
      : `${NOTE_METHOD_LABEL[method]} ${minutesText}, ${neisType || "상담구분 없음"}, ${neisLine.trim() ? "간결 일지 적음" : "간결 일지 자동"}`
  const heading = schedule ? "상담일지 작성" : quick ? "빠른 상담일지" : "상담일지 추가"

  return (
    <form className="note-form schedule-form log-form" onSubmit={handleSubmit}>
      <h3 id={titleId}>
        {heading}
        {quick && fixedStudent && (
          <>
            {" "}
            <span className="muted">
              <StudentLabel student={fixedStudent} />
            </span>
          </>
        )}
      </h3>
      {!fixedKind && (
        <div className="schedule-form-row">
          <label>
            유형
            <select
              className="schedule-kind"
              value={kind}
              onChange={(e) => setKind(e.target.value as ScheduleKind)}
            >
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {SCHEDULE_KIND_LABEL[k]}
                </option>
              ))}
            </select>
          </label>
          {isStudent && (
            <StudentSearch students={options} value={studentId} onChange={setStudentId} />
          )}
        </div>
      )}
      {fixedStudent && !quick && (
        <p className="schedule-form-student">
          학생{" "}
          <b>
            <StudentLabel student={fixedStudent} />
          </b>
        </p>
      )}
      {isStudent && (
        <fieldset className="note-kind">
          <legend>관계</legend>
          {RELATIONS.map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="kind"
                value={value}
                checked={relation === value}
                onChange={() => changeRelation(value)}
              />
              {NOTE_KIND_LABEL[value]}
            </label>
          ))}
        </fieldset>
      )}
      {isStudent && relation === "teacher" && !fixedKind && (
        <p className="field-note log-hint">
          학생 한 명에 대한 자문입니다. 학생을 정하지 않는 교원 자문은 유형을 행정 업무로 하고
          중분류에서 교원 자문을 고르세요.
        </p>
      )}
      {!isStudent && (
        <label>
          일정명
          <input
            className="schedule-title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={100}
            required
            placeholder="예: 1학년 정서행동검사 실시"
          />
        </label>
      )}
      <div className="schedule-when-block">
        <label>
          일시
          <input
            className="schedule-when"
            type="datetime-local"
            value={startsAt}
            min={range.min}
            max={range.max}
            onChange={(e) => changeStartsAt(e.target.value)}
            required
          />
        </label>
        <div className="period-chips" role="group" aria-label="교시">
          {periods.map((clock, index) => (
            <button
              type="button"
              key={index}
              className="chip period-chip"
              aria-pressed={startsAt.slice(11, 16) === clock}
              onClick={() =>
                changeStartsAt(
                  `${(startsAt.length >= 10 ? startsAt : defaultStartsAt()).slice(0, 10)}T${clock}`,
                )
              }
            >
              {index + 1}교시
            </button>
          ))}
        </div>
      </div>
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
      {withTest && (
        <label>
          검사 {isStudent ? "(재검사면 고릅니다)" : "(학급 검사면 고릅니다)"}
          <select
            className="schedule-assessment"
            value={assessmentId}
            onChange={(e) => setAssessmentId(e.target.value)}
          >
            <option value="">없음</option>
            {(assessments ?? []).map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {!schedule && (
        <label>
          메모
          <input
            className="schedule-note-input"
            value={memo}
            onChange={(e) => setMemo(e.target.value)}
            maxLength={200}
            placeholder="예: 검사 먼저, PHQ-A 재검사"
          />
        </label>
      )}
      {isStudent && !schedule && !quick && (
        <label className="log-toggle">
          <input
            type="checkbox"
            checked={withLog}
            onChange={(e) => {
              setWithLog(e.target.checked)
              setWithLogTouched(true)
            }}
          />
          일지 함께 작성
        </label>
      )}
      {isStudent && withLog && (
        <>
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
            target={{ student_id: studentId ? Number(studentId) : undefined }}
            memo={content}
            kind={relation}
            neisType={neisType}
            disabled={saving || studentId === ""}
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
              {relation !== "other" ? (
                <label>
                  상담구분{group ? ` (${group})` : ""}
                  <select
                    value={neisType}
                    onChange={(e) => setNeisType(e.target.value)}
                    disabled={neisTypes === null}
                  >
                    <option value="">선택</option>
                    {typesForRelation.map((value) => (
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
        </>
      )}
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        {onCancel && (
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
        )}
        <button type="submit" className="fill-button" disabled={saving}>
          {saving ? "저장 중…" : "저장"}
        </button>
      </div>
    </form>
  )
}

export default LogForm
