import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"

import { ToastContext } from "../toast"

type ToastItem = { id: number; text: string }
const STAY_MS = 5000
const MAX_SHOWN = 3 // 넘으면 오래된 것부터 지운다

// 저장한 결과가 지금 화면에 보이지 않을 때만 띄우는 알림(다른 날에 잡은 일정 등). 5초 뒤에 사라진다
function ToastProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<ToastItem[]>([])
  const nextId = useRef(1)
  const timers = useRef(new Map<number, number>())

  const close = useCallback((id: number) => {
    window.clearTimeout(timers.current.get(id))
    timers.current.delete(id)
    setList((current) => current.filter((one) => one.id !== id))
  }, [])

  const show = useCallback(
    (text: string) => {
      const id = nextId.current++
      setList((current) => [{ id, text }, ...current].slice(0, MAX_SHOWN))
      timers.current.set(
        id,
        window.setTimeout(() => close(id), STAY_MS),
      )
    },
    [close],
  )

  useEffect(() => {
    const all = timers.current
    return () => {
      for (const timer of all.values()) {
        window.clearTimeout(timer)
      }
    }
  }, [])

  return (
    <ToastContext.Provider value={show}>
      {children}
      {/* 내용이 생기면 스크린 리더가 읽도록 항상 그려 둔다 */}
      <div className="toasts" role="status">
        {list.map((one) => (
          <div key={one.id} className="toast">
            <span className="toast-text">{one.text}</span>
            <button type="button" className="link-button toast-close" onClick={() => close(one.id)}>
              닫기
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export default ToastProvider
