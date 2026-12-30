import { useEffect, useRef, type ReactNode } from "react"

import { confirmLeave } from "../draft"

const FOCUSABLE =
  "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])"

// 잠금 창(SessionExpired, z-index 50)보다 아래에 뜨는 창
// <dialog>의 showModal()은 top layer에 올라가 잠금 창까지 덮으므로 쓰지 않는다
function Modal({
  labelledBy,
  onClose,
  onEscape,
  className,
  children,
}: {
  labelledBy: string // 창 제목의 id
  onClose: () => void
  onEscape?: () => void // 창 안에 열린 칸만 닫고 싶을 때 준다. 기본값은 onClose
  className?: string
  children: ReactNode
}) {
  const panel = useRef<HTMLDivElement>(null)
  const close = useRef(onClose)
  const escape = useRef(onEscape ?? onClose)
  useEffect(() => {
    close.current = onClose // 키 이벤트는 한 번만 등록하므로 최신 함수를 ref로 읽는다
    escape.current = onEscape ?? onClose
  })

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    panel.current?.focus()
    const overflow = document.body.style.overflow
    document.body.style.overflow = "hidden" // 뒤 화면이 스크롤되지 않게 한다
    function onKey(event: KeyboardEvent) {
      const root = panel.current
      if (!root || event.isComposing || document.querySelector(".relogin-backdrop")) {
        return // 한글 조합 중이거나 잠금 창이 떠 있으면 처리하지 않는다
      }
      const active = document.activeElement
      if (active instanceof HTMLElement && active.closest(".app-header .account")) {
        return // 사이드바의 알림, 잠금, 로그아웃 버튼은 창보다 위에 있어 따로 움직인다
      }
      if (event.key === "Escape" && event.defaultPrevented) {
        return // 알림 창이나 관리 창이 이 Esc로 이미 닫혔다
      }
      if (event.key === "Escape" && document.querySelector(".header-panel")) {
        return // 알림 창이나 관리 창이 열려 있으면 그 창을 먼저 닫는다
      }
      const inside = root.contains(active)
      if (event.key === "Escape") {
        if (inside || active === document.body) {
          event.preventDefault()
          if (confirmLeave()) {
            escape.current()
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
        opener.focus() // 창을 연 버튼으로 돌아간다
      }
    }
  }, [])

  return (
    // 안에서 누르고 바깥에서 뗀 경우에는 닫지 않도록 mousedown으로 판단한다
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && confirmLeave()) onClose()
      }}
    >
      <div
        ref={panel}
        className={className ? `modal ${className}` : "modal"}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        tabIndex={-1}
      >
        {children}
      </div>
    </div>
  )
}

export default Modal
