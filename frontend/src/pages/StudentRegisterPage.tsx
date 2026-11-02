import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useLocation, useNavigate } from "react-router"

import { ApiError, createStudent, importStudentsCsv } from "../api"
import { schoolYearOf, todayISO } from "../format"
import type { CsvResult } from "../types"

// 학생 등록 화면 (4-9-c): 개별 등록(한 명씩), 또는 일괄 등록(명단 CSV). 등록한 학생은 아직 담당이 없다 — 접수 · 검사 · 일정을 시작하는 사람이 담당(결정 17).
// 개별 등록은 끝나면 바로 그 학생 화면으로(거기서 접수 · 검사 시작). CSV는 되돌리기가 없으니 '미리 보기'로 세어 본 뒤 올린다.
// 학년도는 맨 위에서 한 번 고르고 둘이 같이 쓴다(결정 61 — 다른 상담 도구처럼). 일괄 등록은 학년도 · 학년 · 반 · 번호 · 이름뿐, 나머지는 학생 정보 창에서.
function StudentRegisterPage() {
  const navigate = useNavigate()
  const location = useLocation()
  // 학년도 — 개별 · 일괄 공통. 기본은 오늘이 속한 학년도, 2월에 새 학년도 명단을 올릴 땐 다음 학년도를 고른다
  const thisYear = schoolYearOf(todayISO())
  const [schoolYear, setSchoolYear] = useState(String(thisYear))
  // 한 명 등록
  const [name, setName] = useState("")
  const [grade, setGrade] = useState("")
  const [classNo, setClassNo] = useState("")
  const [number, setNumber] = useState("")
  const [birthDate, setBirthDate] = useState("")
  const [oneError, setOneError] = useState("")
  const [saving, setSaving] = useState(false)
  // 명단 올리기
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<CsvResult | null>(null) // 미리 보기(dry_run) 결과
  const [done, setDone] = useState<CsvResult | null>(null) // 올린 결과
  const [csvError, setCsvError] = useState("")
  const [busy, setBusy] = useState(false)

  function goBack() {
    if (location.key === "default") {
      navigate("/students")
    } else {
      navigate(-1)
    }
  }

  async function registerOne(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setOneError("")
    setSaving(true)
    try {
      const created = await createStudent({ name: name.trim(), school_year: Number(schoolYear), grade: Number(grade), class_no: Number(classNo), number: Number(number), birth_date: birthDate || null })
      navigate(`/students/${created.id}`) // 바로 그 학생 화면 — 접수 · 검사 시작이 거기 있다
    } catch (err) {
      setOneError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") // 같은 자리면 서버의 409 문구("이미 있는 자리입니다 — 2-1-07 강하루")가 그대로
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

  return (
    <section className="register">
      <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>
      <h2>학생 등록</h2>
      <label className="register-year">
        학년도
        <select name="school_year" value={schoolYear} onChange={(e) => { setSchoolYear(e.target.value); setPreview(null); setDone(null) }}>
          {[thisYear - 1, thisYear, thisYear + 1].map((year) => <option key={year} value={year}>{year}학년도</option>)}
        </select>
      </label>

      <form className="note-form register-one" onSubmit={registerOne}>
        <h3>개별 등록</h3>
        <div className="schedule-form-row">
          <label>
            이름
            <input name="name" value={name} onChange={(e) => setName(e.target.value)} maxLength={30} required />
          </label>
          <label>
            학년
            <input name="grade" type="number" min={1} max={6} value={grade} onChange={(e) => setGrade(e.target.value)} required />
          </label>
          <label>
            반
            <input name="class_no" type="number" min={1} max={50} value={classNo} onChange={(e) => setClassNo(e.target.value)} required />
          </label>
          <label>
            번호
            <input name="number" type="number" min={1} max={99} value={number} onChange={(e) => setNumber(e.target.value)} required />
          </label>
          <label>
            생년월일 (선택)
            <input name="birth_date" type="date" min="1990-01-01" max={todayISO()} value={birthDate} onChange={(e) => setBirthDate(e.target.value)} />
          </label>
        </div>
        {oneError && <p className="form-error">{oneError} <Link to="/students">학생 목록에서 찾기</Link></p>}
        <div className="note-form-buttons">
          <button type="submit" className="fill-button" disabled={saving}>{saving ? "등록 중…" : "등록"}</button>
        </div>
      </form>

      <form className="note-form register-csv" onSubmit={uploadCsv}>
        <h3>일괄 등록 (CSV)</h3>
        {/* 상담사가 미리 알아야 할 한 줄만: 칸 이름과 저장 방법. 나머지 규칙(순서 무관 · 모르는 칸 무시 · 틀린 줄이 있으면 안 넣음)은 서버 문구가 그때그때 말한다 */}
        <p id="csv-hint" className="muted">첫 줄이 학년 · 반 · 번호 · 이름인 파일(학년도 열은 선택 — 없으면 위에서 고른 학년도) — 엑셀에서 'CSV UTF-8'로 저장합니다. 생년월일 · 연락처 같은 다른 열은 읽지 않습니다(학생 정보 창에서 적습니다).</p>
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
              <p><b>{preview.added}</b>명 추가 · <b>{preview.skipped}</b>명 이미 있음 · <b>{preview.conflicts.length}</b>건 겹침 — {preview.school_year}학년도</p>
              <CsvConflicts conflicts={preview.conflicts} />
            </div>
          )}
          {done && (
            // 올린 학생은 담당 없음이라 '학생 목록'은 '담당 없음' 보기로 연다 (F4-2-b)
            <div className="csv-done">
              <p><b>{done.added}</b>명 추가했습니다 · {done.skipped}명 이미 있음 · {done.conflicts.length}건 겹침 — <Link to="/students?unassigned=1">학생 목록</Link></p>
              <CsvConflicts conflicts={done.conflicts} />
            </div>
          )}
        </div>
        <div className="note-form-buttons">
          {preview === null
            ? <button type="button" className="fill-button" onClick={previewCsv} disabled={file === null || busy}>{busy ? "세어 보는 중…" : "미리 보기"}</button>
            : <button type="submit" className="fill-button" disabled={busy || preview.added === 0}>{busy ? "올리는 중…" : `${preview.added}명 올리기`}</button>}
        </div>
      </form>
    </section>
  )
}

// 겹친 줄(같은 자리에 다른 이름) — 5줄까지, 나머지는 '나머지 N건 보기' (F4-2: 다른 학년도의 명단을 올리면 거의 모든 줄이 겹친다)
const CONFLICTS_SHOWN = 5

function CsvConflicts({ conflicts }: { conflicts: CsvResult["conflicts"] }) {
  const [all, setAll] = useState(false)
  const list = useRef<HTMLUListElement>(null)
  // 펼치면 초점을 처음 드러난 줄로 — 누른 단추가 사라지며 초점이 떨어지지 않게 (케이스의 '이전 일지 보기'와 같은 규칙)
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
          <li key={one.line} tabIndex={-1}>{one.line}줄 {one.display_code} {one.name} — 그 자리에 이미 있는 학생: {one.existing_name} (넣지 않습니다)</li>
        ))}
      </ul>
      {!all && conflicts.length > CONFLICTS_SHOWN && (
        <button type="button" className="link-button" onClick={() => setAll(true)}>나머지 {conflicts.length - CONFLICTS_SHOWN}건 보기</button>
      )}
    </>
  )
}

export default StudentRegisterPage
