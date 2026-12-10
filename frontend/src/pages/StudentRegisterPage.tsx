import { useEffect, useRef, useState, type ReactNode, type SubmitEvent } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, createStudent, getRoster, importStudentsCsv } from "../api"
import { HOME, STUDENT_LIST, useGoBack } from "../back"
import Modal from "../components/Modal"
import StudentFields, { checkStudentValues, emptyStudentValues, toStudentBody, type StudentValues } from "../components/StudentFields"
import { confirmLeave, useDraft } from "../draft"
import StudentLabel from "../components/StudentLabel"
import { schoolYearOf, studentLabel, todayISO } from "../format"
import type { CsvResult, RosterItem } from "../types"

// 학생 등록 화면 (4-9-c → F18-g, 결정 93): 등록한 학생은 등록한 상담사의 담당이 되어 바로 학생 목록에 보인다 — 다른 상담 도구의 '신규 내담자 등록'처럼 학생 정보의 칸을 여기서 다 적는다
// (components/StudentFields: 기본 정보 · 위기 정보 · 동의 · 연락처 · 메모). 끝나면 바로 그 학생 화면으로(거기서 접수 · 검사 시작).
// 자리(학년도 · 학년 · 반 · 번호)를 다 적으면 전교생 명단에서 그 자리를 찾아 본다 — 명단(CSV)의 학생이면 이름을 채우고 한 줄로 알린다(등록하면 그 학생이 내 담당이 된다, 새 줄을 만들지 않는다).
// 아래의 '전교생 명단(CSV)'은 등록이 아니라 명단이다 — 학급 실시의 반 명단과 여기의 이름 확인에 쓰고, 학생 목록엔 보이지 않는다. 되돌리기가 없으니 '미리 보기'로 세어 본 뒤 올린다.
// 학년도는 맨 위에서 한 번 고르고 둘이 같이 쓴다(결정 61 — 다른 상담 도구처럼).
const REGISTER_PARENTS = [HOME, STUDENT_LIST]   // 돌아가기가 갈 수 있는 앞 화면 (F18-f)
const SEAT_LOOKUP_DELAY = 300 // 번호를 치는 동안 자리마다 묻지 않게

function seatCode(grade: string, classNo: string, number: string): string {
  return `${Number(grade)}-${Number(classNo)}-${String(Number(number)).padStart(2, "0")}` // 서버의 display_code와 같은 모양 '2-1-07'
}

function StudentRegisterPage() {
  const navigate = useNavigate()
  // 학년도 — 개별 · 명단 공통. 기본은 오늘이 속한 학년도, 2월에 새 학년도 명단을 올릴 땐 다음 학년도를 고른다
  const thisYear = schoolYearOf(todayISO())
  const [schoolYear, setSchoolYear] = useState(String(thisYear))
  // 한 명 등록
  const [values, setValues] = useState<StudentValues>(emptyStudentValues)
  const [touched, setTouched] = useState(false) // 칸을 하나라도 바꿨는가 — 나갈 때 묻는다 (결정 69)
  useDraft(touched)
  const [match, setMatch] = useState<RosterItem | null>(null) // 명단에서 찾은 같은 자리의 학생 (없으면 null)
  const [oneError, setOneError] = useState("")
  const [seatHidden, setSeatHidden] = useState(false) // 다른 계정의 학생이 앉은 자리라 서버가 이름 없이 거절했다. 내 학생 목록에는 없으니 검색 링크를 붙이지 않는다 (F25-j)
  const [saving, setSaving] = useState(false)
  const filledName = useRef("") // 명단에서 채워 준 이름 — 상담사가 고쳐 쓴 이름은 다시 덮어쓰지 않는다
  // 명단 올리기
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<CsvResult | null>(null) // 미리 보기(dry_run) 결과
  const [done, setDone] = useState<CsvResult | null>(null) // 올린 결과
  const [csvError, setCsvError] = useState("")
  const [busy, setBusy] = useState(false)
  const [csvOpen, setCsvOpen] = useState(false) // '명단 올리기' 창 (F22-e)

  const goBack = useGoBack(REGISTER_PARENTS, "/students") // 돌아가기 (F18-f, back.ts)

  // 자리가 다 차면 명단에서 그 자리를 찾는다 (F18-g): 명단의 학생이면 이름이 비어 있을 때 채워 준다. 자리나 학년도를 바꾸면 다시
  const seat = values.grade !== "" && values.classNo !== "" && values.number !== "" ? seatCode(values.grade, values.classNo, values.number) : ""
  useEffect(() => {
    if (seat === "") {
      setMatch(null)
      return
    }
    let stale = false
    const timer = setTimeout(() => {
      getRoster({ q: seat, year: Number(schoolYear) })
        .then((rows) => {
          if (stale) {
            return
          }
          const found = rows.find((one) => one.display_code === seat) ?? null
          setMatch(found)
          if (found !== null && !found.is_mine) {
            setValues((current) => (current.name.trim() === "" || current.name === filledName.current ? { ...current, name: found.name } : current))
            filledName.current = found.name
          }
        })
        .catch(() => { if (!stale) setMatch(null) }) // 명단을 못 받아도 등록은 할 수 있다 — 서버가 같은 자리를 다시 본다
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
      const created = await createStudent({ ...toStudentBody(values), school_year: Number(schoolYear) })
      setTouched(false)
      navigate(`/students/${created.id}`) // 바로 그 학생 화면 — 접수 · 검사 시작이 거기 있다 (케이스가 있으면 케이스 화면이 받는다)
    } catch (err) {
      setOneError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") // 같은 자리면 서버의 409 문구("이미 있는 자리입니다: 2-1-07 강하루")가 그대로
      setSeatHidden(err instanceof ApiError && err.status === 409 && match === null) // 명단에서 찾지 못한 자리인데 서버는 차 있다고 답했다
      setSaving(false)
    }
  }

  function pickFile(picked: File | null) {
    setFile(picked)
    setPreview(null)
    setDone(null)
    setCsvError("")
  }

  async function previewCsv() {
    if (file === null) {
      return
    }
    setCsvError("")
    setBusy(true)
    try {
      setPreview(await importStudentsCsv(file, true, Number(schoolYear)))
    } catch (err) {
      setCsvError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") // 틀린 줄이 있으면 서버가 줄 번호와 이유를 준다
    } finally {
      setBusy(false)
    }
  }

  async function uploadCsv(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (file === null) {
      return
    }
    setCsvError("")
    setBusy(true)
    try {
      setDone(await importStudentsCsv(file, false, Number(schoolYear)))
      setPreview(null)
    } catch (err) {
      setCsvError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  // 자리 줄 아래 한 줄: 명단에서 찾은 학생. 이미 내 학생이거나 담당 없는 명단 학생(다른 계정의 학생은 명단에 오지 않는다, F25-j)
  let seatNote: ReactNode = null
  if (match !== null) {
    seatNote = (
      <p className="seat-note" role="status">
        {match.is_mine
          ? <>이미 등록한 학생입니다: <Link to={`/students/${match.id}`}><StudentLabel student={match} /></Link></>
          : `명단에 있는 학생입니다: ${studentLabel(match)}. 등록하면 담당 학생이 됩니다.`}
      </p>
    )
  }

  return (
    <section className="register">
      <button type="button" className="link-button" onClick={() => { if (confirmLeave()) goBack() }}>← 돌아가기</button>
      {/* 제목 줄 (F22-e): 제목과 학년도는 왼쪽에, 가끔 쓰는 '명단 올리기'는 오른쪽 끝에 둔다 */}
      <div className="page-head">
      <h2>학생 등록</h2>
      <label className="register-year">
        학년도
        <select name="school_year" value={schoolYear} onChange={(e) => { setSchoolYear(e.target.value); setPreview(null); setDone(null) }}>
          {[thisYear - 1, thisYear, thisYear + 1].map((year) => <option key={year} value={year}>{year}학년도</option>)}
        </select>
      </label>
      <button type="button" className="line-button register-csv-open" onClick={() => setCsvOpen(true)}>명단 올리기 (CSV)</button>
      </div>

      <form className="note-form register-one" onSubmit={registerOne} onChange={() => setTouched(true)}>
        <StudentFields values={values} onChange={(patch) => setValues((current) => ({ ...current, ...patch }))} seatNote={seatNote} />
        {oneError && <p className="form-error">{oneError}{!seatHidden && <> <Link to="/students">학생 목록에서 검색</Link></>}</p>}
        <div className="note-form-buttons">
          <button type="submit" className="fill-button" disabled={saving}>{saving ? "등록 중…" : "등록"}</button>
          <button type="button" className="line-button" onClick={() => { if (confirmLeave()) goBack() }} disabled={saving}>취소</button>
        </div>
      </form>

      {/* 전교생 명단은 창으로 (F22-e): 한 해에 한두 번 쓰는 일이라 화면의 절반을 늘 차지하지 않게 했다. 입력이 파일 하나뿐인 짧은 양식은 창이 맞다(IBM Carbon의 양식 규칙) */}
      {csvOpen && (
      <Modal labelledBy="register-csv-title" onClose={() => setCsvOpen(false)} className="form-modal">
      <form className="note-form register-csv" onSubmit={uploadCsv}>
        <h3 id="register-csv-title">전교생 명단 (CSV)</h3>
        {/* 상담사가 미리 알아야 할 것만: 명단이 무엇에 쓰이는지, 칸 이름. 나머지 규칙(순서 무관 · 모르는 칸 무시 · 틀린 줄이 있으면 안 넣음)은 서버 문구가 그때그때 말한다 */}
        <p id="csv-hint" className="muted">명단은 학급 실시의 반 명단과 등록할 때 이름 확인에 씁니다. 학생 목록에는 등록한 학생만 보입니다. CSV 열: 학년, 반, 번호, 이름 (학년도 열이 없으면 {schoolYear}학년도). 다른 열은 읽지 않습니다.</p>
        <label>
          명단 파일 (CSV)
          {/* 고를 때마다 입력과 상태를 비운다 — Chromium은 같은 이름의 파일을 다시 고르면 change를 내지 않아, 고친 파일을 다시 올릴 길이 없어진다 */}
          <input
            name="file"
            type="file"
            accept=".csv,text/csv"
            aria-describedby="csv-hint"
            disabled={busy}
            onClick={(e) => { e.currentTarget.value = ""; pickFile(null) }}
            onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
          />
        </label>
        {csvError && <p className="form-error">{csvError}</p>}
        <div role="status">
          {preview && (
            <div className="csv-preview">
              <p>{preview.school_year}학년도: <b>{preview.added}</b>명 추가, <b>{preview.skipped}</b>명 이미 있음, <b>{preview.conflicts.length}</b>건 겹침</p>
              <CsvConflicts conflicts={preview.conflicts} />
            </div>
          )}
          {done && (
            <div className="csv-done">
              <p><b>{done.added}</b>명을 명단에 넣었습니다. {done.skipped}명 이미 있음, {done.conflicts.length}건 겹침. 학급 실시는 <Link to="/assess/class">검사 시작의 학급 실시</Link>에서 엽니다.</p>
              <CsvConflicts conflicts={done.conflicts} />
            </div>
          )}
        </div>
        <div className="note-form-buttons">
          <button type="button" className="line-button" onClick={() => setCsvOpen(false)}>닫기</button>
          {preview === null
            ? <button type="button" className="fill-button" onClick={previewCsv} disabled={file === null || busy}>{busy ? "세어 보는 중…" : "미리 보기"}</button>
            : <button type="submit" className="fill-button" disabled={busy || preview.added === 0}>{busy ? "올리는 중…" : `${preview.added}명 올리기`}</button>}
        </div>
      </form>
      </Modal>
      )}
    </section>
  )
}

// 겹친 줄(같은 자리에 다른 이름) — 5줄까지, 나머지는 '나머지 N건 보기' (F4-2: 다른 학년도의 명단을 올리면 거의 모든 줄이 겹친다)
const CONFLICTS_SHOWN = 5

function CsvConflicts({ conflicts }: { conflicts: CsvResult["conflicts"] }) {
  const [all, setAll] = useState(false)
  const list = useRef<HTMLUListElement>(null)
  // 펼치면 초점을 처음 드러난 줄로 — 누른 단추가 사라지며 초점이 떨어지지 않게 (케이스의 쪽 번호와 같은 규칙)
  useEffect(() => {
    if (all) {
      (list.current?.children[CONFLICTS_SHOWN] as HTMLElement | undefined)?.focus()
    }
  }, [all])
  if (conflicts.length === 0) {
    return null
  }
  return (
    <>
      <ul className="csv-conflicts" ref={list}>
        {(all ? conflicts : conflicts.slice(0, CONFLICTS_SHOWN)).map((one) => (
          <li key={one.line} tabIndex={-1}>{one.line}줄 {one.name} {one.display_code}: 그 자리에 이미 {one.existing_name} 학생이 있어 넣지 않습니다</li>
        ))}
      </ul>
      {!all && conflicts.length > CONFLICTS_SHOWN && (
        <button type="button" className="link-button" onClick={() => setAll(true)}>나머지 {conflicts.length - CONFLICTS_SHOWN}건 보기</button>
      )}
    </>
  )
}

export default StudentRegisterPage
