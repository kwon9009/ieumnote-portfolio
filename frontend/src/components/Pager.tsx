import type { RefObject } from "react"

// 페이지가 하나면 아무것도 그리지 않는다

// 처음, 끝, 지금 페이지 둘레의 번호. null은 '…' 자리다. 예: 1 … 8 9 10 11 12 … 49
function pageNumbers(page: number, count: number): (number | null)[] {
  let start = Math.max(1, Math.min(page - 2, count - 6))
  let end = Math.min(count - 2, start + 4)
  if (start === 2) {
    start = 1
  }
  if (end === count - 3) {
    end = count - 2
  }
  const middle = Array.from({ length: Math.max(0, end - start + 1) }, (_, i) => start + i)
  return [0, ...(start > 1 ? [null] : []), ...middle, ...(end < count - 2 ? [null] : []), count - 1]
}

function Pager({
  page,
  count,
  onPage,
  label,
  top,
}: {
  page: number // 0부터
  count: number // 페이지 수
  onPage: (page: number) => void
  label: string // 스크린 리더가 읽는 이름. 한 화면에 여럿 있을 수 있다
  // 목록의 맨 위. 페이지를 넘길 때 화면 밖에 있으면 스크롤하고 초점을 옮긴다
  top?: RefObject<HTMLElement | null>
}) {
  if (count <= 1) {
    return null
  }

  function go(next: number) {
    if (next < 0 || next >= count || next === page) {
      return
    }
    onPage(next)
    const head = top?.current
    if (head && head.getBoundingClientRect().top < 0) {
      head.scrollIntoView({ block: "start" })
      head.focus({ preventScroll: true })
    }
  }

  // disabled로 바꾸면 초점을 잃으므로 aria-disabled를 쓴다
  return (
    <nav className="pager" aria-label={label}>
      <button
        type="button"
        className="chip"
        aria-label="이전 쪽"
        aria-disabled={page === 0}
        onClick={() => go(page - 1)}
      >
        ‹
      </button>
      {pageNumbers(page, count).map((one, index) =>
        one === null ? (
          <span key={`gap-${index}`} className="pager-gap" aria-hidden="true">
            …
          </span>
        ) : (
          <button
            type="button"
            key={one}
            className="chip"
            aria-label={`${one + 1}쪽`}
            aria-current={one === page ? "page" : undefined}
            onClick={() => go(one)}
          >
            {one + 1}
          </button>
        ),
      )}
      <button
        type="button"
        className="chip"
        aria-label="다음 쪽"
        aria-disabled={page === count - 1}
        onClick={() => go(page + 1)}
      >
        ›
      </button>
    </nav>
  )
}

export default Pager
