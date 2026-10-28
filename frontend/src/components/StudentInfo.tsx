import { useEffect, useState, type SubmitEvent } from "react"

import { ApiError, getStudent, updateStudent } from "../api"
import { ageOn, todayISO } from "../format"
import { CONCERN_CHOICE_LABEL, CONSENT_CHOICE_LABEL, concernChoice, type ConcernChoice, type ConsentChoice } from "../labels"
import type { StudentDetail } from "../types"

// 학생 정보 칸 (4-9-d): 이름 · 학년 · 반 · 번호 · 생년월일 · 정서행동특성검사 관심군 · 상담 동의(P5-6)를 한 칸에서 고친다 — 이름 오타 · 반 이동 · 1년에 한 번 오는 관심군 명단.
// 케이스 · 학생 머리의 '학생 정보'를 누르면 열린다. 저장은 고치기 주소(PATCH) 하나 — 자리를 옮길 때 그 자리에 누가 있으면 서버의 409 문구가 그대로.
// 관심군을 머리의 고르기로 두지 않는 이유: 위험도(이 케이스를 보는 상담사의 판단) 옆에 나란히 서면 같은 것의 두 버전처럼 읽힌다 (사용자 피드백 2026-10-26)
function StudentInfo({ studentId, onSaved, onClose }: {
  studentId: number
  onSaved: (saved: StudentDetail) => void // 서버가 돌려준 학생 — 부모가 머리의 이름 · 코드 · 관심군을 바꾼다
  onClose: () => void
}) {
  const [loaded, setLoaded] = useState<StudentDetail | null>(null) // 서버에서 읽어 온 학생. null = 아직
  const [name, setName] = useState("")
  const [grade, setGrade] = useState("")
  const [classNo, setClassNo] = useState("")
  const [number, setNumber] = useState("")
  const [birthDate, setBirthDate] = useState("")
  const [concern, setConcern] = useState<ConcernChoice>("none")
  const [consentBy, setConsentBy] = useState<ConsentChoice>("none") // 상담 동의자 — 확인 전이면 동의일 칸을 숨긴다
  const [consentAt, setConsentAt] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    async function load() {
      try {
        const student = await getStudent(studentId)
        setLoaded(student)
        setName(student.name)
        setGrade(String(student.grade))
        setClassNo(String(student.class_no))
        setNumber(String(student.number))
        setBirthDate(student.birth_date ?? "")
        setConcern(concernChoice(student))
        setConsentBy(student.consent_by ?? "none")
        setConsentAt(student.consent_at ?? "")
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSaving(true)
    try {
      const saved = await updateStudent(studentId, {
        name: name.trim(),
        grade: Number(grade),
        class_no: Number(classNo),
        number: Number(number),
        birth_date: birthDate || null,
        concern_group: concern === "none" ? null : concern === "suicide" ? "priority" : concern, // 자살위험은 우선관리군 안의 표시
        suicide_risk: concern === "suicide",
        consent_at: consentBy === "none" ? null : consentAt, // 둘 다 null = 확인 전. 만 14세 미만의 '학생 본인'은 서버가 422로 — 문구가 아래에
        consent_by: consentBy === "none" ? null : consentBy,
      })
      onSaved(saved)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  function chooseConsent(value: ConsentChoice) {
    setConsentBy(value)
    if (value !== "none" && consentAt === "") {
      setConsentAt(todayISO()) // 보통 받은 날 적는다
    }
  }

  const under14 = birthDate !== "" && ageOn(birthDate, todayISO()) < 14 // 오늘 만 14세 미만 — 보호자(법정대리인) 동의만(법 제22조의2, 서버도 같은 규칙). 저장해 보기 전에 칸이 먼저 말한다

  function chooseBirth(value: string) {
    setBirthDate(value)
    if (value !== "" && ageOn(value, todayISO()) < 14 && consentBy === "student") {
      setConsentBy("guardian") // 생년월일을 고쳐 14세 미만이 되면 '학생 본인'은 고를 수 없다
    }
  }

  if (loaded === null) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  return (
    <form className="note-form student-info" onSubmit={handleSubmit}>
      <h3>학생 정보</h3>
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
          <input name="birth_date" type="date" min="1990-01-01" max={todayISO()} value={birthDate} onChange={(e) => chooseBirth(e.target.value)} />
        </label>
        <label>
          정서행동특성검사
          <select name="concern" value={concern} onChange={(e) => setConcern(e.target.value as ConcernChoice)}>
            {(Object.keys(CONCERN_CHOICE_LABEL) as ConcernChoice[]).map((value) => (
              <option key={value} value={value}>{CONCERN_CHOICE_LABEL[value]}</option>
            ))}
          </select>
        </label>
        <label>
          상담 동의
          <select name="consent_by" value={consentBy} onChange={(e) => chooseConsent(e.target.value as ConsentChoice)}>
            {(Object.keys(CONSENT_CHOICE_LABEL) as ConsentChoice[]).map((value) => (
              <option key={value} value={value} disabled={value === "student" && under14}>{CONSENT_CHOICE_LABEL[value]}</option>
            ))}
          </select>
          {under14 && <span className="field-hint">만 14세 미만 — 보호자(법정대리인) 동의</span>}
        </label>
        {consentBy !== "none" && (
          <label>
            동의일
            <input name="consent_at" type="date" min="2000-01-01" max={todayISO()} value={consentAt} onChange={(e) => setConsentAt(e.target.value)} required />
          </label>
        )}
      </div>
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
        <button type="button" className="line-button" onClick={onClose} disabled={saving}>취소</button>
      </div>
    </form>
  )
}

export default StudentInfo
