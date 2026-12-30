import { useCallback } from "react"
import { useLocation, useNavigate } from "react-router"

// 돌아가기 버튼. 브라우저의 뒤로 가기가 아니라, 앱에서 거쳐 온 화면 가운데 지금 화면의 부모가 될 수 있는 화면으로 간다
// 바로 앞 화면이 부모가 아니면 정해 둔 기본 화면으로 간다
const KEY = "ieumnote.trail"
const MAX = 40
const TRANSIENT = [
  /^\/assess(\/class)?(\?|$)/,
  /^\/runs\/\d+\/(paper|take|code)(\?|$)/,
  /^\/login/,
  /^\/setup/,
  /^\/restore/,
  /^\/forms\//,
  /^\/students\/new(\?|$)/,
  /^\/go/,
  /^\/take/,
]

export const HOME = /^\/(\?|$)/
export const STUDENT_LIST = /^\/students(\?|$)/
export const STUDENT = /^\/students\/\d+(\?|$)/
export const CASE = /^\/cases\/\d+(\?|$)/
export const RESULT = /^\/runs\/\d+(\?|$)/
export const SCHEDULE = /^\/schedule(\?|$)/
export const CLASS_SESSION = /^\/class\/\d+(\?|$)/

function read(): string[] {
  try {
    const raw = sessionStorage.getItem(KEY)
    const list: unknown = raw ? JSON.parse(raw) : []
    return Array.isArray(list) ? list.filter((one): one is string => typeof one === "string") : []
  } catch {
    return []
  }
}

function write(list: string[]) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(list.slice(-MAX)))
  } catch {
    // 기록하지 못하면 기본 화면으로 돌아간다
  }
}

export function recordVisit(path: string) {
  const list = read()
  if (list[list.length - 1] !== path) {
    write([...list, path])
  }
}

// 다른 화면으로 바로 넘겨 보낸 화면은 기록에서 뺀다
export function dropVisit(path: string) {
  const list = read()
  if (list[list.length - 1] === path) {
    write(list.slice(0, -1))
  }
}

// 바로 앞 화면이 parents에 없으면 null
export function previousStop(current: string, parents: RegExp[]): string | null {
  const list = read()
  for (let index = list.length - 1; index >= 0; index -= 1) {
    const path = list[index]
    if (path === current || TRANSIENT.some((rule) => rule.test(path))) {
      continue
    }
    return parents.some((rule) => rule.test(path)) ? path : null
  }
  return null
}

export function useGoBack(
  parents: RegExp[],
  fallback: string,
): (options?: { replace?: boolean }) => void {
  const navigate = useNavigate()
  const location = useLocation()
  return useCallback(
    (options?: { replace?: boolean }) => {
      const current = location.pathname + location.search
      const target = previousStop(current, parents) ?? fallback
      const list = read()
      const at = list.lastIndexOf(target)
      // 돌아간 화면 뒤의 기록은 지운다
      write(at >= 0 ? list.slice(0, at + 1) : list.filter((path) => path !== current))
      navigate(target, { replace: options?.replace === true })
    },
    [navigate, location.pathname, location.search, parents, fallback],
  )
}
