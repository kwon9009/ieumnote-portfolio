import { useEffect, useState } from "react"

import { ApiError } from "../api"
import { SEAL_PRINT_FAILED, printWithSeal, setSealChosen, useSeal } from "../seal"

// 서류의 '인쇄' 버튼과 '직인 포함' (F25-q, 결정 157, 피드백 15번).
// 학교 설정에 직인 그림을 올려 둔 학교에서만 버튼 옆에 '직인 포함' 체크가 보인다. 올려 두지 않았으면 전과 똑같은 '인쇄' 버튼 하나다.
// 체크하면 화면의 미리 보기에서 맺음 부분의 '학교장' 자리에 직인이 보이고(DocClosing), '인쇄'를 누르면 기록을 남긴 뒤 인쇄 창이 열린다(seal.ts의 printWithSeal).
// 처음 값은 늘 꺼짐이고 화면을 떠나면 풀린다. 직인을 인쇄해 쓰는 일은 서류마다 학교의 승인을 따르는 일이라 기억해 두지 않는다.
// title은 접속기록에 남는 서류 이름이다. head가 false면(맺음 부분에 학교장의 줄이 없는 서류) 체크를 보이지 않는다
function PrintButton({ title, disabled = false, head = true }: { title: string; disabled?: boolean; head?: boolean }) {
  const seal = useSeal()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const offered = head && seal.url !== null

  useEffect(() => () => setSealChosen(false), [])
  useEffect(() => {
    if (!offered) setSealChosen(false)
  }, [offered])

  async function print() {
    setError("")
    if (!offered || !seal.chosen) {
      window.print()
      return
    }
    setBusy(true)
    try {
      await printWithSeal(title)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : SEAL_PRINT_FAILED)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <button type="button" className="fill-button" disabled={disabled || busy} onClick={print}>인쇄</button>
      {offered && (
        <label className="seal-choice">
          <input type="checkbox" checked={seal.chosen} onChange={(e) => setSealChosen(e.target.checked)} /> 직인 포함
        </label>
      )}
      {error && <span className="form-error seal-error" role="alert">{error}</span>}
    </>
  )
}

export default PrintButton
