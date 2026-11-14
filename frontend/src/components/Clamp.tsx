import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react"

// 긴 글은 몇 줄만 보이고 '더 보기'로 펼친다 (F22-f): 메모, 상담일지, 사례개념화처럼 길이를 알 수 없는 글이 목록을 밀어내지 않게.
// 정한 줄 수를 넘지 않는 글에는 버튼이 생기지 않는다. 인쇄에는 전부 찍힌다(접는 규칙이 화면용이다).
// 스크롤 상자나 흐려지는 끝 대신 버튼을 쓰는 것은 IBM Carbon의 넘치는 내용 문서('Show more' 버튼)를 따랐다.
// labelFor를 주면 글이 그 입력의 이름표가 된다(홈의 메모: 글을 눌러도 체크가 되고, 버튼은 이름표 밖에 놓인다)
function Clamp({ lines, className, labelFor, children }: { lines: number; className?: string; labelFor?: string; children: ReactNode }) {
  const text = useRef<HTMLElement | null>(null)
  const [open, setOpen] = useState(false)
  const [long, setLong] = useState(false)

  // 접힌 동안에만 잰다: 보이는 높이보다 내용이 길면 버튼을 보인다. 폭이 바뀌면(창 크기, 메뉴 접기) 다시 잰다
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
  const hold = (el: HTMLElement | null) => { text.current = el }
  return (
    <span className="clamp">
      {labelFor !== undefined
        ? <label ref={hold} htmlFor={labelFor} className={name} data-open={open} style={style}>{children}</label>
        : <span ref={hold} className={name} data-open={open} style={style}>{children}</span>}
      {(long || open) && (
        <button type="button" className="link-button clamp-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "접기" : "더 보기"}</button>
      )}
    </span>
  )
}

export default Clamp
