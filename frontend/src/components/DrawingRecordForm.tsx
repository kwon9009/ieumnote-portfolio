import { useEffect, useRef, useState, type SubmitEvent } from "react"

import {
  ApiError,
  addDrawingImage,
  createDrawingRecord,
  deleteDrawingImage,
  deleteDrawingRecord,
  fetchDrawingImage,
  updateDrawingRecord,
} from "../api"
import { confirmLeave, useDraft } from "../draft"
import {
  EXAMPLE_QUESTIONS,
  IMAGE_PARTS,
  INQUIRY_PARTS,
  KIND_FULL,
  KIND_LABEL,
  LAYOUT_LABEL,
  LAYOUTS,
  OPTIONAL_PARTS,
  PART_LABEL,
} from "../drawing"
import { todayISO } from "../format"
import { shrinkImage } from "../image"
import type {
  DrawingImageMeta,
  DrawingKind,
  DrawingLayout,
  DrawingPart,
  DrawingRecord,
  DrawingRecordIn,
} from "../types"

type Slot = {
  existing: DrawingImageMeta | null
  url: string | null
  pending: Blob | null
  removed: boolean
}
const EMPTY_SLOT: Slot = { existing: null, url: null, pending: null, removed: false }

function slotsOf(record: DrawingRecord | undefined): Partial<Record<DrawingPart, Slot>> {
  const slots: Partial<Record<DrawingPart, Slot>> = {}
  for (const image of record?.images ?? []) {
    slots[image.part] = { ...EMPTY_SLOT, existing: image }
  }
  return slots
}

// 그림검사(HTP, KFD) 기록을 적고 고치는 양식. 채점할 문항이 없어 그림 사진과 질문, 답, 소견을 남긴다
// 뗀 그림 삭제, 기록 저장, 새 그림 올리기 순으로 저장한다. 그림 올리기가 실패해도 기록은 남는다
function DrawingRecordForm({
  titleId,
  studentId,
  initial,
  kind: presetKind,
  onSaved,
  onDeleted,
  onCancel,
}: {
  titleId: string
  studentId: number
  initial?: DrawingRecord // 있으면 고치기
  kind?: DrawingKind // 새로 적을 때 미리 고른 검사
  onSaved: (saved: DrawingRecord) => void
  onDeleted?: () => void
  onCancel: () => void
}) {
  const [kind, setKind] = useState<DrawingKind>(initial?.kind ?? presetKind ?? "htp")
  const [layout, setLayout] = useState<DrawingLayout>(
    initial?.layout ?? LAYOUTS[initial?.kind ?? presetKind ?? "htp"][0],
  )
  const [testedOn, setTestedOn] = useState(initial?.tested_on ?? todayISO())
  const [minutes, setMinutes] = useState(
    initial?.minutes === null || initial?.minutes === undefined ? "" : String(initial.minutes),
  )
  const [inquiry, setInquiry] = useState<Partial<Record<DrawingPart, string>>>(
    initial?.inquiry ?? {},
  )
  const [activePart, setActivePart] = useState<DrawingPart>(
    INQUIRY_PARTS[initial?.kind ?? presetKind ?? "htp"][0],
  )
  const [observation, setObservation] = useState(initial?.observation ?? "")
  const [opinion, setOpinion] = useState(initial?.opinion ?? "")
  const [slots, setSlots] = useState<Partial<Record<DrawingPart, Slot>>>(() => slotsOf(initial))
  // 그림 올리기가 실패하면 다음 저장은 이 번호의 기록을 고친다
  const [savedId, setSavedId] = useState<number | null>(initial?.id ?? null)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [touched, setTouched] = useState(false) // 고친 칸이 있는지. 닫을 때 묻는다
  const [big, setBig] = useState<DrawingPart | null>(null)
  const textarea = useRef<HTMLTextAreaElement>(null)
  useDraft(touched)

  // 토큰이 필요해 <img src>로 바로 받을 수 없다. 만든 주소는 닫을 때 해제한다
  useEffect(() => {
    let alive = true
    const made: string[] = []
    for (const image of initial?.images ?? []) {
      fetchDrawingImage(image.id)
        .then((url) => {
          if (!alive) {
            URL.revokeObjectURL(url)
            return
          }
          made.push(url)
          setSlots((current) => ({
            ...current,
            [image.part]: { ...(current[image.part] ?? EMPTY_SLOT), existing: image, url },
          }))
        })
        .catch(() => {
          /* 미리 보기만 비워 둔다 */
        })
    }
    return () => {
      alive = false
      made.forEach((url) => URL.revokeObjectURL(url))
    }
  }, [initial])

  function changeKind(next: DrawingKind) {
    setKind(next)
    setLayout(LAYOUTS[next][0])
    setActivePart(INQUIRY_PARTS[next][0])
    setInquiry({})
    setSlots({})
  }

  function changeLayout(next: DrawingLayout) {
    setLayout(next)
    // 바꾼 방식에 없는 종이의 그림은 저장할 때 지운다. 서버는 그림이 남아 있으면 방식 변경을 거절한다
    setSlots((current) =>
      Object.fromEntries(
        Object.entries(current).map(([part, slot]) => [
          part,
          IMAGE_PARTS[next].includes(part as DrawingPart)
            ? slot
            : { ...slot, removed: true, pending: null },
        ]),
      ),
    )
  }

  async function pick(part: DrawingPart, file: File | undefined) {
    if (!file) {
      return
    }
    setError("")
    try {
      const blob = await shrinkImage(file)
      setSlots((current) => {
        const old = current[part] ?? EMPTY_SLOT
        if (old.url && !old.existing) {
          URL.revokeObjectURL(old.url)
        }
        return {
          ...current,
          [part]: { ...old, pending: blob, url: URL.createObjectURL(blob), removed: false },
        }
      })
      setTouched(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : "이미지를 읽을 수 없습니다.")
    }
  }

  function clear(part: DrawingPart) {
    setSlots((current) => {
      const old = current[part] ?? EMPTY_SLOT
      if (old.url && !old.existing) {
        URL.revokeObjectURL(old.url)
      }
      return {
        ...current,
        [part]: {
          existing: old.existing,
          url: old.existing ? old.url : null,
          pending: null,
          removed: old.existing !== null,
        },
      }
    })
    setTouched(true)
  }

  function insertQuestion(question: string) {
    const current = inquiry[activePart] ?? ""
    const next = `${current.trimEnd()}${current.trim() === "" ? "" : "\n"}Q. ${question}\nA. `
    setInquiry({ ...inquiry, [activePart]: next })
    setTouched(true)
    requestAnimationFrame(() => {
      const box = textarea.current
      if (box) {
        box.focus()
        box.setSelectionRange(next.length, next.length)
      }
    })
  }

  function imagesAfter(
    base: DrawingImageMeta[],
    removedIds: number[],
    added: DrawingImageMeta[],
  ): DrawingImageMeta[] {
    const kept = base.filter(
      (image) => !removedIds.includes(image.id) && !added.some((one) => one.part === image.part),
    )
    return [...kept, ...added]
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const body: DrawingRecordIn = {
      kind,
      layout,
      tested_on: testedOn,
      minutes: minutes.trim() === "" ? null : Number(minutes),
      inquiry: Object.fromEntries(
        INQUIRY_PARTS[kind]
          .filter((part) => (inquiry[part] ?? "").trim() !== "")
          .map((part) => [part, (inquiry[part] ?? "").trim()]),
      ),
      observation: observation.trim() || null,
      opinion: opinion.trim() || null,
    }
    setError("")
    setSaving(true)
    const removedIds: number[] = []
    const added: DrawingImageMeta[] = []
    try {
      for (const [part, slot] of Object.entries(slots) as [DrawingPart, Slot][]) {
        if (slot.removed && slot.existing) {
          await deleteDrawingImage(slot.existing.id)
          removedIds.push(slot.existing.id)
          setSlots((current) => ({
            ...current,
            [part]: {
              ...EMPTY_SLOT,
              pending: current[part]?.pending ?? null,
              url: current[part]?.pending ? (current[part]?.url ?? null) : null,
            },
          }))
        }
      }
      const saved =
        savedId === null
          ? await createDrawingRecord(studentId, body)
          : await updateDrawingRecord(savedId, body)
      setSavedId(saved.id)
      for (const [part, slot] of Object.entries(slots) as [DrawingPart, Slot][]) {
        if (slot.pending) {
          const meta = await addDrawingImage(saved.id, part, slot.pending, `${part}.jpg`)
          added.push(meta)
          setSlots((current) => ({
            ...current,
            [part]: {
              ...(current[part] ?? EMPTY_SLOT),
              existing: meta,
              pending: null,
              removed: false,
            },
          }))
        }
      }
      onSaved({ ...saved, images: imagesAfter(saved.images, removedIds, added) })
    } catch (err) {
      const reason =
        err instanceof ApiError
          ? err.message
          : err instanceof Error && err.message
            ? err.message
            : "서버에 연결할 수 없습니다."
      setError(
        savedId !== null || added.length > 0
          ? `기록은 저장했지만 그림을 다 업로드하지 못했습니다. ${reason} 저장을 한 번 더 누르면 남은 그림만 업로드합니다.`
          : reason,
      )
      setSaving(false)
    }
  }

  async function handleDelete() {
    if (
      savedId === null ||
      !window.confirm("이 그림검사 기록과 붙인 그림을 삭제할까요? 복원할 수 없습니다.")
    ) {
      return
    }
    setError("")
    setSaving(true)
    try {
      await deleteDrawingRecord(savedId)
      onDeleted?.()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setSaving(false)
    }
  }

  const editing = savedId !== null
  const parts = INQUIRY_PARTS[kind]
  const examples = EXAMPLE_QUESTIONS[activePart]

  return (
    <form
      className="note-form external-form drawing-form-record"
      onSubmit={handleSubmit}
      onChange={() => setTouched(true)}
    >
      <div className="drawing-head">
        <h3 id={titleId}>{editing ? "그림검사 기록 수정" : "그림검사 기록"}</h3>
      </div>
      <div className="drawing-choices" role="radiogroup" aria-label="검사">
        {(["htp", "kfd"] as DrawingKind[]).map((one) => (
          <label key={one}>
            <input
              type="radio"
              name="drawing-kind"
              value={one}
              checked={kind === one}
              disabled={editing}
              onChange={() => changeKind(one)}
            />
            {KIND_LABEL[one]} <span className="muted">{KIND_FULL[one]}</span>
          </label>
        ))}
      </div>
      <div className="external-grid">
        <label>
          실시일
          <input
            type="date"
            value={testedOn}
            min="2000-01-01"
            max={todayISO()}
            required
            onChange={(e) => setTestedOn(e.target.value)}
          />
        </label>
        <label>
          걸린 시간 (분)
          <input
            type="number"
            inputMode="numeric"
            min={1}
            max={600}
            value={minutes}
            placeholder="선택"
            onChange={(e) => setMinutes(e.target.value)}
          />
        </label>
        {LAYOUTS[kind].length > 1 && (
          <div className="drawing-choices drawing-layouts" role="radiogroup" aria-label="그림 방식">
            <span className="drawing-choices-name">그림 방식</span>
            {LAYOUTS[kind].map((one) => (
              <label key={one}>
                <input
                  type="radio"
                  name="drawing-layout"
                  value={one}
                  checked={layout === one}
                  onChange={() => changeLayout(one)}
                />
                {LAYOUT_LABEL[one]}
              </label>
            ))}
          </div>
        )}
      </div>

      <fieldset className="drawing-slots-field">
        <legend>
          그림 <span className="muted">사진이나 스캔, 종이마다 한 장</span>
        </legend>
        <div className="drawing-slots">
          {IMAGE_PARTS[layout].map((part) => {
            const slot = slots[part] ?? EMPTY_SLOT
            const shown = !slot.removed && slot.url
            return (
              <div key={part} className="drawing-slot" data-big={big === part}>
                <span className="drawing-slot-name">
                  {PART_LABEL[part]}
                  {OPTIONAL_PARTS.includes(part) && <span className="muted"> (선택)</span>}
                </span>
                <div className="drawing-slot-box" data-filled={shown ? "true" : "false"}>
                  {shown ? (
                    <button
                      type="button"
                      className="drawing-slot-view"
                      aria-pressed={big === part}
                      title={big === part ? "작게 보기" : "크게 보기"}
                      onClick={() => setBig(big === part ? null : part)}
                    >
                      <img src={slot.url ?? undefined} alt={`${PART_LABEL[part]} 그림`} />
                    </button>
                  ) : slot.existing && !slot.removed ? (
                    <span className="drawing-slot-empty">그림 불러오는 중…</span>
                  ) : (
                    <>
                      <span className="drawing-slot-empty">누르거나 끌어다 놓기</span>
                      <input
                        type="file"
                        accept="image/*"
                        aria-label={`${PART_LABEL[part]} 그림 고르기`}
                        onChange={(e) => {
                          pick(part, e.target.files?.[0])
                          e.target.value = ""
                        }}
                      />
                    </>
                  )}
                </div>
                {(shown || (slot.existing && !slot.removed)) && (
                  <div className="drawing-slot-actions">
                    <label className="link-button">
                      변경
                      <input
                        type="file"
                        accept="image/*"
                        hidden
                        onChange={(e) => {
                          pick(part, e.target.files?.[0])
                          e.target.value = ""
                        }}
                      />
                    </label>
                    <button type="button" className="link-button" onClick={() => clear(part)}>
                      삭제
                    </button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </fieldset>

      <fieldset className="drawing-inquiry">
        <legend>
          그림을 보며 묻기 <span className="muted">물은 것과 답</span>
        </legend>
        {parts.length > 1 && (
          <div className="drawing-tabs" role="tablist">
            {parts.map((part) => (
              <button
                key={part}
                type="button"
                role="tab"
                className="drawing-tab"
                aria-selected={activePart === part}
                data-filled={(inquiry[part] ?? "").trim() !== ""}
                onClick={() => setActivePart(part)}
              >
                {PART_LABEL[part]}
              </button>
            ))}
          </div>
        )}
        <textarea
          ref={textarea}
          value={inquiry[activePart] ?? ""}
          rows={6}
          maxLength={4000}
          placeholder={`Q. ${examples[0] ?? "이 그림은 무엇인가요?"}\nA. `}
          aria-label={`${PART_LABEL[activePart]} 사후질문`}
          onChange={(e) => setInquiry({ ...inquiry, [activePart]: e.target.value })}
        />
        {examples.length > 0 && (
          <div className="drawing-examples" aria-label="질문 예시">
            <span>예시</span>
            {examples.map((question) => (
              <button
                key={question}
                type="button"
                className="chip"
                onClick={() => insertQuestion(question)}
              >
                {question}
              </button>
            ))}
          </div>
        )}
      </fieldset>

      <label>
        관찰
        <textarea
          value={observation}
          rows={3}
          maxLength={4000}
          placeholder="그린 순서, 지운 곳, 머뭇거린 곳, 그리면서 한 말"
          onChange={(e) => setObservation(e.target.value)}
        />
      </label>
      <label>
        상담사 소견
        <textarea
          value={opinion}
          rows={4}
          maxLength={4000}
          placeholder="그림과 답에서 본 것, 다음 회기에 다룰 것. 진단명이나 단정은 쓰지 않습니다"
          onChange={(e) => setOpinion(e.target.value)}
        />
      </label>
      {error && <p className="form-error">{error}</p>}
      <div className="note-form-buttons">
        {editing && (
          <button
            type="button"
            className="line-button external-delete"
            onClick={handleDelete}
            disabled={saving}
          >
            삭제
          </button>
        )}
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
        <button type="submit" className="fill-button" disabled={saving}>
          {saving ? "저장 중…" : "저장"}
        </button>
      </div>
    </form>
  )
}

export default DrawingRecordForm
