import { useEffect, useState } from "react"

import { ApiError } from "../api"
import { SEAL_PRINT_FAILED, printWithSeal, setSealChosen, useSeal } from "../seal"

// 서류의 인쇄 버튼. 학교 설정에 직인 그림이 있으면 '직인 포함'을 고를 수 있다
// 직인은 서류마다 승인을 받고 쓰는 것이라 선택을 기억하지 않는다
// title은 접속기록에 남는 서류 이름이고, head가 false면 학교장의 줄이 없는 서류다
function PrintButton({
  title,
  disabled = false,
  head = true,
}: {
  title: string
  disabled?: boolean
  head?: boolean
}) {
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
      <button type="button" className="fill-button" disabled={disabled || busy} onClick={print}>
        인쇄
      </button>
      {offered && (
        <label className="seal-choice">
          <input
            type="checkbox"
            checked={seal.chosen}
            onChange={(e) => setSealChosen(e.target.checked)}
          />{" "}
          직인 포함
        </label>
      )}
      {error && (
        <span className="form-error seal-error" role="alert">
          {error}
        </span>
      )}
    </>
  )
}

export default PrintButton
