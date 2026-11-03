import { useEffect, useRef, type ReactNode } from "react"

import { confirmLeave } from "../draft"

const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])"

// 화면 위에 뜨는 창 (F1 — 월간 일정의 날짜 창, 피드백 ④). 잠금 · 만료 창(SessionExpired, z-index 50)보다 아래(40)에 그려 잠그면 이 창도 같이 가려진다 —
// 네이티브 <dialog>.showModal()은 맨 위 층(top layer)에 올라가 잠금 창까지 덮으므로 쓰지 않는다. 잠금 · 만료 창이 떠 있는 동안엔 키를 받지 않는다.
// Esc · 바깥 누르기 · '닫기'로 닫히고(안의 양식에 적던 글이 있으면 Esc · 바깥 누르기는 먼저 묻는다 — draft.ts), 열린 동안 Tab은 창 안에서만 돈다(지운 줄의 단추처럼 초점이 빈 곳으로 떨어져도 다시 창 안으로). 닫으면 연 자리로 초점을 돌려준다
function Modal({ labelledBy, onClose, onEscape, className, children }: {
  labelledBy: string // 창 제목의 id — 낭독기가 창 이름으로 읽는다
  onClose: () => void
  onEscape?: () => void // Esc — 창 안에 열린 칸(일정 추가)이 있으면 그 칸만 닫게. 비우면 onClose
  className?: string
  children: ReactNode
}) {
  const panel = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  const escape = useRef(onEscape ?? onClose)
  useEffect(() => {
    close.current = onClose // 키 처리기는 한 번만 붙이므로 최신 함수를 ref로 본다
    escape.current = onEscape ?? onClose
  })

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    panel.current?.focus()
    const overflow = document.body.style.overflow
    document.body.style.overflow = "hidden" // 창이 떠 있는 동안 뒤 화면이 굴러가지 않게
    function onKey(event: KeyboardEvent) {
      const root = panel.current
      if (!root || event.isComposing || document.querySelector(".relogin-backdrop")) {
        return // 한글 조합 중이거나 잠금 · 만료 창이 떠 있으면 가로채지 않는다
      }
      const active = document.activeElement
      if (active instanceof HTMLElement && active.closest(".app-header .account")) {
        return // 머리말의 알림 · 잠금 · 로그아웃은 창(z 40)보다 위에서 따로 움직인다 — 그 안의 Tab · Esc는 가로채지 않는다 (F2)
      }
      if (event.key === "Escape" && event.defaultPrevented) {
        return // 헤더 창이 이 Esc로 이미 닫혔다(키보드로 헤더 창을 먼저 열면 그 창의 처리기가 먼저 돈다) — 날짜 창 · 쓰던 일정은 그대로
      }
      if (event.key === "Escape" && document.querySelector(".header-panel")) {
        return // 헤더 창(알림 · 관리)이 열려 있으면 Esc는 그 창부터 닫는다 (AlertsMenu · ManageMenu, F5-2b)
      }
      const inside = root.contains(active)
      if (event.key === "Escape") {
        if (inside || active === document.body) {
          event.preventDefault()
          if (confirmLeave()) {
            escape.current() // 적던 글이 있으면 먼저 묻는다 (결정 69, draft.ts)
          }
        }
      } else if (event.key === "Tab") {
        const items = [...root.querySelectorAll<HTMLElement>(FOCUSABLE)]
        if (items.length === 0) {
          event.preventDefault()
          root.focus()
          return
        }
        const first = items[0]
        const last = items[items.length - 1]
        if (!inside || active === root) {
          event.preventDefault()
          ;(event.shiftKey ? last : first).focus()
        } else if (event.shiftKey && active === first) {
          event.preventDefault()
          last.focus()
        } else if (!event.shiftKey && active === last) {
          event.preventDefault()
          first.focus()
        }
      }
    }
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("keydown", onKey)
      document.body.style.overflow = overflow
      if (opener && opener !== document.body && opener.isConnected) {
        opener.focus() // 연 자리로 — 키보드로 연 사람이 같은 자리에서 이어 간다
      }
    }
  }, [])

  return (
    // 바깥(어두운 바탕)을 누르면 닫힌다 — 창 안에서 누르기 시작해 바깥에서 뗀 것은 닫지 않게 mousedown의 대상을 본다
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && confirmLeave()) onClose() }}>
      <div ref={panel} className={className ? `modal ${className}` : "modal"} role="dialog" aria-modal="true" aria-labelledby={labelledBy} tabIndex={-1}>
        {children}
      </div>
    </div>
  )
}

export default Modal
