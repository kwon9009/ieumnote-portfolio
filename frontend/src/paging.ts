// 쪽 나누기 계산 (F4-2) — 쪽 번호 부품(components/Pager)과 그것을 쓰는 화면이 같이 쓴다

// 쪽 수 — 줄이 없어도 1쪽 (빈 목록의 '지금 쪽'이 0이 되게)
export function pageCount(total: number, size: number): number {
  return Math.max(1, Math.ceil(total / size))
}

// 그 쪽의 줄. page는 0부터
export function pageSlice<T>(items: T[], page: number, size: number): T[] {
  return items.slice(page * size, (page + 1) * size)
}

// 주소의 ?page= (1부터) → 0부터. 숫자가 아니거나 1보다 작으면 첫 쪽 — 너무 큰 값은 쓰는 쪽이 쪽 수로 줄인다
export function pageParam(value: string | null): number {
  const page = Number(value)
  return Number.isInteger(page) && page >= 1 ? page - 1 : 0
}
