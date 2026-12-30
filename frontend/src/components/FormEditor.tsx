import { useState } from "react"

import { ApiError, resetForm, saveForm } from "../api"
import type { FormField, FormOut, FormSpec } from "../types"

// 양식 수정 (F9-b-④, 결정 77): 대장 · 기록 · 확인서의 항목 이름 · 순서 · 표시를 바꾸고, 직접 입력하는 항목을 더한다 — 교육청 · 학교마다 양식이 달라서.
// 자료 항목(무엇이 채워지는지)은 문서마다 정해져 있어 이름만 바꾼다(코드가 채울 줄 모르는 항목은 만들 수 없다). 상위 항목(내담자 · 상담주제)은 대장에만.
// 저장은 서버 한 줄, 학교 공용 — 누가 언제 바꿨는지 보인다. '기본 양식 복원'은 공식 양식(결정 75)으로 되돌린다. 취소는 아무것도 바꾸지 않는다.
// 화면 글은 업무용 낱말로 짧게(사용자 리뷰 2026-11-04): 설명 문단 없이 기본 양식의 출처 한 줄, 이름을 바꾼 항목엔 원래 이름만 괄호로
type Props = { form: FormOut; onChange: (form: FormOut) => void; onClose: () => void }

function copy(spec: FormSpec): FormSpec {
  return JSON.parse(JSON.stringify(spec)) as FormSpec
}

function FormEditor({ form, onChange, onClose }: Props) {
  const [spec, setSpec] = useState<FormSpec>(() => copy(form.spec))
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const hasOver = form.kind === "ledger"
  const textKeys = Object.entries(form.text_labels)

  function edit(groupIndex: number, fieldIndex: number, change: Partial<FormField>) {
    setSpec((current) => {
      const next = copy(current)
      Object.assign(next.groups[groupIndex].fields[fieldIndex], change)
      return next
    })
  }

  function move(groupIndex: number, fieldIndex: number, delta: number) {
    setSpec((current) => {
      const next = copy(current)
      const fields = next.groups[groupIndex].fields
      const to = fieldIndex + delta
      if (to < 0 || to >= fields.length) return current
      ;[fields[fieldIndex], fields[to]] = [fields[to], fields[fieldIndex]]
      return next
    })
  }

  function add(groupIndex: number) {
    setSpec((current) => {
      const next = copy(current)
      next.groups[groupIndex].fields.push({ source: null, label: "새 항목", show: true, over: null })
      return next
    })
  }

  function remove(groupIndex: number, fieldIndex: number) {
    setSpec((current) => {
      const next = copy(current)
      next.groups[groupIndex].fields.splice(fieldIndex, 1)
      return next
    })
  }

  async function run(action: () => Promise<FormOut>) {
    if (busy) {
      return
    }
    setBusy(true)
    setError("")
    try {
      const body = await action()
      onChange(body)
      onClose()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  function reset() {
    if (window.confirm("기본 양식으로 복원할까요?")) {
      run(() => resetForm(form.kind))
    }
  }

  return (
    <section className="form-editor" aria-label="양식 수정" data-over={hasOver}>
      <h4>양식 수정</h4>
      <p className="muted">기본 양식: {form.basis}</p>
      <label className="editor-line">제목<input value={spec.title} maxLength={40} onChange={(e) => setSpec({ ...spec, title: e.target.value })} /></label>
      {spec.groups.map((group, g) => (
        <div key={group.key} className="editor-group">
          {group.label !== null && (
            <label className="editor-line">구분<input value={group.label} maxLength={40} onChange={(e) => setSpec((current) => { const next = copy(current); next.groups[g].label = e.target.value; return next })} /></label>
          )}
          <ul className="editor-fields">
            {group.fields.map((field, i) => {
              const source = field.source !== null ? form.sources[field.source] : undefined
              return (
                <li key={`${group.key}-${i}`} className="editor-field" data-hidden={!field.show}>
                  <label className="check-cell"><input type="checkbox" checked={field.show} aria-label="표시" onChange={(e) => edit(g, i, { show: e.target.checked })} /></label>
                  <input className="editor-label" value={field.label} maxLength={60} aria-label="항목명" onChange={(e) => edit(g, i, { label: e.target.value })} />
                  <span className="muted editor-about">{source === undefined ? "직접 입력" : source.label !== field.label ? `(${source.label})` : ""}</span>
                  {hasOver && <input className="editor-over" value={field.over ?? ""} maxLength={40} placeholder="상위 항목" aria-label="상위 항목" onChange={(e) => edit(g, i, { over: e.target.value || null })} />}
                  <span className="editor-move">
                    <button type="button" className="chip" disabled={i === 0} onClick={() => move(g, i, -1)}>위</button>
                    <button type="button" className="chip" disabled={i === group.fields.length - 1} onClick={() => move(g, i, 1)}>아래</button>
                    {source === undefined && <button type="button" className="chip" onClick={() => remove(g, i)}>삭제</button>}
                  </span>
                </li>
              )
            })}
          </ul>
          <button type="button" className="line-button" onClick={() => add(g)}>항목 추가</button>
        </div>
      ))}
      {textKeys.length > 0 && (
        <div className="editor-texts">
          {textKeys.map(([key, label]) => (
            <label key={key} className="editor-line">{label}<input value={spec.texts[key] ?? ""} maxLength={80} onChange={(e) => setSpec({ ...spec, texts: { ...spec.texts, [key]: e.target.value } })} /></label>
          ))}
        </div>
      )}
      {error && <p className="form-error">{error}</p>}
      <div className="editor-actions">
        <button type="button" className="fill-button" disabled={busy} onClick={() => run(() => saveForm(form.kind, spec))}>저장</button>
        <button type="button" className="line-button" disabled={busy} onClick={onClose}>취소</button>
        <button type="button" className="line-button" disabled={busy || form.is_default} onClick={reset}>기본 양식 복원</button>
        {!form.is_default && form.updated_by && <span className="muted">최근 수정: {form.updated_by} {form.updated_at?.slice(0, 10)}</span>}
      </div>
    </section>
  )
}

export default FormEditor
