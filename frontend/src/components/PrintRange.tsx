import { useEffect, useState } from "react"
import { flushSync } from "react-dom"

import Modal from "./Modal"
import { ApiError } from "../api"
import { SEAL_PRINT_FAILED, printWithSeal, setSealChosen, useSeal } from "../seal"
import type { PrintSpan } from "../types"

// 인쇄할 범위를 고르는 창. 고른 기간은 서류에만 적용하고, 창을 닫으면 전체로 돌아간다
function PrintRange({
  onSpan,
  onFormulation,
  seal,
}: {
  onSpan: (span: PrintSpan) => void
  onFormulation?: (include: boolean) => void // 사례개념화를 인쇄할지. 주지 않으면 체크를 보이지 않는다
  seal?: string // 학교장의 줄이 있는 서류의 이름(접속기록에 남는다). 주지 않으면 직인 체크를 보이지 않는다
}) {
  const [open, setOpen] = useState(false)
  const [whole, setWhole] = useState(true)
  const [start, setStart] = useState("")
  const [end, setEnd] = useState("")
  // 고르지 않았으면 null. 전체면 넣고 기간이면 뺀다
  const [picked, setPicked] = useState<boolean | null>(null)
  const valid = whole || (start !== "" && end !== "" && end >= start)
  const formulation = picked ?? whole
  const stamp = useSeal()
  const sealOffered = seal !== undefined && stamp.url !== null
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => () => setSealChosen(false), [])

  async function print() {
    // 서류를 다시 그린 뒤에 인쇄 창을 연다
    flushSync(() => {
      onSpan(whole ? null : { start, end })
      onFormulation?.(formulation)
    })
    setError("")
    if (seal === undefined || !sealOffered || !stamp.chosen) {
      window.print()
      return
    }
    setBusy(true)
    try {
      await printWithSeal(seal)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : SEAL_PRINT_FAILED)
    } finally {
      setBusy(false)
    }
  }

  function close() {
    onSpan(null)
    onFormulation?.(true)
    setSealChosen(false)
    setError("")
    setOpen(false)
  }

  return (
    <>
      <button
        type="button"
        className="line-button print-button"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        인쇄
      </button>
      {open && (
        <Modal labelledBy="print-range-title" onClose={close} className="form-modal print-range">
          <h3 id="print-range-title">인쇄</h3>
          <div className="export-period" role="group" aria-label="인쇄할 범위">
            <button
              type="button"
              className="chip"
              aria-pressed={whole}
              onClick={() => setWhole(true)}
            >
              전체
            </button>
            <button
              type="button"
              className="chip"
              aria-pressed={!whole}
              onClick={() => setWhole(false)}
            >
              기간
            </button>
            {!whole && (
              <span className="export-custom">
                <input
                  type="date"
                  aria-label="시작"
                  value={start}
                  max={end || undefined}
                  onChange={(e) => setStart(e.target.value)}
                />
                ~
                <input
                  type="date"
                  aria-label="끝"
                  value={end}
                  min={start || undefined}
                  onChange={(e) => setEnd(e.target.value)}
                />
              </span>
            )}
          </div>
          {(onFormulation || sealOffered) && (
            <div className="export-options">
              {onFormulation && (
                <label>
                  <input
                    type="checkbox"
                    checked={formulation}
                    onChange={(e) => setPicked(e.target.checked)}
                  />{" "}
                  사례개념화 포함
                </label>
              )}
              {sealOffered && (
                <label>
                  <input
                    type="checkbox"
                    checked={stamp.chosen}
                    onChange={(e) => setSealChosen(e.target.checked)}
                  />{" "}
                  직인 포함
                </label>
              )}
            </div>
          )}
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <div className="print-range-actions">
            <button type="button" className="fill-button" disabled={!valid || busy} onClick={print}>
              인쇄
            </button>
            <button type="button" className="line-button" onClick={close}>
              닫기
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}

export default PrintRange
