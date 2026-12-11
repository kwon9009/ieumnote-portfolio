import { useEffect } from "react"
import { useLocation } from "react-router"

// 화면마다 브라우저 탭의 제목 (F23-f). 전에는 모든 화면의 제목이 '이음노트' 하나였다.
// 근거: WCAG 2.2의 2.4.2 Page Titled(Level A) "Web pages have titles that describe topic or purpose."
// 그 해설은 주소 하나에서 화면만 바뀌는 앱을 따로 적는다: "the title of the page should also be changed dynamically to reflect the content or topic of the current view."
// 꼴은 W3C 기법 G88을 따른다: 화면의 주제를 먼저 적고(Example 1 "A title that lists the most important identifying information first"), 짧게, 그 뒤에 제품 이름.
// 화면의 이름은 메뉴와 화면 제목에 이미 있는 말을 쓴다. 학생의 기록 화면은 그 화면을 인쇄한 서류의 제목('상담 및 검사 기록')과 같다.
// 학생의 이름과 코드, 검사의 이름은 넣지 않는다(문서에 없어 직접 정했다): 탭의 제목은 브라우저의 방문 기록과 작업 표시줄에 남고, PDF로 저장할 때 파일 이름이 되며,
// 옆에 앉은 학생에게도 보인다. 학생이 보는 화면(검사 모드, 코드 입력)은 그 화면에 적힌 이름 '마음 체크인'만 적어 어떤 검사인지 드러나지 않게 한다.
// 사이의 글자는 붙임표다: PDF로 저장할 때 파일 이름에 그대로 쓸 수 있다(세로선은 파일 이름에 쓸 수 없는 글자다)
export const APP_NAME = "이음노트"

// 주소의 꼴과 화면 이름. 위에서부터 처음 맞는 줄을 쓴다(App.tsx의 주소 표와 같은 차례).
// 화면을 더하면 여기에도 한 줄 더한다. 맞는 줄이 없으면 제품 이름만 적힌다(e2e/audit.mjs가 화면마다 본다)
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

// 서류 화면(/exports)은 고른 서류의 이름을 적는다(고른 서류는 주소의 ?tab= 에 있고, 없으면 위 표의 나이스 업로드다).
// PDF로 저장할 때 파일 이름이 서류의 이름으로 시작한다. '상담기록과 확인서' 화면은 거기서 고른 서류(학생별 상담기록, 상담 사실 확인서)의 이름이다(e2e/audit.mjs가 견준다)
// Map에 둔다: 객체에 두고 주소의 값으로 꺼내면 객체에 원래 있는 이름(?tab=constructor)에서 글이 아닌 것이 나와 탭의 글이 깨진다 (F25-w에서 고침, e2e/icons.mjs가 본다)
const EXPORT_TITLES = new Map([
  ["ledger", "상담관리대장"], ["record", "학생별 상담기록"], ["certificate", "상담 사실 확인서"], ["results", "검사 결과"], ["summary", "실적 집계"],
])

// 그 주소의 탭 제목: "학생 목록 - 이음노트". 표에 없는 주소(없는 주소 화면)는 제품 이름만
export function pageTitle(pathname: string, search = ""): string {
  const chosen = pathname === "/exports" ? EXPORT_TITLES.get(new URLSearchParams(search).get("tab") ?? "") : undefined
  const name = chosen ?? TITLES.find(([pattern]) => pattern.test(pathname))?.[1]
  return name ? `${name} - ${APP_NAME}` : APP_NAME
}

// 주소가 바뀔 때마다 탭의 제목을 그 화면의 이름으로 바꾼다. App에서 한 번 부른다
export function usePageTitle() {
  const { pathname, search } = useLocation()
  useEffect(() => {
    document.title = pageTitle(pathname, search)
  }, [pathname, search])
}
