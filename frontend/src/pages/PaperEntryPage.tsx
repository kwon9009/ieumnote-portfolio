import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type CSSProperties,
  type KeyboardEvent,
} from "react"
import { Link, useNavigate, useParams } from "react-router"

import {
  ApiError,
  deleteRun,
  getRun,
  getRunForm,
  saveAnswer,
  saveGate,
  scanSheet,
  submitRun,
} from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, useGoBack } from "../back"
import KeepWords from "../components/KeepWords"
import StudentLabel from "../components/StudentLabel"
import { dateText } from "../format"
import { fitSheetPhoto } from "../image"
import type { RunDetail, RunForm, ScanAnswer, ScanResult } from "../types"

// 고른 보기의 값. "skip"은 학생이 답하지 않은 문항
type Entry = number | "skip"

const PAPER_PARENTS = [HOME, STUDENT, CASE, SCHEDULE, CLASS_SESSION] // 돌아갈 수 있는 앞 화면

// 종이 검사지의 응답을 옮겨 적는 화면. 숫자 키 한 번으로 한 문항을 입력한다
// 입력하다 고친 것이 학생의 바꾼 기록으로 남지 않도록 '채점하기'를 누를 때 한꺼번에 보낸다
function PaperEntryPage() {
  const { runId = "" } = useParams()
  const navigate = useNavigate()
  const [run, setRun] = useState<RunDetail | null>(null)
  const [form, setForm] = useState<RunForm | null>(null)
  const [entries, setEntries] = useState<Record<number, Entry>>({}) // 문항 번호별 입력
  const [notes, setNotes] = useState<Record<number, string>>({}) // 문항 번호별로 덧붙여 적은 말(면담형 검사)
  const [gate, setGate] = useState<number | null>(null) // 문항보다 먼저 묻는 질문의 답
  const [loadError, setLoadError] = useState("")
  const [error, setError] = useState("")
  // 빠진 문항이 있는데 '채점하기'를 눌렀는지. 그 뒤로는 빠진 문항을 계속 보여 준다
  const [asked, setAsked] = useState(false)
  const [saving, setSaving] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [savedCount, setSavedCount] = useState(0) // '채점하기' 도중 서버에 저장된 답의 수
  const rowRefs = useRef<(HTMLElement | null)[]>([]) // 숫자 키를 누르면 다음 줄로 초점을 옮긴다
  const submitRef = useRef<HTMLButtonElement | null>(null)
  const [scan, setScan] = useState<ScanResult | null>(null) // 사진에서 읽은 답과 평평하게 편 사진
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState("")
  const fileRef = useRef<HTMLInputElement | null>(null) // 숨긴 파일 입력. 태블릿에서는 카메라가 열린다

  // 종이 실시이고 아직 채점하지 않았으면 문항을 불러온다
  useEffect(() => {
    async function load() {
      try {
        const detail = await getRun(runId)
        setRun(detail)
        if (detail.mode !== "paper") {
          setLoadError("종이로 실시한 검사가 아닙니다.")
          return
        }
        if (detail.finished_at !== null) {
          setLoadError("이미 채점한 검사입니다.")
          return
        }
        const loaded = await getRunForm(runId)
        const restored: Record<number, Entry> = {} // 보내다가 끊긴 경우 저장된 답을 채운다
        for (const saved of loaded.answers) {
          if (saved.skipped) {
            restored[saved.no] = "skip"
          } else if (saved.value !== null) {
            restored[saved.no] = saved.value
          }
        }
        setEntries(restored)
        setGate(loaded.gate?.value ?? null)
        setNotes(
          Object.fromEntries(
            loaded.answers
              .filter((saved) => saved.note)
              .map((saved) => [saved.no, saved.note ?? ""]),
          ),
        )
        setForm(loaded)
      } catch (err) {
        setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [runId])

  const goBack = useGoBack(
    PAPER_PARENTS,
    run === null ? "/students" : `/students/${run.student.id}`,
  )

  if (loadError) {
    return (
      <section>
        <p className="form-error">{loadError}</p>
        {run !== null && <Link to={`/runs/${run.id}`}>결과 보기</Link>}
        {run !== null && ", "}
        <Link to="/students">학생 목록으로</Link>
      </section>
    )
  }
  if (run === null || form === null) {
    return <p className="muted">불러오는 중…</p>
  }

  // 먼저 묻는 질문에서 이어서 묻는 답을 골라야 문항을 입력한다
  const open = form.gate == null || (gate !== null && form.gate.continue_values.includes(gate))
  const gateMissing = form.gate != null && gate === null
  const missing = open ? form.items.filter((item) => entries[item.no] === undefined) : []
  // 빠진 문항을 채우면 문구도 함께 바뀐다
  const missingText =
    asked && (gateMissing || missing.length > 0)
      ? `아직 입력하지 않은 문항: ${[...(gateMissing ? ["첫 질문"] : []), ...missing.map((item) => `${item.no}번`)].join(", ")}`
      : ""
  const firstEmpty = form.items.findIndex((item) => entries[item.no] === undefined) // 처음 열 때 초점을 둘 줄
  const cells = { "--cells": form.options.length + 1 } as CSSProperties // 보기마다 한 칸과 무응답 한 칸
  // 면담형 검사는 문항마다 보기가 달라 표 대신 줄로 늘어놓는다
  const interview = form.items.some((item) => item.options != null || item.followup != null)
  const followed = (item: RunForm["items"][number]) => {
    const entry = entries[item.no]
    return (
      item.followup != null && typeof entry === "number" && item.followup.values.includes(entry)
    )
  }
  // 저장된 답이 하나라도 있으면 실시를 지울 수 없다(409)
  const stored = Math.max(form.answers.length + (form.gate?.value != null ? 1 : 0), savedCount)
  // 문항별로 사진에서 읽은 결과
  const scanStatus: Record<number, ScanAnswer["status"]> = Object.fromEntries(
    (scan?.answers ?? []).map((answer) => [answer.no, answer.status]),
  )
  const readCount = (scan?.answers ?? []).filter((answer) => answer.status === "read").length
  // 상담사가 확인할 문항의 수(표시가 없거나 둘 이상)
  const checkCount = (scan?.answers.length ?? 0) - readCount

  // 키를 빠르게 눌러도 앞의 입력이 사라지지 않도록 함수로 갱신한다
  function choose(no: number, entry: Entry) {
    setEntries((current) => ({ ...current, [no]: entry }))
  }

  // 고른 칸이 있으면 그 칸, 없으면 첫 칸으로 간다. 마지막 문항 다음은 '채점하기'
  function focusRow(index: number) {
    if (index < 0) {
      return
    }
    if (index >= rowRefs.current.length) {
      submitRef.current?.focus()
      return
    }
    const row = rowRefs.current[index]
    const target =
      row?.querySelector<HTMLInputElement>("input:checked") ??
      row?.querySelector<HTMLInputElement>("input")
    target?.focus()
  }

  // 숫자 키는 그 번호의 보기, -는 무응답. 위아래 화살표로 문항을 옮긴다
  function handleKey(event: KeyboardEvent<HTMLDivElement>, index: number, no: number) {
    const option = form?.options.find((one) => String(one.value) === event.key)
    if (option !== undefined || event.key === "-") {
      event.preventDefault()
      choose(no, option !== undefined ? option.value : "skip")
      focusRow(index + 1)
    } else if (event.key === "ArrowDown") {
      event.preventDefault() // 라디오 버튼의 기본 동작(같은 문항의 다음 보기)을 막는다
      focusRow(index + 1)
    } else if (event.key === "ArrowUp") {
      event.preventDefault()
      focusRow(index - 1)
    }
  }

  // 서버는 사진과 답을 저장하지 않는다. 읽지 못한 문항은 비워 두고 표시한다
  async function handlePhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = "" // 같은 파일을 다시 골라도 onChange가 불리게 한다
    if (!file) {
      return
    }
    setScanError("")
    setScanning(true)
    try {
      const result = await scanSheet(runId, await fitSheetPhoto(file))
      setScan(result)
      setEntries((current) => {
        const next = { ...current }
        for (const answer of result.answers) {
          if (answer.value !== null) {
            next[answer.no] = answer.value
          } else {
            delete next[answer.no]
          }
        }
        return next
      })
    } catch (err) {
      setScanError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setScanning(false)
    }
  }

  // 저장된 답이 없을 때만 지울 수 있다
  async function handleDelete() {
    if (run === null || stored > 0) {
      return
    }
    const typed = Object.keys(entries).length
    const warning = typed > 0 ? ` 입력한 ${typed}문항은 사라집니다.` : ""
    if (!window.confirm(`이 검사를 삭제할까요?${warning}`)) {
      return
    }
    setDeleting(true)
    setError("")
    try {
      await deleteRun(run.id)
      navigate(`/assess?student=${run.student.id}`, { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setDeleting(false)
    }
  }

  async function handleSubmit() {
    if (form === null) {
      return
    }
    if (gateMissing || missing.length > 0) {
      setAsked(true)
      setError("")
      if (!gateMissing) {
        focusRow(firstEmpty)
      }
      return
    }
    setAsked(false)
    setError("")
    setSaving(true)
    try {
      if (form.gate && gate !== null) {
        await saveGate(runId, gate)
        setSavedCount((count) => count + 1)
      }
      for (const item of form.items) {
        // 동시에 보내면 서버에서 응답이 서로 덮어써질 수 있어 한 문항씩 보낸다
        if (!open) {
          break // 먼저 묻는 질문에서 끝난 경우 문항은 보내지 않는다
        }
        const entry = entries[item.no]
        // 덧붙여 적은 말은 질문이 열린 보기일 때만 보낸다
        const note = followed(item) ? (notes[item.no] ?? "").trim() : ""
        await saveAnswer(
          runId,
          item.no,
          entry === "skip" ? { skipped: true, note: "" } : { value: entry, note },
        )
        setSavedCount((count) => count + 1) // 여기서 실패하면 앞 문항의 답은 서버에 남는다
      }
      await submitRun(runId)
      navigate(`/runs/${runId}`, { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  const interviewItems =
    interview &&
    form.items.map((item, index) => {
      const entry = entries[item.no]
      return (
        <fieldset
          key={item.no}
          className="interview-item"
          ref={(element) => {
            rowRefs.current[index] = element
          }}
        >
          <legend>
            {item.no}. {item.text}
          </legend>
          <div className="interview-options">
            {(item.options ?? form.options).map((option, optionIndex) => (
              <label
                key={option.value}
                className="interview-option"
                data-selected={entry === option.value}
              >
                <input
                  type="radio"
                  name={`paper-${item.no}`}
                  checked={entry === option.value}
                  onChange={() => choose(item.no, option.value)}
                  autoFocus={index === firstEmpty && optionIndex === 0}
                />
                {option.label}
              </label>
            ))}
            <label className="interview-option" data-selected={entry === "skip"}>
              <input
                type="radio"
                name={`paper-${item.no}`}
                checked={entry === "skip"}
                onChange={() => choose(item.no, "skip")}
              />
              무응답
            </label>
          </div>
          {item.followup != null && followed(item) && (
            <label className="interview-followup">
              {item.followup.label}
              <input
                value={notes[item.no] ?? ""}
                maxLength={200}
                onChange={(event) =>
                  setNotes((current) => ({ ...current, [item.no]: event.target.value }))
                }
              />
            </label>
          )}
        </fieldset>
      )
    })

  // 답이 없으면 문항을 물어야 했는지 알 수 없어 무응답을 두지 않는다
  const gateField = form.gate && (
    <fieldset className="interview-item">
      <legend>{form.gate.text}</legend>
      <div className="interview-options">
        {form.options.map((option, optionIndex) => (
          <label
            key={option.value}
            className="interview-option"
            data-selected={gate === option.value}
          >
            <input
              type="radio"
              name="paper-gate"
              checked={gate === option.value}
              onChange={() => {
                setGate(option.value)
                setError("")
              }}
              autoFocus={gate === null && optionIndex === 0}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  )

  return (
    <section className="paper">
      <button type="button" className="link-button" onClick={() => goBack()}>
        ← 돌아가기
      </button>
      <div className="paper-head">
        <h2>
          <span className="result-student">
            <StudentLabel student={run.student} />
          </span>{" "}
          <KeepWords text={run.assessment.name} /> {interview ? "응답 입력" : "종이 응답 입력"}
        </h2>
        {/* 몰아서 입력할 때 날짜가 틀린 것을 알아차리도록 크게 보여 준다 */}
        <span className="paper-date">실시일 {dateText(run.started_at)}</span>
      </div>
      {!interview && (
        <p className="paper-hint">
          숫자 키로 입력하면 다음 문항으로 넘어갑니다. 무응답은 − 키, 문항 이동은 ↑ ↓ 키
        </p>
      )}
      {/* 출처와 저작권 표시가 사용 조건인 검사가 있어 항상 보여 준다 */}
      {interview && <p className="interview-instruction">{form.instruction}</p>}
      {interview && run.assessment.source && (
        <p className="choice-source">{run.assessment.source}</p>
      )}

      {!interview && (
        <div className="paper-scan">
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            capture="environment"
            hidden
            onChange={handlePhoto}
          />
          <button
            type="button"
            className="line-button"
            onClick={() => fileRef.current?.click()}
            disabled={scanning || saving}
          >
            {scanning ? "읽는 중…" : scan ? "다른 사진으로 다시 인식" : "사진으로 자동 입력"}
          </button>
          {scan && (
            <span className="paper-scan-summary" role="status">
              사진에서 {readCount}문항을 읽었습니다
              {checkCount > 0 && (
                <>
                  , <b>확인할 문항 {checkCount}</b>
                </>
              )}
              . 종이와 맞는지 확인한 뒤 채점을 누르세요
            </span>
          )}
          {scanError && <span className="form-error">{scanError}</span>}
        </div>
      )}

      <div className="paper-columns">
        <div className="paper-entry">
          {interview ? (
            <>
              {gateField}
              {open && interviewItems}
            </>
          ) : (
            <>
              <div className="paper-row paper-row-head" style={cells}>
                <span>문항</span>
                {form.options.map((option) => (
                  <span key={option.value}>
                    <b className="paper-key">{option.value}</b>
                    {option.label}
                  </span>
                ))}
                <span>
                  <b className="paper-key">−</b>무응답
                </span>
              </div>
              {form.items.map((item, index) => {
                const entry = entries[item.no]
                return (
                  <div
                    key={item.no}
                    role="radiogroup"
                    aria-labelledby={`paper-item-${item.no}`}
                    className="paper-row"
                    data-scan={scanStatus[item.no]}
                    style={cells}
                    ref={(element) => {
                      rowRefs.current[index] = element
                    }}
                    onKeyDown={(event) => handleKey(event, index, item.no)}
                  >
                    <span id={`paper-item-${item.no}`} className="paper-text">
                      {item.no}. {item.text}
                      {scanStatus[item.no] === "blank" && (
                        <span className="paper-flag">사진에 표시 없음</span>
                      )}
                      {scanStatus[item.no] === "unclear" && (
                        <span className="paper-flag">둘 이상 표시</span>
                      )}
                    </span>
                    {form.options.map((option, optionIndex) => (
                      <label
                        key={option.value}
                        className="paper-cell"
                        data-selected={entry === option.value}
                      >
                        <input
                          type="radio"
                          name={`paper-${item.no}`}
                          aria-label={option.label}
                          checked={entry === option.value}
                          onChange={() => choose(item.no, option.value)}
                          // 처음 열면 비어 있는 첫 문항부터 입력한다
                          autoFocus={index === firstEmpty && optionIndex === 0}
                        />
                      </label>
                    ))}
                    <label className="paper-cell" data-selected={entry === "skip"}>
                      <input
                        type="radio"
                        name={`paper-${item.no}`}
                        aria-label="무응답"
                        checked={entry === "skip"}
                        onChange={() => choose(item.no, "skip")}
                      />
                    </label>
                  </div>
                )
              })}
            </>
          )}
        </div>
        {scan && (
          // 읽은 문항은 고른 동그라미에, 확인할 문항은 그 줄 전체에 표시한다
          <figure className="paper-photo">
            <img
              src={`data:image/jpeg;base64,${scan.image}`}
              alt="평면으로 편 검사지 사진"
              width={scan.width}
              height={scan.height}
            />
            <svg viewBox={`0 0 ${scan.width} ${scan.height}`} aria-hidden="true">
              {scan.marks.map((mark) => {
                const status = scanStatus[mark.no]
                const chosen = scan.answers.find((answer) => answer.no === mark.no)?.value
                if (status === "read" && mark.value !== chosen) {
                  return null
                }
                return (
                  <circle
                    key={`${mark.no}-${mark.value}`}
                    cx={mark.x}
                    cy={mark.y}
                    r={mark.r + 3}
                    data-status={status}
                  />
                )
              })}
            </svg>
            <figcaption className="muted">사진은 저장되지 않습니다</figcaption>
          </figure>
        )}
      </div>

      <div className="paper-actions">
        {open && (
          <span className="muted">
            {form.items.length - missing.length} / {form.items.length}문항 입력
          </span>
        )}
        <button
          ref={submitRef}
          type="button"
          className="fill-button paper-submit"
          onClick={handleSubmit}
          disabled={saving || deleting}
        >
          {saving ? "채점하는 중…" : "채점"}
        </button>
        {/* Tab 순서가 '채점하기' 다음이 되도록 뒤에 두고, 화면에서는 CSS order로 앞에 놓는다 */}
        {saving ? null : stored === 0 ? (
          <button
            type="button"
            className="line-button"
            onClick={handleDelete}
            disabled={saving || deleting}
          >
            {deleting ? "삭제 중…" : "이 검사 삭제"}
          </button>
        ) : (
          <span className="muted">채점이 끊겼습니다. 다시 채점해 주세요</span>
        )}
      </div>
      {(missingText || error) && <p className="form-error">{missingText || error}</p>}
    </section>
  )
}

export default PaperEntryPage
