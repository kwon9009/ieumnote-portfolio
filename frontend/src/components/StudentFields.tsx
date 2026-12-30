import type { ReactNode } from "react"

import { ageOn, todayISO } from "../format"
import {
  AGENCY_KIND_LABEL,
  CONCERN_CHOICE_LABEL,
  CONSENT_CHOICE_LABEL,
  GUARDIAN_RELATIONS,
  STUDENT_STATUS_LABEL,
  concernChoice,
  type ConcernChoice,
  type ConsentChoice,
} from "../labels"
import type {
  Agency,
  AgencyKind,
  Guardian,
  StudentDetail,
  StudentIntake,
  StudentStatus,
} from "../types"

// 값은 모두 문자열로 다루고, 저장할 때 toStudentBody로 바꾼다
export type GuardianDraft = { relation: string; name: string; phone: string }
export type AgencyDraft = {
  kind: AgencyKind
  name: string
  contact: string
  phone: string
  referredOn: string
  note: string
}
export type StudentValues = {
  name: string
  schoolYear: string // 학생 정보 창에서만 고친다. 올려서 저장하면 앞 학년도의 자리는 학적 이력에 남는다
  grade: string
  classNo: string
  number: string
  birthDate: string
  gender: string // "" | "M" | "F"
  status: StudentStatus // 학생 정보 창에서만 고친다. 새로 등록하는 학생은 재학
  endedOn: string // 전출일, 졸업일. 재학이거나 모르면 빈 문자열
  concern: ConcernChoice // 서버의 두 칸(concern_group, suicide_risk)을 하나로 고른다
  consentBy: ConsentChoice // 확인 전이면 동의일 칸을 숨긴다
  consentAt: string
  recordingAt: string // 보호자의 녹음 동의일. 비어 있으면 음성 파일을 올릴 수 없다
  recordingNote: string
  phone: string
  guardians: GuardianDraft[]
  agencies: AgencyDraft[]
  memo: string
}

export const MAX_GUARDIANS = 5
export const MAX_AGENCIES = 20

export function guardianDraft(one?: Guardian): GuardianDraft {
  return { relation: one?.relation ?? "", name: one?.name ?? "", phone: one?.phone ?? "" }
}

export function agencyDraft(one?: Agency): AgencyDraft {
  return {
    kind: one?.kind ?? "wee_center",
    name: one?.name ?? "",
    contact: one?.contact ?? "",
    phone: one?.phone ?? "",
    referredOn: one?.referred_on ?? "",
    note: one?.note ?? "",
  }
}

export function emptyStudentValues(): StudentValues {
  return {
    name: "",
    schoolYear: "",
    grade: "",
    classNo: "",
    number: "",
    birthDate: "",
    gender: "",
    status: "enrolled",
    endedOn: "",
    concern: "none",
    consentBy: "none",
    consentAt: "",
    recordingAt: "",
    recordingNote: "",
    phone: "",
    guardians: [],
    agencies: [],
    memo: "",
  }
}

export function studentValues(student: StudentDetail): StudentValues {
  return {
    name: student.name,
    schoolYear: String(student.school_year),
    grade: String(student.grade),
    classNo: String(student.class_no),
    number: String(student.number),
    birthDate: student.birth_date ?? "",
    gender: student.gender ?? "",
    status: student.status,
    endedOn: student.ended_on ?? "",
    concern: concernChoice(student),
    consentBy: student.consent_by ?? "none",
    consentAt: student.consent_at ?? "",
    recordingAt: student.recording_consent_at ?? "",
    recordingNote: student.recording_consent_note ?? "",
    phone: student.phone ?? "",
    guardians: student.guardians.map((one) => guardianDraft(one)),
    agencies: student.agencies.map((one) => agencyDraft(one)),
    memo: student.memo ?? "",
  }
}

// 빈 줄은 저장하지 않는다
function keptGuardians(values: StudentValues): GuardianDraft[] {
  return values.guardians.filter(
    (one) => one.relation.trim() || one.name.trim() || one.phone.trim(),
  )
}

function keptAgencies(values: StudentValues): AgencyDraft[] {
  return values.agencies.filter(
    (one) =>
      one.name.trim() ||
      one.contact.trim() ||
      one.phone.trim() ||
      one.referredOn ||
      one.note.trim(),
  )
}

// 기관 이름이 없는 연계기관을 찾는다. 문제가 없으면 빈 문자열
export function checkStudentValues(values: StudentValues): string {
  return keptAgencies(values).some((one) => !one.name.trim())
    ? "연계기관의 기관명을 적어 주세요."
    : ""
}

// 등록(POST)과 수정(PATCH)에서 함께 쓴다. 관계를 비운 보호자는 '보호자'로 저장한다
export function toStudentBody(values: StudentValues): StudentIntake & {
  name: string
  grade: number
  class_no: number
  number: number
  birth_date: string | null
} {
  return {
    name: values.name.trim(),
    grade: Number(values.grade),
    class_no: Number(values.classNo),
    number: Number(values.number),
    birth_date: values.birthDate || null,
    gender: values.gender === "" ? null : (values.gender as "M" | "F"),
    memo: values.memo.trim(),
    // 자살위험은 우선관리군 안의 표시다
    concern_group:
      values.concern === "none" ? null : values.concern === "suicide" ? "priority" : values.concern,
    suicide_risk: values.concern === "suicide",
    consent_at: values.consentBy === "none" ? null : values.consentAt, // 둘 다 null이면 확인 전
    consent_by: values.consentBy === "none" ? null : values.consentBy,
    recording_consent_at: values.recordingAt || null,
    recording_consent_note: values.recordingNote.trim(),
    phone: values.phone.trim() || null,
    guardians: keptGuardians(values).map((one) => ({
      relation: one.relation.trim() || "보호자",
      name: one.name.trim() || null,
      phone: one.phone.trim() || null,
    })),
    agencies: keptAgencies(values).map((one) => ({
      kind: one.kind,
      name: one.name.trim(),
      contact: one.contact.trim() || null,
      phone: one.phone.trim() || null,
      referred_on: one.referredOn || null,
      note: one.note.trim() || null,
    })),
  }
}

// 학생 등록 화면과 학생 정보 창에서 함께 쓰는 입력 칸. 상태는 부모가 갖는다
function StudentFields({
  values,
  onChange,
  seatNote,
  withStatus = false,
  schoolYears,
}: {
  values: StudentValues
  onChange: (patch: Partial<StudentValues>) => void
  seatNote?: ReactNode // 같은 자리에 다른 학생이 있을 때의 안내(등록 화면)
  withStatus?: boolean // 학적 칸을 보여 줄지(학생 정보 창)
  schoolYears?: number[] // 고를 수 있는 학년도(학생 정보 창). 주지 않으면 학년도 칸이 없다
}) {
  const today = todayISO()
  // 만 14세 미만이면 보호자의 동의만 고를 수 있다(개인정보 보호법 제22조의2)
  const under14 = values.birthDate !== "" && ageOn(values.birthDate, today) < 14

  function chooseBirth(value: string) {
    // 14세 미만이 되면 '학생 본인'은 고를 수 없다
    onChange(
      value !== "" && ageOn(value, today) < 14 && values.consentBy === "student"
        ? { birthDate: value, consentBy: "guardian" }
        : { birthDate: value },
    )
  }

  function chooseConsent(value: ConsentChoice) {
    // 대부분 받은 날 바로 적으므로 오늘을 기본값으로 둔다
    onChange(
      value !== "none" && values.consentAt === ""
        ? { consentBy: value, consentAt: today }
        : { consentBy: value },
    )
  }

  function changeGuardian(index: number, patch: Partial<GuardianDraft>) {
    onChange({
      guardians: values.guardians.map((one, i) => (i === index ? { ...one, ...patch } : one)),
    })
  }

  function changeAgency(index: number, patch: Partial<AgencyDraft>) {
    onChange({
      agencies: values.agencies.map((one, i) => (i === index ? { ...one, ...patch } : one)),
    })
  }

  return (
    <>
      <fieldset className="form-section">
        <legend>기본 정보</legend>
        <div className="schedule-form-row">
          <label>
            이름
            <input
              name="name"
              value={values.name}
              onChange={(e) => onChange({ name: e.target.value })}
              maxLength={30}
              required
            />
          </label>
          {schoolYears && (
            <label>
              학년도
              <select
                name="school_year"
                value={values.schoolYear}
                onChange={(e) => onChange({ schoolYear: e.target.value })}
              >
                {schoolYears.map((year) => (
                  <option key={year} value={year}>
                    {year}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            학년
            <input
              name="grade"
              type="number"
              min={1}
              max={6}
              value={values.grade}
              onChange={(e) => onChange({ grade: e.target.value })}
              required
            />
          </label>
          <label>
            반
            <input
              name="class_no"
              type="number"
              min={1}
              max={50}
              value={values.classNo}
              onChange={(e) => onChange({ classNo: e.target.value })}
              required
            />
          </label>
          <label>
            번호
            <input
              name="number"
              type="number"
              min={1}
              max={99}
              value={values.number}
              onChange={(e) => onChange({ number: e.target.value })}
              required
            />
          </label>
          <label>
            생년월일 (선택)
            <input
              name="birth_date"
              type="date"
              min="1990-01-01"
              max={today}
              value={values.birthDate}
              onChange={(e) => chooseBirth(e.target.value)}
            />
          </label>
          <label>
            성별
            <select
              name="gender"
              value={values.gender}
              onChange={(e) => onChange({ gender: e.target.value })}
            >
              <option value="">없음</option>
              <option value="M">남</option>
              <option value="F">여</option>
            </select>
          </label>
          {withStatus && (
            <label>
              학적
              <select
                name="status"
                value={values.status}
                onChange={(e) => onChange({ status: e.target.value as StudentStatus })}
              >
                {(Object.keys(STUDENT_STATUS_LABEL) as StudentStatus[]).map((value) => (
                  <option key={value} value={value}>
                    {STUDENT_STATUS_LABEL[value]}
                  </option>
                ))}
              </select>
              {values.status !== "enrolled" && (
                <span className="field-hint">
                  저장하면 학생 목록의 '지난 학생'으로 옮겨지며 기록은 그대로 남습니다
                </span>
              )}
            </label>
          )}
          {withStatus && values.status !== "enrolled" && (
            <label>
              {STUDENT_STATUS_LABEL[values.status]}일 (선택)
              <input
                name="ended_on"
                type="date"
                min="2000-01-01"
                max={today}
                value={values.endedOn}
                onChange={(e) => onChange({ endedOn: e.target.value })}
              />
            </label>
          )}
        </div>
        {seatNote}
      </fieldset>

      <fieldset className="form-section">
        <legend>위기 정보</legend>
        <div className="schedule-form-row">
          <label>
            정서행동특성검사
            <select
              name="concern"
              value={values.concern}
              onChange={(e) => onChange({ concern: e.target.value as ConcernChoice })}
            >
              {(Object.keys(CONCERN_CHOICE_LABEL) as ConcernChoice[]).map((value) => (
                <option key={value} value={value}>
                  {CONCERN_CHOICE_LABEL[value]}
                </option>
              ))}
            </select>
          </label>
        </div>
      </fieldset>

      <fieldset className="form-section">
        <legend>동의</legend>
        <div className="schedule-form-row">
          <label>
            상담 동의
            <select
              name="consent_by"
              value={values.consentBy}
              onChange={(e) => chooseConsent(e.target.value as ConsentChoice)}
            >
              {(Object.keys(CONSENT_CHOICE_LABEL) as ConsentChoice[]).map((value) => (
                <option key={value} value={value} disabled={value === "student" && under14}>
                  {CONSENT_CHOICE_LABEL[value]}
                </option>
              ))}
            </select>
            {under14 && (
              <span className="field-hint">만 14세 미만은 보호자(법정대리인) 동의만</span>
            )}
          </label>
          {values.consentBy !== "none" && (
            <label>
              동의일
              <input
                name="consent_at"
                type="date"
                min="2000-01-01"
                max={today}
                value={values.consentAt}
                onChange={(e) => onChange({ consentAt: e.target.value })}
                required
              />
            </label>
          )}
          <label>
            녹음 동의 (보호자)
            <input
              name="recording_consent_at"
              type="date"
              min="2000-01-01"
              max={today}
              value={values.recordingAt}
              onChange={(e) => onChange({ recordingAt: e.target.value })}
            />
            <span className="field-hint">
              상담 녹음을 글로 옮기려면 보호자의 녹음 동의일이 있어야 합니다
            </span>
          </label>
          {values.recordingAt !== "" && (
            <label>
              녹음 동의 범위
              <input
                name="recording_consent_note"
                value={values.recordingNote}
                maxLength={200}
                placeholder="예: 수퍼비전용, 학년도 말까지 보관"
                onChange={(e) => onChange({ recordingNote: e.target.value })}
              />
            </label>
          )}
        </div>
      </fieldset>

      <fieldset className="contact-group">
        <legend>연락처</legend>
        <div className="schedule-form-row">
          <label className="contact-phone">
            학생 연락처
            <input
              name="phone"
              value={values.phone}
              onChange={(e) => onChange({ phone: e.target.value })}
              maxLength={30}
              placeholder="010-0000-0000"
              inputMode="tel"
            />
          </label>
        </div>
        <div className="contact-list">
          <div className="contact-list-head">
            <span>보호자</span>
            <button
              type="button"
              className="link-button"
              disabled={values.guardians.length >= MAX_GUARDIANS}
              onClick={() => onChange({ guardians: [...values.guardians, guardianDraft()] })}
            >
              보호자 추가
            </button>
          </div>
          {values.guardians.map((one, index) => (
            <div className="contact-row" key={index}>
              <label>
                관계
                <input
                  name={`guardian_relation_${index}`}
                  list="guardian-relations"
                  value={one.relation}
                  maxLength={10}
                  onChange={(e) => changeGuardian(index, { relation: e.target.value })}
                  placeholder="어머니"
                />
              </label>
              <label>
                이름 (선택)
                <input
                  name={`guardian_name_${index}`}
                  value={one.name}
                  maxLength={30}
                  onChange={(e) => changeGuardian(index, { name: e.target.value })}
                />
              </label>
              <label>
                연락처
                <input
                  name={`guardian_phone_${index}`}
                  value={one.phone}
                  maxLength={30}
                  inputMode="tel"
                  onChange={(e) => changeGuardian(index, { phone: e.target.value })}
                  placeholder="010-0000-0000"
                />
              </label>
              <button
                type="button"
                className="line-button contact-remove"
                aria-label={`보호자 ${index + 1} 삭제`}
                onClick={() =>
                  onChange({ guardians: values.guardians.filter((_, i) => i !== index) })
                }
              >
                삭제
              </button>
            </div>
          ))}
          <datalist id="guardian-relations">
            {GUARDIAN_RELATIONS.map((relation) => (
              <option key={relation} value={relation} />
            ))}
          </datalist>
        </div>
        <div className="contact-list">
          <div className="contact-list-head">
            <span>연계기관 이력</span>
            <button
              type="button"
              className="link-button"
              disabled={values.agencies.length >= MAX_AGENCIES}
              onClick={() => onChange({ agencies: [...values.agencies, agencyDraft()] })}
            >
              기관 추가
            </button>
          </div>
          {values.agencies.map((one, index) => (
            <div className="contact-row contact-row-agency" key={index}>
              <label>
                종류
                <select
                  name={`agency_kind_${index}`}
                  value={one.kind}
                  onChange={(e) => changeAgency(index, { kind: e.target.value as AgencyKind })}
                >
                  {(Object.keys(AGENCY_KIND_LABEL) as AgencyKind[]).map((kind) => (
                    <option key={kind} value={kind}>
                      {AGENCY_KIND_LABEL[kind]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                기관명
                <input
                  name={`agency_name_${index}`}
                  value={one.name}
                  maxLength={60}
                  onChange={(e) => changeAgency(index, { name: e.target.value })}
                />
              </label>
              <label>
                담당자 (선택)
                <input
                  name={`agency_contact_${index}`}
                  value={one.contact}
                  maxLength={30}
                  onChange={(e) => changeAgency(index, { contact: e.target.value })}
                />
              </label>
              <label>
                연락처 (선택)
                <input
                  name={`agency_phone_${index}`}
                  value={one.phone}
                  maxLength={30}
                  inputMode="tel"
                  onChange={(e) => changeAgency(index, { phone: e.target.value })}
                />
              </label>
              <label>
                의뢰일 (선택)
                <input
                  name={`agency_referred_${index}`}
                  type="date"
                  max={today}
                  value={one.referredOn}
                  onChange={(e) => changeAgency(index, { referredOn: e.target.value })}
                />
              </label>
              <label className="contact-note">
                메모 (선택)
                <input
                  name={`agency_note_${index}`}
                  value={one.note}
                  maxLength={200}
                  onChange={(e) => changeAgency(index, { note: e.target.value })}
                />
              </label>
              <button
                type="button"
                className="line-button contact-remove"
                aria-label={`연계기관 ${index + 1} 삭제`}
                onClick={() =>
                  onChange({ agencies: values.agencies.filter((_, i) => i !== index) })
                }
              >
                삭제
              </button>
            </div>
          ))}
        </div>
      </fieldset>

      <fieldset className="form-section student-memo">
        <legend>메모</legend>
        <textarea
          name="memo"
          aria-label="메모"
          value={values.memo}
          rows={2}
          maxLength={1000}
          onChange={(e) => onChange({ memo: e.target.value })}
          placeholder="예: 보호자 연락은 저녁 6시 이후"
        />
      </fieldset>
    </>
  )
}

export default StudentFields
