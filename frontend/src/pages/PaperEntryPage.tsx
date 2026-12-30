import { useEffect, useRef, useState, type ChangeEvent, type CSSProperties, type KeyboardEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"

import { ApiError, deleteRun, getRun, getRunForm, saveAnswer, saveGate, scanSheet, submitRun } from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, useGoBack } from "../back"
import KeepWords from "../components/KeepWords"
import StudentLabel from "../components/StudentLabel"
import { dateText } from "../format"
import { fitSheetPhoto } from "../image"
import type { RunDetail, RunForm, ScanAnswer, ScanResult } from "../types"

// 한 문항의 입력: 고른 보기 번호, 또는 "skip"(빈칸 — 학생이 답하지 않음). 아직 입력하지 않은 문항은 칸 자체가 없다
type Entry = number | "skip"

// 종이 결과 입력 (실시 방식 A, 2-6) — 학생이 종이 검사지에 답하면, 상담사가 회수한 응답만 옮겨 적는다
// 채점 · 위기 판단은 화면 실시와 같은 서버의 엔진이 한다 — 같은 답이면 점수도 같다 (P2 완료 기준 3)
// 숫자 키 한 번에 한 문항('문항당 한 키'). 서버에는 '채점하기'를 누를 때 한꺼번에 보낸다 —
// 입력하다 고친 오타가 학생의 '바꾼 기록'(2-4 ②-b)처럼 남지 않게
const PAPER_PARENTS = [HOME, STUDENT, CASE, SCHEDULE, CLASS_SESSION]   // 돌아가기가 갈 수 있는 앞 화면 (F18-f)

function PaperEntryPage() {
  const { runId = "" } = useParams() // 주소 /runs/:runId/paper의 값 (글자)
  const navigate = useNavigate()
  const [run, setRun] = useState<RunDetail | null>(null) // 학생 코드 · 검사 이름 · 실시 방식
  const [form, setForm] = useState<RunForm | null>(null) // 안내문 · 보기 · 문항 (+ 이미 저장한 답)
  const [entries, setEntries] = useState<Record<number, Entry>>({}) // 문항 번호 → 입력
  const [notes, setNotes] = useState<Record<number, string>>({}) // 문항 번호마다 덧붙여 적은 말 (면담형 검사, F23-a)
  const [gate, setGate] = useState<number | null>(null) // 먼저 묻는 질문의 응답 (F23-e). 그런 질문이 없는 검사는 늘 비어 있다
  const [loadError, setLoadError] = useState("")
  const [error, setError] = useState("")
  const [asked, setAsked] = useState(false) // '채점'을 눌렀는데 빠진 문항이 있었는가 (F23-m). 그 뒤로는 지금 빠져 있는 문항을 그때그때 적어 보인다
  const [saving, setSaving] = useState(false) // 보내는 중이면 버튼을 잠근다
  const [deleting, setDeleting] = useState(false) // 이 실시를 지우는 중
  const [savedCount, setSavedCount] = useState(0) // 채점하기 도중 서버에 저장된 답 수 — 중간에 실패하면 0이 아니다
  const rowRefs = useRef<(HTMLElement | null)[]>([]) // 문항 줄들. 숫자 키를 누르면 다음 줄로 초점을 옮기려고
  const submitRef = useRef<HTMLButtonElement | null>(null) // 마지막 문항 다음은 '채점하기'
  const [scan, setScan] = useState<ScanResult | null>(null) // 찍은 검사지를 읽은 결과 — 편 사진과 읽은 답 (F8)
  const [scanning, setScanning] = useState(false)
  const [scanError, setScanError] = useState("")
  const fileRef = useRef<HTMLInputElement | null>(null) // 숨긴 파일 칸 — 버튼이 대신 연다 (태블릿에선 바로 카메라)

  // 처음 그려진 뒤: 실시 정보(누구의 무슨 검사인가)를 먼저 보고, 종이 실시이고 아직 채점 전이면 문항을 불러온다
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
        const restored: Record<number, Entry> = {} // 이미 저장한 답이 있으면(보내다 끊긴 경우 등) 채워 둔다
        for (const saved of loaded.answers) {
          if (saved.skipped) {
            restored[saved.no] = "skip"
          } else if (saved.value !== null) {
            restored[saved.no] = saved.value
          }
        }
        setEntries(restored)
        setGate(loaded.gate?.value ?? null)
        setNotes(Object.fromEntries(loaded.answers.filter((saved) => saved.note).map((saved) => [saved.no, saved.note ?? ""])))
        setForm(loaded)
      } catch (err) {
        setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [runId])

  const goBack = useGoBack(PAPER_PARENTS, run === null ? "/students" : `/students/${run.student.id}`) // 돌아가기 (F18-f, back.ts)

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

  // ── 여기부터는 입력하는 중 (위에서 return하지 않았으면 run · form이 있다) ──
  // 먼저 묻는 질문 (F23-e): 이어서 묻는 답을 골라야 아래 문항을 입력한다. 다른 답이면 문항 없이 채점한다(그 실시도 기록으로 남는다)
  const open = form.gate == null || (gate !== null && form.gate.continue_values.includes(gate))
  const gateMissing = form.gate != null && gate === null
  const missing = open ? form.items.filter((item) => entries[item.no] === undefined) : [] // 아직 입력하지 않은 문항
  // '채점'을 눌렀는데 빠진 문항이 있었으면 그 뒤로는 지금 빠져 있는 문항을 적어 보인다 (F23-m).
  // 전에는 누른 순간의 글이 그대로 남아, 빠진 문항을 채운 뒤에도 '아직 입력하지 않은 문항: 4번'이 '4 / 4문항 입력' 옆에 보였다
  const missingText = asked && (gateMissing || missing.length > 0)
    ? `아직 입력하지 않은 문항: ${[...(gateMissing ? ["첫 질문"] : []), ...missing.map((item) => `${item.no}번`)].join(", ")}`
    : ""
  const firstEmpty = form.items.findIndex((item) => entries[item.no] === undefined) // 처음 열 때 초점을 둘 줄
  const cells = { "--cells": form.options.length + 1 } as CSSProperties // 보기마다 한 칸 + 무응답 한 칸. 칸의 폭은 index.css가 정한다(휴대폰에서는 문항 글 아래에 선다)
  // 면담형 검사 (F23-a): 문항마다 보기가 다르거나 덧붙여 적는 말이 있다. 표 대신 문항마다 보기를 줄로 늘어놓는다
  const interview = form.items.some((item) => item.options != null || item.followup != null) // != null : 칸이 없는 것과 null을 함께 거른다 (F23-h)
  const followed = (item: RunForm["items"][number]) => { const entry = entries[item.no]; return item.followup != null && typeof entry === "number" && item.followup.values.includes(entry) }
  const stored = Math.max(form.answers.length + (form.gate?.value != null ? 1 : 0), savedCount) // 서버에 이미 저장된 답(먼저 묻는 질문의 답도 센다). 하나라도 있으면 지울 수 없다(서버가 409). 열 때 복원한 답과 이번에 저장된 답
  const scanStatus: Record<number, ScanAnswer["status"]> = Object.fromEntries((scan?.answers ?? []).map((answer) => [answer.no, answer.status])) // 문항 → 사진에서 어떻게 읽혔나
  const readCount = (scan?.answers ?? []).filter((answer) => answer.status === "read").length
  const checkCount = (scan?.answers.length ?? 0) - readCount // 상담사가 볼 문항 (표시 없음 · 둘 이상)

  // 한 문항의 입력을 바꾼다. setEntries((current) => …) : 바로 앞의 값을 받아 새 값을 만든다 —
  // 키를 빠르게 연달아 눌러서 앞의 변경이 아직 화면에 반영되기 전이어도 잃어버리지 않게
  function choose(no: number, entry: Entry) {
    setEntries((current) => ({ ...current, [no]: entry }))
  }

  // 그 문항 줄로 초점을 옮긴다 — 고른 칸이 있으면 그 칸, 없으면 첫 칸. 마지막 문항 다음은 '채점하기'
  function focusRow(index: number) {
    if (index < 0) {
      return
    }
    if (index >= rowRefs.current.length) {
      submitRef.current?.focus()
      return
    }
    const row = rowRefs.current[index]
    const target = row?.querySelector<HTMLInputElement>("input:checked") ?? row?.querySelector<HTMLInputElement>("input")
    target?.focus()
  }

  // 숫자 키 = 그 번호의 보기, − = 빈칸 → 고르고 다음 문항으로. ↑ ↓ = 문항 이동 (← → 는 같은 문항 안에서 보기 바꾸기 — 라디오 기본 동작)
  function handleKey(event: KeyboardEvent<HTMLDivElement>, index: number, no: number) {
    const option = form?.options.find((one) => String(one.value) === event.key)
    if (option !== undefined || event.key === "-") {
      event.preventDefault()
      choose(no, option !== undefined ? option.value : "skip")
      focusRow(index + 1)
    } else if (event.key === "ArrowDown") {
      event.preventDefault() // 라디오의 기본 동작(같은 문항의 다음 보기 고르기)을 막고 다음 문항으로
      focusRow(index + 1)
    } else if (event.key === "ArrowUp") {
      event.preventDefault()
      focusRow(index - 1)
    }
  }

  // 찍은 검사지로 채우기 (F8): 서버가 사진을 읽어 답을 돌려주면 입력 칸에 미리 채운다. 서버는 사진도 답도 저장하지 않는다 — '채점하기'를 눌러야 평소처럼 저장.
  // 못 읽은 문항(표시 없음 · 둘 이상)은 비워 둔다 — 그 줄에 표시가 붙고, 상담사가 종이를 보고 넣는다
  async function handlePhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = "" // 같은 파일을 다시 골라도 onChange가 불리게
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

  // 잘못 시작한 실시 지우기(4-2-c): 서버에 저장한 답이 없을 때만 된다 — 채점하기 전엔 서버에 아무것도 보내지 않으니 보통 그렇다.
  // 지우면 같은 학생의 검사 시작 화면으로 — 실시일 · 검사를 다시 고르게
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
      navigate(`/assess?student=${run.student.id}`, { replace: true }) // replace : 뒤로 가기로 지운 실시에 돌아오지 않게
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setDeleting(false)
    }
  }

  // 채점하기: 빠진 문항이 있으면 알려 주고 그 줄로. 다 됐으면 문항마다 저장한 뒤 제출 → 결과 화면
  async function handleSubmit() {
    if (form === null) {
      return
    }
    if (gateMissing || missing.length > 0) {
      setAsked(true) // 빠진 문항을 적은 줄이 보인다(위의 missingText)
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
        await saveGate(runId, gate) // 먼저 묻는 질문의 응답부터 보낸다
        setSavedCount((count) => count + 1)
      }
      for (const item of form.items) { // 한 문항씩 차례로 — 동시에 보내면 서버가 응답 목록을 서로 덮어쓸 수 있다
        if (!open) {
          break // 먼저 묻는 질문에서 마친 입력: 문항은 보내지 않는다
        }
        const entry = entries[item.no]
        const note = followed(item) ? (notes[item.no] ?? "").trim() : "" // 덧붙여 적은 말은 그 물음이 열린 응답일 때만 보낸다
        await saveAnswer(runId, item.no, entry === "skip" ? { skipped: true, note: "" } : { value: entry, note })
        setSavedCount((count) => count + 1) // 여기서 실패하면 앞 문항들은 서버에 남아 있다 — 그러면 '이 실시 지우기'는 숨긴다
      }
      await submitRun(runId) // 채점 · 위기 판단은 서버가 (화면 실시와 같은 엔진)
      navigate(`/runs/${runId}`, { replace: true }) // 결과 화면으로. replace : 뒤로 가기로 입력 화면에 돌아오지 않게
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  // 면담형 검사의 문항들: 문항 글 아래에 그 문항의 보기와 무응답을 한 줄로 나란히(종이 응답 입력의 표와 같은 방향), 물음이 열리면 한 줄 적는 칸
  const interviewItems = interview && form.items.map((item, index) => {
    const entry = entries[item.no]
    return (
      <fieldset key={item.no} className="interview-item" ref={(element) => { rowRefs.current[index] = element }}>
        <legend>{item.no}. {item.text}</legend>
        <div className="interview-options">
          {(item.options ?? form.options).map((option, optionIndex) => (
            <label key={option.value} className="interview-option" data-selected={entry === option.value}>
              <input type="radio" name={`paper-${item.no}`} checked={entry === option.value} onChange={() => choose(item.no, option.value)} autoFocus={index === firstEmpty && optionIndex === 0} />
              {option.label}
            </label>
          ))}
          <label className="interview-option" data-selected={entry === "skip"}>
            <input type="radio" name={`paper-${item.no}`} checked={entry === "skip"} onChange={() => choose(item.no, "skip")} />
            무응답
          </label>
        </div>
        {item.followup != null && followed(item) && (
          <label className="interview-followup">
            {item.followup.label}
            <input value={notes[item.no] ?? ""} maxLength={200} onChange={(event) => setNotes((current) => ({ ...current, [item.no]: event.target.value }))} />
          </label>
        )}
      </fieldset>
    )
  })

  // 먼저 묻는 질문 (F23-e): 번호 없이 문항들 위에 둔다. 무응답은 없다(답이 없으면 문항을 물어야 했는지 알 수 없다)
  const gateField = form.gate && (
    <fieldset className="interview-item">
      <legend>{form.gate.text}</legend>
      <div className="interview-options">
        {form.options.map((option, optionIndex) => (
          <label key={option.value} className="interview-option" data-selected={gate === option.value}>
            <input type="radio" name="paper-gate" checked={gate === option.value} onChange={() => { setGate(option.value); setError("") }} autoFocus={gate === null && optionIndex === 0} />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  )

  return (
    <section className="paper">
      {/* '돌아가기'는 제목 줄 위에 (F22-e) */}
      <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
      <div className="paper-head">
        <h2>
          <span className="result-student"><StudentLabel student={run.student} /></span> <KeepWords text={run.assessment.name} /> {interview ? "응답 입력" : "종이 응답 입력"}
        </h2>
        {/* 실시일(학생이 종이에 답한 날, 4-2-b)은 본문 크기로 — 몰아서 입력할 때 날짜가 잘못 들어간 걸 여기서 알아채게 */}
        <span className="paper-date">실시일 {dateText(run.started_at)}</span>
      </div>
      {/* 학생용 안내문 · 긴 설명은 두지 않는다 — 머리글 줄에 키와 보기 이름이 같이 있다 (4-2-d) */}
      {!interview && <p className="paper-hint">숫자 키로 입력하면 다음 문항으로 넘어갑니다. 무응답은 − 키, 문항 이동은 ↑ ↓ 키</p>}
      {/* 면담형 검사 (F23-a): 상담사가 읽고 묻는 안내문과 출처를 문항 위에 둔다. 출처와 저작권 줄을 보이는 것이 사용 허락의 조건인 검사가 있다 */}
      {interview && <p className="interview-instruction">{form.instruction}</p>}
      {interview && run.assessment.source && <p className="choice-source">{run.assessment.source}</p>}

      {/* 찍은 검사지로 채우기 (F8): 이음노트가 인쇄한 검사지를 찍어 올리면 읽은 답이 아래 칸에 들어간다. 사진은 저장되지 않는다 */}
      {!interview && <div className="paper-scan">
        <input ref={fileRef} type="file" accept="image/*" capture="environment" hidden onChange={handlePhoto} />
        <button type="button" className="line-button" onClick={() => fileRef.current?.click()} disabled={scanning || saving}>
          {scanning ? "읽는 중…" : scan ? "다른 사진으로 다시 인식" : "사진으로 자동 입력"}
        </button>
        {scan && (
          <span className="paper-scan-summary" role="status">
            사진에서 {readCount}문항을 읽었습니다{checkCount > 0 && <>, <b>확인할 문항 {checkCount}</b></>}. 종이와 맞는지 확인한 뒤 채점을 누르세요
          </span>
        )}
        {scanError && <span className="form-error">{scanError}</span>}
      </div>}

      <div className="paper-columns">
      <div className="paper-entry">
      {interview ? <>{gateField}{open && interviewItems}</> : <>
      {/* 머리글: 위 줄은 누를 키(이끼색), 아래 줄은 보기 이름 */}
      <div className="paper-row paper-row-head" style={cells}>
        <span>문항</span>
        {form.options.map((option) => (
          <span key={option.value}><b className="paper-key">{option.value}</b>{option.label}</span>
        ))}
        <span><b className="paper-key">−</b>무응답</span>
      </div>
      {form.items.map((item, index) => {
        const entry = entries[item.no]
        return (
          // role="radiogroup" + aria-labelledby : 이 줄의 칸들이 '이 문항의 보기 묶음'이라고 화면 낭독기에 알린다
          <div
            key={item.no}
            role="radiogroup"
            aria-labelledby={`paper-item-${item.no}`}
            className="paper-row"
            data-scan={scanStatus[item.no]}
            style={cells}
            ref={(element) => { rowRefs.current[index] = element }}
            onKeyDown={(event) => handleKey(event, index, item.no)}
          >
            <span id={`paper-item-${item.no}`} className="paper-text">
              {item.no}. {item.text}
              {scanStatus[item.no] === "blank" && <span className="paper-flag">사진에 표시 없음</span>}
              {scanStatus[item.no] === "unclear" && <span className="paper-flag">둘 이상 표시</span>}
            </span>
            {form.options.map((option, optionIndex) => (
              <label key={option.value} className="paper-cell" data-selected={entry === option.value}>
                <input
                  type="radio"
                  name={`paper-${item.no}`}
                  aria-label={option.label}
                  checked={entry === option.value}
                  onChange={() => choose(item.no, option.value)}
                  autoFocus={index === firstEmpty && optionIndex === 0} // 처음 열 때 첫 빈 문항에서 바로 입력하게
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
      </>}
      </div>
      {scan && (
        // 편 사진 위에 읽은 표시: 읽은 문항은 고른 동그라미에 이끼색 테, 확인할 문항은 그 줄 동그라미 모두에 점토색 테
        <figure className="paper-photo">
          <img src={`data:image/jpeg;base64,${scan.image}`} alt="평면으로 편 검사지 사진" width={scan.width} height={scan.height} />
          <svg viewBox={`0 0 ${scan.width} ${scan.height}`} aria-hidden="true">
            {scan.marks.map((mark) => {
              const status = scanStatus[mark.no]
              const chosen = scan.answers.find((answer) => answer.no === mark.no)?.value
              if (status === "read" && mark.value !== chosen) {
                return null
              }
              return <circle key={`${mark.no}-${mark.value}`} cx={mark.x} cy={mark.y} r={mark.r + 3} data-status={status} />
            })}
          </svg>
          <figcaption className="muted">사진은 저장되지 않습니다</figcaption>
        </figure>
      )}
      </div>

      <div className="paper-actions">
        {open && <span className="muted">{form.items.length - missing.length} / {form.items.length}문항 입력</span>}
        <button ref={submitRef} type="button" className="fill-button paper-submit" onClick={handleSubmit} disabled={saving || deleting}>
          {saving ? "채점하는 중…" : "채점"}
        </button>
        {/* 지우기(4-2-c)는 DOM에서 채점하기 뒤에 — Tab 순서가 마지막 문항 → 채점하기 → 지우기가 되게. 화면에선 CSS order로 채점하기 앞에 놓인다.
            서버에 저장된 답이 있으면(채점하기 도중 끊긴 경우) 서버가 409로 막으니 버튼 대신 그 이유를 보여 준다 */}
        {saving ? null : stored === 0 ? (
          <button type="button" className="line-button" onClick={handleDelete} disabled={saving || deleting}>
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
