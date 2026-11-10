import { useCallback } from "react"
import { useLocation, useNavigate } from "react-router"

// '← 돌아가기'의 규칙 (F18-f, 결정 92): 브라우저의 '뒤로'(navigate(-1))가 아니라, 이 앱 안에서 거쳐 온 화면 가운데 지금 화면의 부모가 될 수 있는 화면으로 간다.
// 사용자 피드백(2026-11-10): 돌아가기가 뜬금없이 실적 내보내기나 학생 목록으로 갔다. 위쪽 메뉴에서 검사 시작으로 들어오면 결과 화면의 '뒤로'가 그 전에 보던 메뉴 화면(실적 내보내기)으로 갔고,
// 새로고침한 뒤엔 앞 화면을 몰라(location.key === "default") 무조건 학생 목록으로 갔다.
// 거쳐 온 화면은 sessionStorage에 적어 둔다(탭마다 따로, 새로고침해도 남는다). 거쳐 가는 화면(검사 시작, 응답 입력, 검사 모드, 코드, 기록지, 로그인)은 돌아갈 곳이 아니다.
// 바로 앞 화면이 부모가 아니면(실적 내보내기에서 학생을 열었을 때처럼) 기본 화면으로 간다. 학생 화면은 학생 목록, 결과 화면은 그 학생.
const KEY = "ieumnote.trail"
const MAX = 40
const TRANSIENT = [/^\/assess(\/class)?(\?|$)/, /^\/runs\/\d+\/(paper|take|code)(\?|$)/, /^\/login/, /^\/setup/, /^\/restore/, /^\/forms\//, /^\/students\/new(\?|$)/, /^\/go/, /^\/take/]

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
    // 저장소를 못 써도 돌아가기는 기본 화면으로 간다
  }
}

// 화면이 바뀔 때마다(AppLayout) 적는다. 같은 화면이 이어지면 한 번만
export function recordVisit(path: string) {
  const list = read()
  if (list[list.length - 1] !== path) {
    write([...list, path])
  }
}

// 화면이 다른 화면으로 바로 넘겨 보낸 경우(학생 화면 → 케이스 화면): 거쳐 간 적이 없는 것으로 — 돌아가기가 그 화면으로 갔다가 다시 넘겨지지 않게
export function dropVisit(path: string) {
  const list = read()
  if (list[list.length - 1] === path) {
    write(list.slice(0, -1))
  }
}

// 지금 화면 앞에 거쳐 온, 돌아갈 수 있는 화면. 바로 앞 화면이 parents 꼴이 아니면 null(기본 화면으로)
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

// 돌아가기 함수. parents: 이 화면의 부모가 될 수 있는 주소 꼴, fallback: 앞 화면을 모르거나 부모가 아닐 때 갈 곳
export function useGoBack(parents: RegExp[], fallback: string): (options?: { replace?: boolean }) => void {
  const navigate = useNavigate()
  const location = useLocation()
  return useCallback((options?: { replace?: boolean }) => {
    const current = location.pathname + location.search
    const target = previousStop(current, parents) ?? fallback
    const list = read()
    const at = list.lastIndexOf(target)
    write(at >= 0 ? list.slice(0, at + 1) : list.filter((path) => path !== current))   // 돌아간 화면까지로 줄인다 — 한 번 더 누르면 그 앞으로
    navigate(target, { replace: options?.replace === true })
  }, [navigate, location.pathname, location.search, parents, fallback])
}
