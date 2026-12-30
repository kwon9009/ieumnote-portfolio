
// 줄이 없어도 1페이지
export function pageCount(total: number, size: number): number {
  return Math.max(1, Math.ceil(total / size))
}

// page는 0부터
export function pageSlice<T>(items: T[], page: number, size: number): T[] {
  return items.slice(page * size, (page + 1) * size)
}

// 주소의 ?page=는 1부터, 돌려주는 값은 0부터
export function pageParam(value: string | null): number {
  const page = Number(value)
  return Number.isInteger(page) && page >= 1 ? page - 1 : 0
}
