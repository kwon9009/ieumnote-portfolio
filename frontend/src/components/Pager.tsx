import type { RefObject } from "react"

// 쪽 나누기 (F4-2, 사용자 피드백 2026-10-28 — 가상 학생 600명을 넣으니 홈이 화면 25장 길이): 긴 목록은 한 쪽씩, 아래에 쪽 번호.
// 홈 담당 학생 · 학생 목록 · 메모 · 알림 내역 · 지난 일정이 같이 쓴다. 쪽이 하나뿐이면 아무것도 그리지 않는다. 쪽 계산은 paging.ts

// 보일 쪽 번호: 처음 · 끝 · 지금 쪽 둘레 다섯, 건너뛴 자리는 null('…'). 49쪽의 10쪽이면 1 … 8 9 10 11 12 … 49.
// '…'이 한 쪽만 가리게 되면 그 쪽 번호를 그대로 놓는다 — 8쪽의 1쪽이면 1 … 8 대신 1 2 3 4 5 6 7 8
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

function Pager({ page, count, onPage, label, top }: {
  page: number // 지금 쪽 (0부터)
  count: number // 쪽 수
  onPage: (page: number) => void
  label: string // 낭독기가 읽는 이름 — 한 화면에 쪽 번호가 여럿이라 무엇의 쪽인지 (예: '담당 학생 쪽')
  top?: RefObject<HTMLElement | null> // 쪽을 넘길 때 이 목록의 머리가 화면 위로 지나가 있으면 거기로 올리고 초점도 옮긴다(tabIndex -1인 상자) — 긴 표의 맨 아래에서 넘긴 경우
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
      head.focus({ preventScroll: true }) // 누른 쪽 번호는 이제 화면 밖 — 키보드 · 낭독기 사용자가 새 쪽의 처음에서 이어 가게
    }
  }

  // 처음 · 끝 쪽에서 '이전' · '다음'은 disabled 대신 aria-disabled — 누른 단추가 막히면서 초점이 화면 맨 위로 사라지지 않게
  return (
    <nav className="pager" aria-label={label}>
      <button type="button" className="chip" aria-label="이전 쪽" aria-disabled={page === 0} onClick={() => go(page - 1)}>‹</button>
      {pageNumbers(page, count).map((one, index) => (one === null
        ? <span key={`gap-${index}`} className="pager-gap" aria-hidden="true">…</span>
        : (
          <button type="button" key={one} className="chip" aria-label={`${one + 1}쪽`} aria-current={one === page ? "page" : undefined} onClick={() => go(one)}>
            {one + 1}
          </button>
        )))}
      <button type="button" className="chip" aria-label="다음 쪽" aria-disabled={page === count - 1} onClick={() => go(page + 1)}>›</button>
    </nav>
  )
}

export default Pager
