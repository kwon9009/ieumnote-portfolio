import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react"

// 긴 글은 lines만큼만 보여 주고 '더 보기'로 펼친다. 인쇄할 때는 전부 나온다
// labelFor를 주면 글이 그 입력의 label이 된다(홈의 메모)
function Clamp({
  lines,
  className,
  labelFor,
  children,
}: {
  lines: number
  className?: string
  labelFor?: string
  children: ReactNode
}) {
  const text = useRef<HTMLElement | null>(null)
  const [open, setOpen] = useState(false)
  const [long, setLong] = useState(false)

  // 접힌 동안에만 잰다. 폭이 바뀌면 다시 잰다
  useEffect(() => {
    const el = text.current
    if (el === null || open) {
      return
    }
    const watcher = new ResizeObserver(() => setLong(el.scrollHeight > el.clientHeight + 1))
    watcher.observe(el)
    return () => watcher.disconnect()
  }, [open, children])

  const name = className ? `clamp-text ${className}` : "clamp-text"
  const style: CSSProperties | undefined = open ? undefined : { WebkitLineClamp: lines }
  const hold = (el: HTMLElement | null) => {
    text.current = el
  }
  return (
    <span className="clamp">
      {labelFor !== undefined ? (
        <label ref={hold} htmlFor={labelFor} className={name} data-open={open} style={style}>
          {children}
        </label>
      ) : (
        <span ref={hold} className={name} data-open={open} style={style}>
          {children}
        </span>
      )}
      {(long || open) && (
        <button
          type="button"
          className="link-button clamp-toggle"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? "접기" : "더 보기"}
        </button>
      )}
    </span>
  )
}

export default Clamp
