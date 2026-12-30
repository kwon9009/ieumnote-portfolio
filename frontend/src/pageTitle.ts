import { useEffect } from "react"
import { useLocation } from "react-router"

// 화면마다 브라우저 탭의 제목을 바꾼다(WCAG 2.2의 2.4.2)
export const APP_NAME = "이음노트"

// 위에서부터 처음 맞는 줄을 쓴다. 화면을 더하면 여기에도 더한다
const TITLES: [RegExp, string][] = [
  [/^\/login$/, "로그인"],
  [/^\/setup$/, "첫 상담사 등록"],
  [/^\/restore$/, "백업 파일에서 복원"],
  [/^\/go$/, "마음 체크인"],
  [/^\/take$/, "마음 체크인"],
  [/^\/runs\/[^/]+\/take$/, "마음 체크인"],
  [/^\/$/, "홈"],
  [/^\/schedule$/, "일정"],
  [/^\/students$/, "학생 목록"],
  [/^\/students\/new$/, "학생 등록"],
  [/^\/students\/[^/]+$/, "상담 및 검사 기록"],
  [/^\/cases\/[^/]+$/, "상담 및 검사 기록"],
  [/^\/assess$/, "개인 검사"],
  [/^\/assess\/class$/, "학급 검사"],
  [/^\/external$/, "외부 검사 결과"],
  [/^\/forms\/drawing\/[^/]+$/, "그림검사 기록지"],
  [/^\/class\/[^/]+$/, "학급 실시"],
  [/^\/runs\/[^/]+$/, "검사 결과"],
  [/^\/runs\/[^/]+\/code$/, "다른 기기에서 실시"],
  [/^\/runs\/[^/]+\/paper$/, "응답 입력"],
  [/^\/notes\/[^/]+\/transcript$/, "축어록"],
  [/^\/exports$/, "나이스 업로드"],
  [/^\/settings$/, "설정"],
  [/^\/me$/, "내 정보"],
  [/^\/assessments$/, "검사 관리"],
  [/^\/assessments\/new$/, "검사 등록"],
  [/^\/assessments\/[^/]+$/, "검사 관리"],
  [/^\/planned$/, "준비 중인 기능"],
]

// 서류 화면은 고른 서류의 이름을 쓴다(PDF로 저장할 때 파일 이름이 된다)
const EXPORT_TITLES = new Map([
  ["ledger", "상담관리대장"],
  ["record", "학생별 상담기록"],
  ["certificate", "상담 사실 확인서"],
  ["results", "검사 결과"],
  ["summary", "실적 집계"],
])

// 예: "학생 목록 - 이음노트"
export function pageTitle(pathname: string, search = ""): string {
  const chosen =
    pathname === "/exports"
      ? EXPORT_TITLES.get(new URLSearchParams(search).get("tab") ?? "")
      : undefined
  const name = chosen ?? TITLES.find(([pattern]) => pattern.test(pathname))?.[1]
  return name ? `${name} - ${APP_NAME}` : APP_NAME
}

export function usePageTitle() {
  const { pathname, search } = useLocation()
  useEffect(() => {
    document.title = pageTitle(pathname, search)
  }, [pathname, search])
}
