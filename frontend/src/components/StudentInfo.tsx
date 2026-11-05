import { useEffect, useState, type SubmitEvent } from "react"
import { confirmLeave, useDraft } from "../draft"

import { ApiError, getStudent, updateStudent } from "../api"
import { ageOn, todayISO } from "../format"
import { AGENCY_KIND_LABEL, CONCERN_CHOICE_LABEL, CONSENT_CHOICE_LABEL, GUARDIAN_RELATIONS, concernChoice, type ConcernChoice, type ConsentChoice } from "../labels"
import type { Agency, AgencyKind, Guardian, StudentDetail } from "../types"

// 연락처 묶음의 입력 상태 — 칸은 전부 글자(비우면 서버로 null). 저장할 때 모두 빈 줄은 버린다
type GuardianDraft = { relation: string; name: string; phone: string }
type AgencyDraft = { kind: AgencyKind; name: string; contact: string; phone: string; referredOn: string; note: string }
const MAX_GUARDIANS = 5
const MAX_AGENCIES = 20

function guardianDraft(one?: Guardian): GuardianDraft {
  return { relation: one?.relation ?? "", name: one?.name ?? "", phone: one?.phone ?? "" }
}

function agencyDraft(one?: Agency): AgencyDraft {
  return { kind: one?.kind ?? "wee_center", name: one?.name ?? "", contact: one?.contact ?? "", phone: one?.phone ?? "", referredOn: one?.referred_on ?? "", note: one?.note ?? "" }
}

// 학생 정보 칸 (4-9-d): 이름 · 학년 · 반 · 번호 · 생년월일 · 정서행동특성검사 관심군 · 상담 동의(P5-6) · 연락처 묶음(F9-a2-②, 결정 54)을 한 칸에서 고친다 — 이름 오타 · 반 이동 · 1년에 한 번 오는 관심군 명단.
// 연락처 묶음: 학생 연락처 · 보호자(관계 · 이름 · 연락처, 여러 명) · 연계기관 이력(종류 · 기관명 · 담당자 · 연락처 · 의뢰일 · 메모) — 상담확인서 · 의뢰서 · 위기 명단 · 정행특 대장(F9-b)이 여기서 나온다. 서버엔 전부 암호 칸
// 케이스 · 학생 머리의 '학생 정보'를 누르면 열린다. 저장은 고치기 주소(PATCH) 하나 — 자리를 옮길 때 그 자리에 누가 있으면 서버의 409 문구가 그대로.
// 관심군을 머리의 고르기로 두지 않는 이유: 위험도(이 케이스를 보는 상담사의 판단) 옆에 나란히 서면 같은 것의 두 버전처럼 읽힌다 (사용자 피드백 2026-10-26)
function StudentInfo({ studentId, titleId, onSaved, onClose }: {
  studentId: number
  titleId?: string // 창 제목의 id (결정 69 — 창으로 연다)
  onSaved: (saved: StudentDetail) => void // 서버가 돌려준 학생 — 부모가 머리의 이름 · 코드 · 관심군을 바꾼다
  onClose: () => void
}) {
  const [loaded, setLoaded] = useState<StudentDetail | null>(null) // 서버에서 읽어 온 학생. null = 아직
  const [name, setName] = useState("")
  const [grade, setGrade] = useState("")
  const [classNo, setClassNo] = useState("")
  const [number, setNumber] = useState("")
  const [birthDate, setBirthDate] = useState("")
  const [gender, setGender] = useState("") // 성별 (결정 65) — "" = 비움
  const [memo, setMemo] = useState("")
  const [touched, setTouched] = useState(false) // 칸을 하나라도 바꿨는가 — 닫을 때 묻는다 (결정 69)
  useDraft(touched)
  const [concern, setConcern] = useState<ConcernChoice>("none")
  const [consentBy, setConsentBy] = useState<ConsentChoice>("none") // 상담 동의자 — 확인 전이면 동의일 칸을 숨긴다
  const [consentAt, setConsentAt] = useState("")
  const [recordingAt, setRecordingAt] = useState("") // 보호자 녹음 동의일 (F12) — 비면 '확인 전', 축어록 음성을 올릴 수 없다
  const [recordingNote, setRecordingNote] = useState("")
  const [phone, setPhone] = useState("") // 연락처 묶음 (F9-a2-②)
  const [guardians, setGuardians] = useState<GuardianDraft[]>([])
  const [agencies, setAgencies] = useState<AgencyDraft[]>([])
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
        setGender(student.gender ?? "")
        setMemo(student.memo ?? "")
        setConcern(concernChoice(student))
        setConsentBy(student.consent_by ?? "none")
        setConsentAt(student.consent_at ?? "")
        setRecordingAt(student.recording_consent_at ?? "")
        setRecordingNote(student.recording_consent_note ?? "")
        setPhone(student.phone ?? "")
        setGuardians(student.guardians.map((one) => guardianDraft(one)))
        setAgencies(student.agencies.map((one) => agencyDraft(one)))
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId])

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    // 연락처 묶음: 모두 빈 줄은 버리고, 관계 없이 연락처만 적은 보호자는 '보호자'로. 기관명 없는 연계기관은 저장 전에 말한다(서버도 422)
    const keptGuardians = guardians.filter((one) => one.relation.trim() || one.name.trim() || one.phone.trim())
      .map((one) => ({ relation: one.relation.trim() || "보호자", name: one.name.trim() || null, phone: one.phone.trim() || null }))
    const keptAgencies = agencies.filter((one) => one.name.trim() || one.contact.trim() || one.phone.trim() || one.referredOn || one.note.trim())
    if (keptAgencies.some((one) => !one.name.trim())) {
      setError("연계기관의 기관명을 적어 주세요.")
      return
    }
    setSaving(true)
    try {
      const saved = await updateStudent(studentId, {
        name: name.trim(),
        grade: Number(grade),
        class_no: Number(classNo),
        number: Number(number),
        birth_date: birthDate || null,
        gender: gender === "" ? null : (gender as "M" | "F"),
        memo: memo.trim(),
        concern_group: concern === "none" ? null : concern === "suicide" ? "priority" : concern, // 자살위험은 우선관리군 안의 표시
        suicide_risk: concern === "suicide",
        consent_at: consentBy === "none" ? null : consentAt, // 둘 다 null = 확인 전. 만 14세 미만의 '학생 본인'은 서버가 422로 — 문구가 아래에
        consent_by: consentBy === "none" ? null : consentBy,
        recording_consent_at: recordingAt || null, // 녹음 동의 (F12, 가이드 p.18 — 보호자)
        recording_consent_note: recordingNote.trim(),
        phone: phone.trim() || null,
        guardians: keptGuardians,
        agencies: keptAgencies.map((one) => ({ kind: one.kind, name: one.name.trim(), contact: one.contact.trim() || null, phone: one.phone.trim() || null,
                                               referred_on: one.referredOn || null, note: one.note.trim() || null })),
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

  function changeGuardian(index: number, patch: Partial<GuardianDraft>) {
    setGuardians((current) => current.map((one, i) => (i === index ? { ...one, ...patch } : one)))
  }

  function changeAgency(index: number, patch: Partial<AgencyDraft>) {
    setAgencies((current) => current.map((one, i) => (i === index ? { ...one, ...patch } : one)))
  }

  if (loaded === null) {
    return error ? <p className="form-error">{error}</p> : <p className="muted">불러오는 중…</p>
  }

  return (
    <form className="note-form student-info" onSubmit={handleSubmit} onChange={() => setTouched(true)}>
      <h3 id={titleId}>학생 정보</h3>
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
          성별
          <select name="gender" value={gender} onChange={(e) => setGender(e.target.value)}>
            <option value="">없음</option>
            <option value="M">남</option>
            <option value="F">여</option>
          </select>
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
          {under14 && <span className="field-hint">만 14세 미만은 보호자(법정대리인) 동의만</span>}
        </label>
        {consentBy !== "none" && (
          <label>
            동의일
            <input name="consent_at" type="date" min="2000-01-01" max={todayISO()} value={consentAt} onChange={(e) => setConsentAt(e.target.value)} required />
          </label>
        )}
        <label>
          녹음 동의 (보호자)
          <input name="recording_consent_at" type="date" min="2000-01-01" max={todayISO()} value={recordingAt} onChange={(e) => setRecordingAt(e.target.value)} />
          <span className="field-hint">상담 녹음을 글로 옮기려면 보호자의 녹음 동의일이 있어야 합니다</span>
        </label>
        {recordingAt !== "" && (
          <label>
            녹음 동의 범위
            <input name="recording_consent_note" value={recordingNote} maxLength={200} placeholder="예: 수퍼비전용, 학년도 말까지 보관" onChange={(e) => setRecordingNote(e.target.value)} />
          </label>
        )}
      </div>
      <label className="student-memo">
        메모
        <textarea name="memo" value={memo} rows={2} maxLength={1000} onChange={(e) => setMemo(e.target.value)} placeholder="예: 보호자 연락은 저녁 6시 이후" />
      </label>
      {/* 연락처 묶음 (F9-a2-②, 결정 54): 학생 연락처 · 보호자 여러 명 · 연계기관 이력 — 줄을 더하고 빼며 적는다. 비운 줄은 저장하지 않는다 */}
      <fieldset className="contact-group">
        <legend>연락처</legend>
        <div className="schedule-form-row">
          <label className="contact-phone">
            학생 연락처
            <input name="phone" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={30} placeholder="010-0000-0000" inputMode="tel" />
          </label>
        </div>
        <div className="contact-list">
          <div className="contact-list-head">
            <span>보호자{guardians.length > 0 && ` ${guardians.length}명`}</span>
            <button type="button" className="link-button" disabled={guardians.length >= MAX_GUARDIANS} onClick={() => setGuardians([...guardians, guardianDraft()])}>보호자 추가</button>
          </div>
          {guardians.map((one, index) => (
            <div className="contact-row" key={index}>
              <label>
                관계
                <input name={`guardian_relation_${index}`} list="guardian-relations" value={one.relation} maxLength={10} onChange={(e) => changeGuardian(index, { relation: e.target.value })} placeholder="어머니" />
              </label>
              <label>
                이름 (선택)
                <input name={`guardian_name_${index}`} value={one.name} maxLength={30} onChange={(e) => changeGuardian(index, { name: e.target.value })} />
              </label>
              <label>
                연락처
                <input name={`guardian_phone_${index}`} value={one.phone} maxLength={30} inputMode="tel" onChange={(e) => changeGuardian(index, { phone: e.target.value })} placeholder="010-0000-0000" />
              </label>
              <button type="button" className="line-button contact-remove" aria-label={`보호자 ${index + 1} 삭제`} onClick={() => setGuardians(guardians.filter((_, i) => i !== index))}>삭제</button>
            </div>
          ))}
          <datalist id="guardian-relations">
            {GUARDIAN_RELATIONS.map((relation) => <option key={relation} value={relation} />)}
          </datalist>
        </div>
        <div className="contact-list">
          <div className="contact-list-head">
            <span>연계기관 이력{agencies.length > 0 && ` ${agencies.length}건`}</span>
            <button type="button" className="link-button" disabled={agencies.length >= MAX_AGENCIES} onClick={() => setAgencies([...agencies, agencyDraft()])}>기관 추가</button>
          </div>
          {agencies.map((one, index) => (
            <div className="contact-row contact-row-agency" key={index}>
              <label>
                종류
                <select name={`agency_kind_${index}`} value={one.kind} onChange={(e) => changeAgency(index, { kind: e.target.value as AgencyKind })}>
                  {(Object.keys(AGENCY_KIND_LABEL) as AgencyKind[]).map((kind) => <option key={kind} value={kind}>{AGENCY_KIND_LABEL[kind]}</option>)}
                </select>
              </label>
              <label>
                기관명
                <input name={`agency_name_${index}`} value={one.name} maxLength={60} onChange={(e) => changeAgency(index, { name: e.target.value })} />
              </label>
              <label>
                담당자 (선택)
                <input name={`agency_contact_${index}`} value={one.contact} maxLength={30} onChange={(e) => changeAgency(index, { contact: e.target.value })} />
              </label>
              <label>
                연락처 (선택)
                <input name={`agency_phone_${index}`} value={one.phone} maxLength={30} inputMode="tel" onChange={(e) => changeAgency(index, { phone: e.target.value })} />
              </label>
              <label>
                의뢰일 (선택)
                <input name={`agency_referred_${index}`} type="date" max={todayISO()} value={one.referredOn} onChange={(e) => changeAgency(index, { referredOn: e.target.value })} />
              </label>
              <label className="contact-note">
                메모 (선택)
                <input name={`agency_note_${index}`} value={one.note} maxLength={200} onChange={(e) => changeAgency(index, { note: e.target.value })} />
              </label>
              <button type="button" className="line-button contact-remove" aria-label={`연계기관 ${index + 1} 삭제`} onClick={() => setAgencies(agencies.filter((_, i) => i !== index))}>삭제</button>
            </div>
          ))}
        </div>
      </fieldset>
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        <button type="submit" className="fill-button" disabled={saving}>{saving ? "저장 중…" : "저장"}</button>
        <button type="button" className="line-button" onClick={() => { if (confirmLeave()) onClose() }} disabled={saving}>취소</button>
      </div>
    </form>
  )
}

export default StudentInfo
