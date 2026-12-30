import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { Link, useNavigate, useParams } from "react-router"

import {
  ApiError,
  createRegistry,
  deleteRegistry,
  downloadAssessmentTemplate,
  getRegistryItem,
  importAssessmentFile,
  updateRegistry,
} from "../api"
import { useDraft } from "../draft"
import {
  LICENSE_BASIS_HINT,
  LICENSE_BASIS_LABEL,
  LICENSE_SOURCE_LABEL,
  REGISTRY_STATUS_LABEL,
} from "../labels"
import type {
  LicenseSource,
  RegistryBand,
  RegistryIn,
  RegistryItemIn,
  RegistryOption,
  RegistryOut,
  RegistryStatus,
} from "../types"

const MAX_OPTIONS = 10
const MAX_ITEMS = 100
const MAX_BANDS = 12
const CONFIRM_TEXT =
  "이 검사는 우리 학교에서 만든 설문이거나, 사용 조건을 확인한 공개 척도이거나, 저자나 출판사의 서면 허락을 받은 척도입니다. 문항의 저작권 책임은 등록자에게 있습니다."
const PUBLISHER_NOTE =
  "출판사에서 판매하는 검사(MMPI, TCI 등)는 문항을 전산 등록할 수 없습니다. 그런 검사의 결과는 학생 화면의 검사 이력에서 '외부 검사 결과 기록'으로 적습니다."
const SOURCES: LicenseSource[] = ["own", "public", "permitted"]

const EMPTY_OPTIONS: RegistryOption[] = [
  { value: 0, label: "" },
  { value: 1, label: "" },
  { value: 2, label: "" },
  { value: 3, label: "" },
]

function scoreRange(scale: RegistryOption[], itemCount: number): [number, number] {
  if (scale.length === 0 || itemCount === 0) return [0, 0]
  const values = scale.map((option) => option.value)
  return [itemCount * Math.min(...values), itemCount * Math.max(...values)]
}

// 구간의 시작을 앞 구간의 끝 + 1로 맞춘다. 서버도 같은 규칙으로 검사한다
function chained(bands: RegistryBand[], lowest: number): RegistryBand[] {
  let next = lowest
  return bands.map((band) => {
    const min = next
    next = band.max + 1
    return { ...band, min }
  })
}

// 검사를 등록하고 고치는 화면. 초안은 비어 있어도 저장되고, 등록하면 개인 검사의 목록에 나온다
// 실시 기록이 있으면 이미 나온 결과가 달라지지 않도록 문항, 보기, 채점을 잠근다
// 서버가 등록을 거절한 이유는 그 칸 아래에 보여 준다(ApiError.fields)
function AssessmentEditPage() {
  const { assessmentId } = useParams()
  const navigate = useNavigate()
  const isNew = assessmentId === undefined
  const [detail, setDetail] = useState<RegistryOut | null>(null) // 새 검사면 null
  const [name, setName] = useState("")
  const [fullName, setFullName] = useState("")
  const [topic, setTopic] = useState("")
  const [target, setTarget] = useState("")
  const [minutes, setMinutes] = useState("")
  const [instruction, setInstruction] = useState("")
  const [scale, setScale] = useState<RegistryOption[]>(EMPTY_OPTIONS)
  const [items, setItems] = useState<RegistryItemIn[]>([])
  const [bands, setBands] = useState<RegistryBand[]>([])
  const [cutoff, setCutoff] = useState("")
  const [cutoffNote, setCutoffNote] = useState("")
  const [missingMethod, setMissingMethod] = useState<"none" | "prorate">("none")
  const [maxMissing, setMaxMissing] = useState("1")
  const [missingSource, setMissingSource] = useState("")
  const [source, setSource] = useState<LicenseSource | null>(null)
  const [basis, setBasis] = useState("")
  const [confirmed, setConfirmed] = useState(false)
  const [visibility, setVisibility] = useState<"private" | "shared">("private")
  const [loading, setLoading] = useState(!isNew)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState("")
  const [error, setError] = useState("")
  const [problems, setProblems] = useState<Record<string, string>>({}) // 칸 이름별로 등록을 거절한 이유
  const [rejected, setRejected] = useState(0) // 거절될 때마다 1씩 늘려 첫 문구로 스크롤한다
  const [importNote, setImportNote] = useState("")
  const formRef = useRef<HTMLFormElement>(null)
  useDraft(dirty)

  const locked = detail?.locked ?? false
  const readOnly = detail !== null && !detail.mine
  const status: RegistryStatus = detail?.status ?? "draft"
  const [lowest, highest] = scoreRange(scale, items.length)
  const shownBands = chained(bands, lowest)

  function fill(one: RegistryOut) {
    setDetail(one)
    setName(one.name)
    setFullName(one.full_name ?? "")
    setTopic(one.topic ?? "")
    setTarget(one.target ?? "")
    setMinutes(one.minutes === null ? "" : String(one.minutes))
    setInstruction(one.instruction)
    setScale(one.scale)
    setItems(one.items.map(({ text, reverse, crisis_min }) => ({ text, reverse, crisis_min })))
    setBands(one.bands)
    setCutoff(one.cutoff === null ? "" : String(one.cutoff))
    setCutoffNote(one.cutoff_note ?? "")
    setMissingMethod(one.missing.method)
    setMaxMissing(one.missing.max_missing === null ? "1" : String(one.missing.max_missing))
    setMissingSource(one.missing.source)
    setSource(one.license.source)
    setBasis(one.license.basis)
    setConfirmed(one.license.confirmed)
    setVisibility(one.visibility === "shared" ? "shared" : "private")
    setDirty(false)
  }

  useEffect(() => {
    if (isNew) {
      return
    }
    let stale = false
    getRegistryItem(assessmentId)
      .then((one) => {
        if (!stale) {
          fill(one)
          setLoading(false)
        }
      })
      .catch((err) => {
        if (!stale) {
          setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
          setLoading(false)
        }
      })
    return () => {
      stale = true
    }
  }, [assessmentId, isNew])

  // 고친 칸의 거절 문구는 지운다
  function touch(field?: string) {
    setDirty(true)
    setSaved("")
    if (field !== undefined && problems[field] !== undefined) {
      setProblems(Object.fromEntries(Object.entries(problems).filter(([key]) => key !== field)))
    }
  }

  // 버튼이 맨 아래에 있어 위쪽 칸의 문구가 보이지 않을 수 있다
  useEffect(() => {
    const first = formRef.current?.querySelector(".field-error")
    if (first !== null && first !== undefined) {
      first.scrollIntoView({ block: "center" })
    }
  }, [rejected])

  function problem(field: string) {
    return problems[field] !== undefined ? (
      <span className="field-error" role="alert" data-field={field}>
        {problems[field]}
      </span>
    ) : null
  }

  function body(nextStatus: RegistryStatus): RegistryIn {
    return {
      name,
      full_name: fullName || null,
      topic: topic || null,
      target: target || null,
      minutes: minutes === "" ? null : Number(minutes),
      instruction,
      scale,
      items,
      bands: shownBands,
      cutoff: cutoff === "" ? null : Number(cutoff),
      cutoff_note: cutoffNote || null,
      missing: {
        method: missingMethod,
        max_missing: missingMethod === "prorate" ? Number(maxMissing) : null,
        source: missingMethod === "prorate" ? missingSource : "",
      },
      license: { source, basis, confirmed },
      visibility,
      status: nextStatus,
    }
  }

  async function save(nextStatus: RegistryStatus) {
    if (busy) {
      return
    }
    setBusy(true)
    setError("")
    setSaved("")
    setProblems({})
    try {
      const result =
        detail === null
          ? await createRegistry(body(nextStatus))
          : await updateRegistry(detail.id, body(nextStatus))
      fill(result)
      setSaved(
        nextStatus === "active"
          ? status === "active"
            ? "저장했습니다."
            : "등록했습니다. 개인 검사의 검사 목록에 보입니다."
          : nextStatus === "retired"
            ? "사용 중지했습니다."
            : "초안을 저장했습니다.",
      )
      if (detail === null) {
        navigate(`/assessments/${result.id}`, { replace: true })
      }
    } catch (err) {
      if (err instanceof ApiError && err.fields !== undefined) {
        const { definition, ...byField } = err.fields
        setProblems(byField)
        setRejected(rejected + 1)
        setError(definition ?? "")
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    } finally {
      setBusy(false)
    }
  }

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    save(status === "retired" ? "retired" : status)
  }

  async function remove() {
    if (detail === null || busy || !window.confirm("이 초안을 삭제할까요?")) {
      return
    }
    setBusy(true)
    try {
      await deleteRegistry(detail.id)
      setDirty(false)
      navigate("/assessments", { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setBusy(false)
    }
  }

  // 파일에 값이 있는 칸만 바꾼다. 저장은 따로 한다
  async function importFile(file: File | null) {
    if (file === null) {
      return
    }
    setError("")
    setImportNote("")
    try {
      const got = await importAssessmentFile(file)
      if (got.name) setName(got.name)
      if (got.full_name) setFullName(got.full_name)
      if (got.topic) setTopic(got.topic)
      if (got.target) setTarget(got.target)
      if (got.minutes !== null) setMinutes(String(got.minutes))
      if (got.instruction) setInstruction(got.instruction)
      if (got.scale.length > 0) setScale(got.scale)
      setItems(got.items)
      setImportNote(`${got.notes.join(", ")}. 양식에 채웠습니다. 확인한 뒤 저장하세요.`)
      touch()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    }
  }

  function changeOption(index: number, patch: Partial<RegistryOption>) {
    setScale(scale.map((option, i) => (i === index ? { ...option, ...patch } : option)))
    touch("scale")
  }

  function changeItem(index: number, patch: Partial<RegistryItemIn>) {
    setItems(items.map((item, i) => (i === index ? { ...item, ...patch } : item)))
    touch("items")
  }

  function changeBand(index: number, patch: Partial<RegistryBand>) {
    setBands(bands.map((band, i) => (i === index ? { ...band, ...patch } : band)))
    touch("bands")
  }

  const frozen = locked || readOnly // 문항, 보기, 채점을 바꿀 수 없는 상태
  const values = scale.map((option) => option.value)

  if (loading) {
    return (
      <section className="registry">
        <p className="muted">불러오는 중…</p>
      </section>
    )
  }

  return (
    <section className="registry">
      <div className="exports-head">
        <h2>{isNew ? "검사 등록" : detail?.name || "검사"}</h2>
        {detail !== null && (
          <span className="registry-status" data-status={status}>
            {REGISTRY_STATUS_LABEL[status]}
          </span>
        )}
        <Link to="/assessments" className="registry-back">
          검사 관리
        </Link>
      </div>
      {readOnly && detail !== null && (
        <p className="muted registry-notice">
          {detail.owner_name} 선생님이 등록한 검사입니다. 등록한 상담사만 수정할 수 있습니다.
        </p>
      )}
      {locked && !readOnly && detail !== null && (
        <p className="muted registry-notice">
          실시 기록이 {detail.run_count}건 있어 문항, 보기, 채점은 수정할 수 없습니다. 수정하려면
          사용 중지하고 새 검사로 등록하세요.
        </p>
      )}

      <form className="registry-form" onSubmit={onSubmit} ref={formRef}>
        <fieldset className="registry-block" disabled={readOnly}>
          <legend>기본 정보</legend>
          <div className="settings-fields">
            <label>
              검사명
              <input
                className="registry-name"
                value={name}
                maxLength={100}
                required
                aria-invalid={problems.name !== undefined || undefined}
                onChange={(e) => {
                  setName(e.target.value)
                  touch("name")
                }}
              />
              {problem("name")}
            </label>
            <label>
              긴 이름
              <input
                value={fullName}
                maxLength={200}
                onChange={(e) => {
                  setFullName(e.target.value)
                  touch()
                }}
              />
            </label>
            <label>
              측정 영역
              <input
                className="registry-topic"
                value={topic}
                maxLength={40}
                placeholder="예: 학교 적응"
                onChange={(e) => {
                  setTopic(e.target.value)
                  touch()
                }}
              />
            </label>
            <label>
              대상
              <input
                value={target}
                maxLength={40}
                placeholder="예: 중학생"
                onChange={(e) => {
                  setTarget(e.target.value)
                  touch()
                }}
              />
            </label>
            <label>
              대략 시간(분)
              <input
                type="number"
                min={1}
                max={180}
                value={minutes}
                onChange={(e) => {
                  setMinutes(e.target.value)
                  touch()
                }}
              />
            </label>
          </div>
          <label className="registry-wide">
            안내문
            <textarea
              className="registry-instruction"
              value={instruction}
              rows={2}
              maxLength={300}
              placeholder="예: 지난 2주 동안 얼마나 자주 그랬는지 고르세요."
              aria-invalid={problems.instruction !== undefined || undefined}
              onChange={(e) => {
                setInstruction(e.target.value)
                touch("instruction")
              }}
            />
            {problem("instruction")}
          </label>
        </fieldset>

        {!frozen && (
          <fieldset className="registry-block registry-import">
            <legend>엑셀에서 채우기</legend>
            <div className="registry-import-row">
              <button
                type="button"
                className="line-button"
                onClick={() =>
                  downloadAssessmentTemplate().catch((err) =>
                    setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."),
                  )
                }
              >
                양식 다운로드
              </button>
              <input
                type="file"
                accept=".xlsx"
                aria-label="채운 엑셀 파일"
                onClick={(e) => {
                  e.currentTarget.value = ""
                }}
                onChange={(e) => importFile(e.target.files?.[0] ?? null)}
              />
            </div>
            {importNote && (
              <p className="muted" role="status">
                {importNote}
              </p>
            )}
          </fieldset>
        )}

        <fieldset className="registry-block" disabled={frozen}>
          <legend>보기</legend>
          <div className="registry-options">
            {scale.map((option, index) => (
              <div key={index} className="registry-option">
                <input
                  type="number"
                  className="registry-option-value"
                  aria-label={`보기 ${index + 1} 값`}
                  value={option.value}
                  min={-100}
                  max={100}
                  onChange={(e) => changeOption(index, { value: Number(e.target.value) })}
                />
                <input
                  className="registry-option-label"
                  aria-label={`보기 ${index + 1} 이름`}
                  value={option.label}
                  maxLength={40}
                  placeholder="예: 전혀 아니다"
                  onChange={(e) => changeOption(index, { label: e.target.value })}
                />
                <button
                  type="button"
                  className="link-button"
                  disabled={scale.length <= 1}
                  onClick={() => {
                    setScale(scale.filter((_, i) => i !== index))
                    touch("scale")
                  }}
                >
                  삭제
                </button>
              </div>
            ))}
            <button
              type="button"
              className="line-button"
              disabled={scale.length >= MAX_OPTIONS}
              onClick={() => {
                setScale([
                  ...scale,
                  { value: (values.length ? Math.max(...values) : -1) + 1, label: "" },
                ])
                touch("scale")
              }}
            >
              보기 추가
            </button>
            {problem("scale")}
          </div>
        </fieldset>

        <fieldset className="registry-block" disabled={frozen}>
          <legend>문항</legend>
          {items.length > 0 && (
            <table className="form-table registry-items">
              <thead>
                <tr>
                  <th>번호</th>
                  <th>문항</th>
                  <th>역채점</th>
                  <th>위기 문항</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {items.map((item, index) => (
                  <tr key={index}>
                    <td className="num">{index + 1}</td>
                    <td>
                      <input
                        className="registry-item-text"
                        aria-label={`${index + 1}번 문항`}
                        value={item.text}
                        maxLength={300}
                        onChange={(e) => changeItem(index, { text: e.target.value })}
                      />
                    </td>
                    <td className="registry-center">
                      <label className="check-cell">
                        <input
                          type="checkbox"
                          aria-label={`${index + 1}번 역채점`}
                          checked={item.reverse}
                          onChange={(e) => changeItem(index, { reverse: e.target.checked })}
                        />
                      </label>
                    </td>
                    <td className="registry-crisis">
                      <label className="check-cell">
                        <input
                          type="checkbox"
                          aria-label={`${index + 1}번 위기 문항`}
                          checked={item.crisis_min !== null}
                          onChange={(e) =>
                            changeItem(index, {
                              crisis_min: e.target.checked
                                ? values.length
                                  ? Math.max(...values)
                                  : 1
                                : null,
                            })
                          }
                        />
                      </label>
                      {item.crisis_min !== null && (
                        <select
                          aria-label={`${index + 1}번 위기 기준값`}
                          value={item.crisis_min}
                          onChange={(e) =>
                            changeItem(index, { crisis_min: Number(e.target.value) })
                          }
                        >
                          {scale.map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.value} 이상
                            </option>
                          ))}
                        </select>
                      )}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="link-button"
                        onClick={() => {
                          setItems(items.filter((_, i) => i !== index))
                          touch("items")
                        }}
                      >
                        삭제
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <button
            type="button"
            className="line-button"
            disabled={items.length >= MAX_ITEMS}
            onClick={() => {
              setItems([...items, { text: "", reverse: false, crisis_min: null }])
              touch("items")
            }}
          >
            문항 추가
          </button>
          {problem("items")}
        </fieldset>

        <fieldset className="registry-block" disabled={frozen}>
          <legend>채점</legend>
          <p className="registry-range">
            총점 = 문항 점수 합, {lowest}~{highest}점{" "}
            {items.some((item) => item.reverse) && (
              <span className="muted">(역채점 문항은 보기 최소+최대−응답)</span>
            )}
          </p>
          <div className="registry-bands">
            {shownBands.map((band, index) => (
              <div key={index} className="registry-band">
                <span className="registry-band-min">{band.min} ~</span>
                <input
                  type="number"
                  className="registry-band-max"
                  aria-label={`구간 ${index + 1} 끝`}
                  value={band.max}
                  min={lowest}
                  max={highest}
                  onChange={(e) => changeBand(index, { max: Number(e.target.value) })}
                />
                <input
                  className="registry-band-label"
                  aria-label={`구간 ${index + 1} 이름`}
                  value={band.label}
                  maxLength={40}
                  placeholder="예: 낮음"
                  onChange={(e) => changeBand(index, { label: e.target.value })}
                />
                <input
                  className="registry-band-guidance"
                  aria-label={`구간 ${index + 1} 안내`}
                  value={band.guidance}
                  maxLength={120}
                  placeholder="상담사 안내 (예: 경과 관찰)"
                  onChange={(e) => changeBand(index, { guidance: e.target.value })}
                />
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    setBands(bands.filter((_, i) => i !== index))
                    touch("bands")
                  }}
                >
                  삭제
                </button>
              </div>
            ))}
            <button
              type="button"
              className="line-button"
              disabled={bands.length >= MAX_BANDS}
              onClick={() => {
                setBands([...bands, { min: 0, max: highest, label: "", guidance: "" }])
                touch("bands")
              }}
            >
              구간 추가
            </button>
            {problem("bands")}
          </div>
          <div className="settings-fields">
            <label>
              절단점
              <input
                type="number"
                className="registry-cutoff"
                value={cutoff}
                min={lowest}
                max={highest}
                aria-invalid={problems.cutoff !== undefined || undefined}
                onChange={(e) => {
                  setCutoff(e.target.value)
                  touch("cutoff")
                }}
              />
              {problem("cutoff")}
            </label>
            <label>
              절단점 근거
              <input
                value={cutoffNote}
                maxLength={200}
                placeholder="예: 원 논문 기준"
                onChange={(e) => {
                  setCutoffNote(e.target.value)
                  touch()
                }}
              />
            </label>
          </div>
          <div className="registry-missing" role="group" aria-label="무응답 규칙">
            <label>
              <input
                type="radio"
                name="missing"
                checked={missingMethod === "none"}
                onChange={() => {
                  setMissingMethod("none")
                  touch()
                }}
              />{" "}
              건너뛴 문항이 있으면 총점 없음
            </label>
            <label>
              <input
                type="radio"
                name="missing"
                checked={missingMethod === "prorate"}
                onChange={() => {
                  setMissingMethod("prorate")
                  touch()
                }}
              />{" "}
              비례 환산
            </label>
            {missingMethod === "prorate" && (
              <span className="registry-prorate">
                <label>
                  최대{" "}
                  <input
                    type="number"
                    min={1}
                    max={Math.max(1, items.length - 1)}
                    value={maxMissing}
                    onChange={(e) => {
                      setMaxMissing(e.target.value)
                      touch()
                    }}
                  />{" "}
                  문항까지
                </label>
                <label>
                  근거
                  <input
                    value={missingSource}
                    maxLength={200}
                    placeholder="예: 원판 지침서"
                    aria-invalid={problems.missing_source !== undefined || undefined}
                    onChange={(e) => {
                      setMissingSource(e.target.value)
                      touch("missing_source")
                    }}
                  />
                </label>
              </span>
            )}
            {problem("missing_source")}
          </div>
        </fieldset>

        <fieldset className="registry-block" disabled={readOnly}>
          <legend>사용권</legend>
          <p className="registry-rule">{PUBLISHER_NOTE}</p>
          <div className="registry-visibility registry-source" role="group" aria-label="출처 종류">
            {SOURCES.map((key) => (
              <label key={key}>
                <input
                  type="radio"
                  name="source"
                  value={key}
                  checked={source === key}
                  onChange={() => {
                    setSource(key)
                    touch("source")
                  }}
                />{" "}
                {LICENSE_SOURCE_LABEL[key]}
              </label>
            ))}
            {problem("source")}
          </div>
          <div className="settings-fields">
            <label>
              {source === null ? "출처와 허락 근거" : LICENSE_BASIS_LABEL[source]}
              <input
                className="registry-basis"
                value={basis}
                maxLength={300}
                placeholder={
                  source === null ? "출처 종류를 먼저 고르세요" : LICENSE_BASIS_HINT[source]
                }
                aria-invalid={problems.basis !== undefined || undefined}
                onChange={(e) => {
                  setBasis(e.target.value)
                  touch("basis")
                }}
              />
              {problem("basis")}
            </label>
          </div>
          <label className="registry-confirm">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => {
                setConfirmed(e.target.checked)
                touch("confirmed")
              }}
            />{" "}
            {CONFIRM_TEXT}
          </label>
          {problem("confirmed")}
          <div className="registry-visibility" role="group" aria-label="공개 범위">
            <label>
              <input
                type="radio"
                name="visibility"
                checked={visibility === "private"}
                onChange={() => {
                  setVisibility("private")
                  touch()
                }}
              />{" "}
              본인만 사용
            </label>
            <label>
              <input
                type="radio"
                name="visibility"
                checked={visibility === "shared"}
                onChange={() => {
                  setVisibility("shared")
                  touch()
                }}
              />{" "}
              우리 학교 상담사 모두 <span className="muted">(각자 사용권이 있어야 합니다)</span>
            </label>
          </div>
        </fieldset>

        {!readOnly && (
          <div className="registry-actions">
            {/* Enter를 누르면 type="submit"인 '초안 저장'이 실행된다 */}
            {status === "draft" && (
              <button
                type="button"
                className="fill-button"
                disabled={busy}
                onClick={() => save("active")}
              >
                등록
              </button>
            )}
            {status === "draft" && (
              <button type="submit" className="line-button" disabled={busy}>
                초안 저장
              </button>
            )}
            {status === "active" && (
              <button type="submit" className="fill-button" disabled={busy}>
                저장
              </button>
            )}
            {status === "active" && (
              <button
                type="button"
                className="line-button"
                disabled={busy}
                onClick={() => save("retired")}
              >
                사용 중지
              </button>
            )}
            {status === "retired" && (
              <button
                type="button"
                className="fill-button"
                disabled={busy}
                onClick={() => save("active")}
              >
                다시 사용
              </button>
            )}
            {status === "retired" && (
              <button type="submit" className="line-button" disabled={busy}>
                저장
              </button>
            )}
            {status === "draft" && detail !== null && !locked && (
              <button type="button" className="link-button" disabled={busy} onClick={remove}>
                삭제
              </button>
            )}
            <span className="muted" role="status">
              {saved}
            </span>
          </div>
        )}
        {error && <p className="form-error">{error}</p>}
      </form>
    </section>
  )
}

export default AssessmentEditPage
