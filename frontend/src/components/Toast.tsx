import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"

import { ToastContext } from "../toast"

// 잠깐 뜨는 알림 (F22-f, 요구 사항 2026-11-14): 저장한 결과가 지금 화면에 보이지 않을 때 쓴다(다른 날에 잡은 일정, 다른 날로 옮긴 일정,
// 목록에 줄이 생기지 않는 빠른 상담일지). 화면 위 가운데에 떴다가 5초 뒤 사라지고, 닫기 버튼으로 먼저 닫을 수 있다.
// 결과가 화면에 바로 보이는 저장에는 쓰지 않는다. 읽고 따라 해야 하는 긴 안내(계정을 만든 뒤의 안내 같은 것)도 사라지면 안 되니 그 자리에 둔다.
// 자리(위 가운데)와 저절로 사라지는 것은 Ant Design의 message, 5초와 닫기 버튼과 두 줄 안쪽의 짧은 글은 IBM Carbon의 toast 문서를 따랐다
type ToastItem = { id: number; text: string }
const STAY_MS = 5000
const MAX_SHOWN = 3 // 그보다 많이 쌓이면 오래된 것부터 뺀다

function ToastProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<ToastItem[]>([])
  const nextId = useRef(1)
  const timers = useRef(new Map<number, number>())

  const close = useCallback((id: number) => {
    window.clearTimeout(timers.current.get(id))
    timers.current.delete(id)
    setList((current) => current.filter((one) => one.id !== id))
  }, [])

  const show = useCallback((text: string) => {
    const id = nextId.current++
    setList((current) => [{ id, text }, ...current].slice(0, MAX_SHOWN)) // 새 알림이 맨 위
    timers.current.set(id, window.setTimeout(() => close(id), STAY_MS))
  }, [close])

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
      {/* 늘 있는 알림 자리: 글이 생기면 스크린 리더가 읽는다 */}
      <div className="toasts" role="status">
        {list.map((one) => (
          <div key={one.id} className="toast">
            <span className="toast-text">{one.text}</span>
            <button type="button" className="link-button toast-close" onClick={() => close(one.id)}>닫기</button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export default ToastProvider
