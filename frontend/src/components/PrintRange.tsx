import { useEffect, useState } from "react"
import { flushSync } from "react-dom"

import Modal from "./Modal"
import { ApiError } from "../api"
import { SEAL_PRINT_FAILED, printWithSeal, setSealChosen, useSeal } from "../seal"
import type { PrintSpan } from "../types"

// '인쇄' 버튼과 범위를 고르는 창 (F22-j, 요구 사항 2026-11-15: 날짜별로 필요한 부분만 인쇄할 수 있게). 전체(처음 값)나 기간을 골라 인쇄한다. 고른 기간은 서류에만 적용되고(화면의 목록은 그대로다), 창을 닫으면 전체로 돌아간다.
// 실적 내보내기의 기간 고르기와 같은 꼴이다(선택 버튼과 날짜 입력창). 창은 화면 쪽에 있어 종이에는 찍히지 않는다.
// '사례개념화 포함' (결정 2026-11-15): 사례개념화를 적어 둔 케이스에서만 보인다. 다른 상담 도구의 비전자문서(내담자별 상담기록)가 같은 체크로 고르게 한다.
// 고르기 전의 값은 전체면 싣고 기간이면 뺀다(기간은 그 기간의 기록만 내는 것이라서). 직접 고르면 그 값을 따른다.
// '직인 포함' (F25-q, 결정 157): 학교 설정에 직인 그림을 올려 둔 학교에서만 보인다. 고르면 기록을 남긴 뒤 인쇄 창이 열리고(seal.ts), 창을 닫으면 풀린다
function PrintRange({ onSpan, onFormulation, seal }: {
  onSpan: (span: PrintSpan) => void
  onFormulation?: (include: boolean) => void // 사례개념화를 서류에 싣는가. 주지 않으면 체크가 보이지 않는다
  seal?: string // 맺음 부분에 학교장의 줄이 있는 서류의 이름(접속기록에 남는다). 주지 않으면 직인 체크가 보이지 않는다
}) {
  const [open, setOpen] = useState(false)
  const [whole, setWhole] = useState(true)
  const [start, setStart] = useState("")
  const [end, setEnd] = useState("")
  const [picked, setPicked] = useState<boolean | null>(null) // '사례개념화 포함'을 직접 고른 값. 아직 고르지 않았으면 null
  const valid = whole || (start !== "" && end !== "" && end >= start)
  const formulation = picked ?? whole
  const stamp = useSeal()
  const sealOffered = seal !== undefined && stamp.url !== null
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => () => setSealChosen(false), [])

  async function print() {
    // 서류를 고른 범위로 다시 그린 뒤에 인쇄 창을 연다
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
      <button type="button" className="line-button print-button" aria-expanded={open} onClick={() => setOpen(true)}>인쇄</button>
      {open && (
        <Modal labelledBy="print-range-title" onClose={close} className="form-modal print-range">
          <h3 id="print-range-title">인쇄</h3>
          <div className="export-period" role="group" aria-label="인쇄할 범위">
            <button type="button" className="chip" aria-pressed={whole} onClick={() => setWhole(true)}>전체</button>
            <button type="button" className="chip" aria-pressed={!whole} onClick={() => setWhole(false)}>기간</button>
            {!whole && (
              <span className="export-custom">
                <input type="date" aria-label="시작" value={start} max={end || undefined} onChange={(e) => setStart(e.target.value)} />
                ~
                <input type="date" aria-label="끝" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} />
              </span>
            )}
          </div>
          {(onFormulation || sealOffered) && (
            <div className="export-options">
              {onFormulation && <label><input type="checkbox" checked={formulation} onChange={(e) => setPicked(e.target.checked)} /> 사례개념화 포함</label>}
              {sealOffered && <label><input type="checkbox" checked={stamp.chosen} onChange={(e) => setSealChosen(e.target.checked)} /> 직인 포함</label>}
            </div>
          )}
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="print-range-actions">
            <button type="button" className="fill-button" disabled={!valid || busy} onClick={print}>인쇄</button>
            <button type="button" className="line-button" onClick={close}>닫기</button>
          </div>
        </Modal>
      )}
    </>
  )
}

export default PrintRange
