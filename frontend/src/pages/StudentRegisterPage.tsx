import { useEffect, useRef, useState, type ReactNode, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, createStudent, getRoster, importStudentsCsv, type CsvChoices } from "../api"
import { HOME, STUDENT_LIST, useGoBack } from "../back"
import Modal from "../components/Modal"
import StudentFields, {
  checkStudentValues,
  emptyStudentValues,
  toStudentBody,
  type StudentValues,
} from "../components/StudentFields"
import { confirmLeave, useDraft } from "../draft"
import StudentLabel from "../components/StudentLabel"
import { schoolYearOf, todayISO } from "../format"
import { STUDENT_STATUS_LABEL } from "../labels"
import type { CsvPending, CsvResult, RosterItem } from "../types"

const REGISTER_PARENTS = [HOME, STUDENT_LIST] // 돌아갈 수 있는 앞 화면
const SEAT_LOOKUP_DELAY = 300 // ms

function seatCode(grade: string, classNo: string, number: string): string {
  // 서버의 display_code와 같은 형식
  return `${Number(grade)}-${Number(classNo)}-${String(Number(number)).padStart(2, "0")}`
}

// 줄 번호별로 고른 지난해 학생의 번호. 새 학생이면 null
type CsvPicks = Record<number, number | null>

// 미리 보기를 다시 한 뒤에도 맞는 것만 남긴다
function stillValid(picks: CsvPicks, rows: CsvPending[]): CsvPicks {
  const kept: CsvPicks = {}
  for (const row of rows) {
    const pick = picks[row.line]
    if (pick === null || (pick !== undefined && row.candidates.some((one) => one.id === pick))) {
      kept[row.line] = pick
    }
  }
  return kept
}

// 학생 등록 화면. 등록한 학생은 내 담당이 된다
// 자리를 적으면 전교생 명단에서 같은 자리의 학생을 찾아 이름을 채운다
// 명단(CSV)은 되돌릴 수 없어 미리 보기를 거쳐야 올릴 수 있다
function StudentRegisterPage() {
  const navigate = useNavigate()
  // 2월에 새 학년도 명단을 올릴 때는 다음 학년도를 고른다
  const thisYear = schoolYearOf(todayISO())
  const [schoolYear, setSchoolYear] = useState(String(thisYear))
  const [values, setValues] = useState<StudentValues>(emptyStudentValues)
  const [touched, setTouched] = useState(false) // 고친 칸이 있는지. 나갈 때 묻는다
  useDraft(touched)
  const [match, setMatch] = useState<RosterItem | null>(null) // 명단에서 찾은 같은 자리의 학생
  const [oneError, setOneError] = useState("")
  const [seatHidden, setSeatHidden] = useState(false) // 다른 상담사의 학생이 있는 자리
  const [saving, setSaving] = useState(false)
  const filledName = useRef("") // 명단에서 채운 이름. 직접 고친 이름은 덮어쓰지 않는다
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<CsvResult | null>(null) // dry_run의 결과
  const [done, setDone] = useState<CsvResult | null>(null)
  const [picks, setPicks] = useState<CsvPicks>({}) // 아직 고르지 않은 줄은 들어 있지 않다
  const [graduate, setGraduate] = useState(false) // 새 명단에 없는 지난해 최고 학년을 졸업으로 처리할지
  const [graduatedOn, setGraduatedOn] = useState("")
  const [csvError, setCsvError] = useState("")
  const [busy, setBusy] = useState(false)
  const [csvOpen, setCsvOpen] = useState(false)

  const goBack = useGoBack(REGISTER_PARENTS, "/students")

  // 자리를 다 적으면 명단에서 찾는다
  const seat =
    values.grade !== "" && values.classNo !== "" && values.number !== ""
      ? seatCode(values.grade, values.classNo, values.number)
      : ""
  useEffect(() => {
    if (seat === "") {
      setMatch(null)
      return
    }
    let stale = false
    const timer = setTimeout(() => {
      // 전출한 학생의 번호도 빈 자리로 보지 않는다
      getRoster({ q: seat, year: Number(schoolYear), past: true })
        .then((rows) => {
          if (stale) {
            return
          }
          const found = rows.find((one) => one.display_code === seat) ?? null
          setMatch(found)
          if (found !== null && !found.is_mine) {
            setValues((current) =>
              current.name.trim() === "" || current.name === filledName.current
                ? { ...current, name: found.name }
                : current,
            )
            filledName.current = found.name
          }
        })
        // 명단을 받지 못해도 등록할 수 있다. 같은 자리인지는 서버가 다시 확인한다
        .catch(() => {
          if (!stale) setMatch(null)
        })
    }, SEAT_LOOKUP_DELAY)
    return () => {
      stale = true
      clearTimeout(timer)
    }
  }, [seat, schoolYear])

  async function registerOne(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const problem = checkStudentValues(values)
    setOneError(problem)
    setSeatHidden(false)
    if (problem) {
      return
    }
    setSaving(true)
    try {
      const created = await createStudent({
        ...toStudentBody(values),
        school_year: Number(schoolYear),
      })
      setTouched(false)
      navigate(`/students/${created.id}`)
    } catch (err) {
      // 같은 자리에 학생이 있으면 409
      setOneError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      // 명단에는 없는데 서버가 자리가 찼다고 답한 경우
      setSeatHidden(err instanceof ApiError && err.status === 409 && match === null)
      setSaving(false)
    }
  }

  // 파일이나 학년도가 바뀌면 미리 보기를 비운다
  function clearCsv() {
    setPreview(null)
    setDone(null)
    setPicks({})
    setGraduate(false)
    setGraduatedOn("")
  }

  function pickFile(picked: File | null) {
    setFile(picked)
    clearCsv()
    setCsvError("")
  }

  // 확인할 줄을 모두 고르기 전에는 올릴 수 없다
  // 같은 학생으로 고른 학생은 졸업하지 않으므로 졸업 인원에서 뺀다
  const pending = preview?.to_confirm ?? []
  const waiting = pending.filter((row) => picks[row.line] === undefined).length
  const staying = new Set(
    pending.flatMap((row) =>
      row.candidates
        .filter((one) => one.leaving && picks[row.line] === one.id)
        .map((one) => one.id),
    ),
  )
  const leaving = preview?.graduating ? preview.graduating.count - staying.size : 0
  // 새로 넣거나 지난해 학생과 이어지는 줄의 수
  const total = preview === null ? 0 : preview.added + preview.linked + pending.length
  const onlyGraduating = total === 0 && graduate && leaving > 0 // 넣을 줄 없이 졸업 처리만 할 때

  async function previewCsv() {
    if (file === null) {
      return
    }
    setCsvError("")
    setBusy(true)
    try {
      const counted = await importStudentsCsv(file, true, Number(schoolYear))
      setPreview(counted)
      setPicks((current) => stillValid(current, counted.to_confirm))
      if (counted.graduating === null) {
        setGraduate(false)
      }
    } catch (err) {
      setCsvError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  async function uploadCsv(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (file === null || preview === null) {
      return
    }
    setCsvError("")
    setBusy(true)
    try {
      const choices: CsvChoices = { graduate: graduate && leaving > 0, graduatedOn }
      if (pending.length > 0) {
        choices.links = picks
      }
      setDone(await importStudentsCsv(file, false, Number(schoolYear), choices))
      setPreview(null)
      setPicks({})
      setGraduate(false)
      setGraduatedOn("")
    } catch (err) {
      setCsvError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setPreview(null) // 그사이 명단이 바뀌었으면 미리 보기부터 다시 한다. 고른 것은 남겨 둔다
    } finally {
      setBusy(false)
    }
  }

  let seatNote: ReactNode = null
  if (match !== null) {
    seatNote = (
      <p className="seat-note" role="status">
        {match.is_mine ? (
          <>
            이미 등록한 학생입니다:{" "}
            <Link to={`/students/${match.id}`}>
              <StudentLabel student={match} />
            </Link>
          </>
        ) : (
          <>
            명단에 있는 학생입니다: <StudentLabel student={match} />. 등록하면 담당 학생이 됩니다.
          </>
        )}
      </p>
    )
  }

  return (
    <section className="register">
      <button
        type="button"
        className="link-button"
        onClick={() => {
          if (confirmLeave()) goBack()
        }}
      >
        ← 돌아가기
      </button>
      <div className="page-head">
        <h2>학생 등록</h2>
        <label className="register-year">
          학년도
          <select
            name="school_year"
            value={schoolYear}
            onChange={(e) => {
              setSchoolYear(e.target.value)
              clearCsv()
            }}
          >
            {[thisYear - 1, thisYear, thisYear + 1].map((year) => (
              <option key={year} value={year}>
                {year}학년도
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="line-button register-csv-open"
          onClick={() => setCsvOpen(true)}
        >
          명단 업로드 (CSV)
        </button>
      </div>

      <form
        className="note-form register-one"
        onSubmit={registerOne}
        onChange={() => setTouched(true)}
      >
        <StudentFields
          values={values}
          onChange={(patch) => setValues((current) => ({ ...current, ...patch }))}
          seatNote={seatNote}
        />
        {oneError && (
          <p className="form-error">
            {oneError}
            {!seatHidden && (
              <>
                {" "}
                <Link to="/students">학생 목록에서 검색</Link>
              </>
            )}
          </p>
        )}
        <div className="note-form-buttons">
          <button type="submit" className="fill-button" disabled={saving}>
            {saving ? "등록 중…" : "등록"}
          </button>
          <button
            type="button"
            className="line-button"
            onClick={() => {
              if (confirmLeave()) goBack()
            }}
            disabled={saving}
          >
            취소
          </button>
        </div>
      </form>

      {csvOpen && (
        <Modal
          labelledBy="register-csv-title"
          onClose={() => setCsvOpen(false)}
          className="form-modal"
        >
          <form className="note-form register-csv" onSubmit={uploadCsv}>
            <h3 id="register-csv-title">전교생 명단 (CSV)</h3>
            <p id="csv-hint" className="muted">
              명단은 학급 실시의 반 명단과 등록할 때 이름 확인에 씁니다. 학생 목록에는 등록한 학생만
              보입니다. CSV 열: 학년, 반, 번호, 이름 (학년도 열이 없으면 {schoolYear}학년도). 새
              학년도 명단에 이전 반, 이전 번호 열이 있으면 지난해 학생과 연결해 기록이 이어집니다.
              다른 열은 읽지 않습니다.
            </p>
            <label>
              명단 파일 (CSV)
              {/* 같은 이름의 파일을 다시 고르면 Chromium이 change를 보내지 않으므로 입력을 비운다 */}
              <input
                name="file"
                type="file"
                accept=".csv,text/csv"
                aria-describedby="csv-hint"
                disabled={busy}
                onClick={(e) => {
                  e.currentTarget.value = ""
                  pickFile(null)
                }}
                onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
              />
            </label>
            {csvError && <p className="form-error">{csvError}</p>}
            <div role="status">
              {preview && (
                <div className="csv-preview">
                  <p>
                    {preview.school_years.join(", ")}학년도: <b>{preview.added}</b>명 추가,{" "}
                    {preview.linked > 0 && (
                      <>
                        <b>{preview.linked}</b>명 지난해 학생과 연결,{" "}
                      </>
                    )}
                    <b>{preview.skipped}</b>명 이미 있음, <b>{preview.conflicts.length}</b>건 겹침
                  </p>
                  <CsvConflicts conflicts={preview.conflicts} />
                </div>
              )}
              {done && (
                <div className="csv-done">
                  <p>
                    <b>{done.added}</b>명을 명단에 넣었습니다.{" "}
                    {done.linked > 0 && (
                      <>
                        <b>{done.linked}</b>명을 지난해 학생과 연결했습니다.{" "}
                      </>
                    )}
                    {done.graduated > 0 && (
                      <>
                        <b>{done.graduated}</b>명을 졸업으로 처리했습니다.{" "}
                      </>
                    )}
                    {done.skipped}명 이미 있음, {done.conflicts.length}건 겹침. 학급 실시는{" "}
                    <Link to="/assess/class">학급 검사</Link>에서 엽니다.
                  </p>
                  <CsvConflicts conflicts={done.conflicts} />
                </div>
              )}
            </div>
            {preview !== null && pending.length > 0 && (
              <CsvConfirm
                rows={pending}
                picks={picks}
                onPick={(changes) => setPicks((current) => ({ ...current, ...changes }))}
              />
            )}
            {preview !== null && preview.graduating !== null && leaving > 0 && (
              <div className="csv-graduate">
                <label className="csv-check">
                  <input
                    type="checkbox"
                    name="graduate"
                    checked={graduate}
                    onChange={(e) => setGraduate(e.target.checked)}
                  />
                  새 명단에 없는 {preview.graduating.school_year}학년도 {preview.graduating.grade}
                  학년 {leaving}명을 졸업으로 처리
                </label>
                {graduate && (
                  <label className="csv-date">
                    졸업일 (선택)
                    <input
                      name="graduated_on"
                      type="date"
                      min="2000-01-01"
                      max={todayISO()}
                      value={graduatedOn}
                      onChange={(e) => setGraduatedOn(e.target.value)}
                    />
                  </label>
                )}
              </div>
            )}
            <div className="note-form-buttons">
              <button type="button" className="line-button" onClick={() => setCsvOpen(false)}>
                닫기
              </button>
              {preview === null ? (
                <button
                  type="button"
                  className="fill-button"
                  onClick={previewCsv}
                  disabled={file === null || busy}
                >
                  {busy ? "세어 보는 중…" : "미리 보기"}
                </button>
              ) : (
                <button
                  type="submit"
                  className="fill-button"
                  disabled={busy || waiting > 0 || (total === 0 && !onlyGraduating)}
                >
                  {busy ? "업로드 중…" : onlyGraduating ? "졸업 처리" : `${total}명 업로드`}
                </button>
              )}
              {waiting > 0 && <span className="csv-waiting">고르지 않은 줄 {waiting}개</span>}
            </div>
          </form>
        </Modal>
      )}
    </section>
  )
}

// 이전 자리로 잇지 못했지만 이름이 같은 지난해 학생이 있는 줄. 이름만 같을 수 있어 상담사가 고른다
// 후보가 여럿이거나 다른 줄과 겹치거나 같은 학년이면 하나씩 확인하도록 위에 둔다
// 나머지(한 학년 아래의 후보 한 명)는 버튼으로 한꺼번에 고를 수 있다
const gradeOf = (code: string) => Number(code.split("-")[0]) // "2-1-07"의 학년

function CsvConfirm({
  rows,
  picks,
  onPick,
}: {
  rows: CsvPending[]
  picks: CsvPicks
  onPick: (changes: CsvPicks) => void
}) {
  const offered = new Map<number, number>() // 후보 학생별로 몇 줄의 후보인지
  for (const row of rows) {
    for (const one of row.candidates) {
      offered.set(one.id, (offered.get(one.id) ?? 0) + 1)
    }
  }
  // 그 줄보다 한 학년 아래였던 학생
  const promoted = (row: CsvPending, code: string) =>
    gradeOf(code) === gradeOf(row.display_code) - 1
  const simple = (row: CsvPending) =>
    row.candidates.length === 1 &&
    offered.get(row.candidates[0].id) === 1 &&
    promoted(row, row.candidates[0].display_code)
  const ordered = [...rows.filter((row) => !simple(row)), ...rows.filter(simple)]
  const open = rows.filter((row) => simple(row) && picks[row.line] === undefined) // 버튼으로 한꺼번에 고를 줄
  const taken = new Set(Object.values(picks).filter((id): id is number => id !== null))
  return (
    <fieldset className="form-section csv-confirm">
      <legend>같은 학생인지 확인</legend>
      {open.length > 0 && (
        <button
          type="button"
          className="line-button"
          onClick={() =>
            onPick(Object.fromEntries(open.map((row) => [row.line, row.candidates[0].id])))
          }
        >
          지난해 학생이 한 명뿐인 줄은 모두 같은 학생으로
        </button>
      )}
      <ul className="csv-confirm-list">
        {ordered.map((row) => (
          <li key={row.line}>
            <div
              className="csv-confirm-row"
              role="radiogroup"
              aria-label={`${row.line}줄 ${row.name} ${row.display_code}`}
            >
              <span className="csv-confirm-who">
                {row.line}줄 {row.name} {row.display_code}
              </span>
              <div className="csv-confirm-options">
                {row.candidates.map((one) => (
                  <label key={one.id}>
                    <input
                      type="radio"
                      name={`link-${row.line}`}
                      checked={picks[row.line] === one.id}
                      disabled={taken.has(one.id) && picks[row.line] !== one.id}
                      onChange={() => onPick({ [row.line]: one.id })}
                    />
                    지난해 {one.display_code}
                    {one.status !== "enrolled" && ` ${STUDENT_STATUS_LABEL[one.status]}`}
                    {!promoted(row, one.display_code) && " (같은 학년)"}
                  </label>
                ))}
                <label>
                  <input
                    type="radio"
                    name={`link-${row.line}`}
                    checked={picks[row.line] === null}
                    onChange={() => onPick({ [row.line]: null })}
                  />
                  새 학생
                </label>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </fieldset>
  )
}

// 다른 상담사의 학생이 있는 자리면 누구인지 알리지 않는다
function conflictReason(one: CsvResult["conflicts"][number]): string {
  switch (one.kind) {
    case "previous_name":
      return `지난해 ${one.previous_code}의 학생(${one.existing_name})과 이름이 달라 넣지 않습니다`
    case "moved":
      return `이 학생은 이미 ${one.previous_code}에 있어 넣지 않습니다`
    case "occupied":
      return "그 자리에 같은 이름으로 등록한 학생이 있어 넣지 않습니다"
    default:
      return one.existing_name === null
        ? "이미 있는 자리라 넣지 않습니다"
        : `그 자리에 이미 ${one.existing_name} 학생이 있어 넣지 않습니다`
  }
}

const CONFLICTS_SHOWN = 5

function CsvConflicts({ conflicts }: { conflicts: CsvResult["conflicts"] }) {
  const [all, setAll] = useState(false)
  const list = useRef<HTMLUListElement>(null)
  // 누른 버튼이 사라지므로 처음 드러난 줄로 초점을 옮긴다
  useEffect(() => {
    if (all) {
      ;(list.current?.children[CONFLICTS_SHOWN] as HTMLElement | undefined)?.focus()
    }
  }, [all])
  if (conflicts.length === 0) {
    return null
  }
  return (
    <>
      <ul className="csv-conflicts" ref={list}>
        {(all ? conflicts : conflicts.slice(0, CONFLICTS_SHOWN)).map((one) => (
          <li key={one.line} tabIndex={-1}>
            {one.line}줄 {one.name} {one.display_code}: {conflictReason(one)}
          </li>
        ))}
      </ul>
      {!all && conflicts.length > CONFLICTS_SHOWN && (
        <button type="button" className="link-button" onClick={() => setAll(true)}>
          나머지 {conflicts.length - CONFLICTS_SHOWN}건 보기
        </button>
      )}
    </>
  )
}

export default StudentRegisterPage
