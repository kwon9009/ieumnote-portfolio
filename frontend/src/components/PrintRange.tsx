import { useState } from "react"
import { flushSync } from "react-dom"

import Modal from "./Modal"
import type { PrintSpan } from "../types"

// '인쇄' 버튼과 범위를 고르는 창 (F22-j, 요구 사항 2026-11-15: 날짜별로 필요한 부분만 인쇄할 수 있게). 전체(처음 값)나 기간을 골라 인쇄한다. 고른 기간은 서류에만 적용되고(화면의 목록은 그대로다), 창을 닫으면 전체로 돌아간다.
// 실적 내보내기의 기간 고르기와 같은 꼴이다(선택 버튼과 날짜 입력창). 창은 화면 쪽에 있어 종이에는 찍히지 않는다.
// '사례개념화 포함' (결정 2026-11-15): 사례개념화를 적어 둔 케이스에서만 보인다. 다른 상담 도구의 비전자문서(내담자별 상담기록)가 같은 체크로 고르게 한다.
// 고르기 전의 값은 전체면 싣고 기간이면 뺀다(기간은 그 기간의 기록만 내는 것이라서). 직접 고르면 그 값을 따른다
function PrintRange({ onSpan, onFormulation }: {
  onSpan: (span: PrintSpan) => void
  onFormulation?: (include: boolean) => void // 사례개념화를 서류에 싣는가. 주지 않으면 체크가 보이지 않는다
}) {
  const [open, setOpen] = useState(false)
  const [whole, setWhole] = useState(true)
  const [start, setStart] = useState("")
  const [end, setEnd] = useState("")
  const [picked, setPicked] = useState<boolean | null>(null) // '사례개념화 포함'을 직접 고른 값. 아직 고르지 않았으면 null
  const valid = whole || (start !== "" && end !== "" && end >= start)
  const formulation = picked ?? whole

  function print() {
    // 서류를 고른 범위로 다시 그린 뒤에 인쇄 창을 연다
    flushSync(() => {
      onSpan(whole ? null : { start, end })
      onFormulation?.(formulation)
    })
    window.print()
  }

  function close() {
    onSpan(null)
    onFormulation?.(true)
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
          {onFormulation && (
            <div className="export-options">
              <label><input type="checkbox" checked={formulation} onChange={(e) => setPicked(e.target.checked)} /> 사례개념화 포함</label>
            </div>
          )}
          <div className="print-range-actions">
            <button type="button" className="fill-button" disabled={!valid} onClick={print}>인쇄</button>
            <button type="button" className="line-button" onClick={close}>닫기</button>
          </div>
        </Modal>
      )}
    </>
  )
}

export default PrintRange
