import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent as LinkClick } from "react"
import { Link, useLocation } from "react-router"

// 왼쪽 메뉴 (F25-f, 결정 146): 두 단계다. 맨 위에는 링크(홈, 일정, 설정)와 묶음(학생, 검사, 서류)이 섞여 있고, 묶음을 누르면 그 아래 화면들이 펼쳐진다.
// 따른 문서:
// - KRDS 사이드 메뉴: "메뉴의 계층 구조는 최대 2개 수준까지 사용한다.", "하위 수준 메뉴 표시에 확장 가능한 영역을 사용하는 방안을 고려한다.",
//   지금 화면의 링크에는 aria-current="page", 묶음의 펼침 상태는 aria-expanded, 접힌 묶음의 링크에는 보조 기술이 닿지 않게(hidden)
// - IBM Carbon UI shell left panel: "Both links and sub-menus can be used in the side-nav and may be mixed together.",
//   "Sub-menus are denoted with a chevron and expand when clicked, pushing the other items down in the panel."
// 묶음은 처음에 모두 펼쳐져 있다(창이 낮아 메뉴가 넘치면 서류만 접어 둔다). 접은 묶음은 이 브라우저에 기억하고, 그 묶음의 화면에 들어가면 펼쳐 보인다(나가면 다시 접힌다).
// 메뉴가 창보다 길어 굴러갈 때는 지금 화면의 묶음이, 묶음을 눌러 펼쳤을 때는 그 묶음이 메뉴 안에 보이게 메뉴가 굴러간다(아래 reveal, F25-w).
// 메뉴를 접었을 때(그림만 보이는 폭)는 묶음의 그림을 누르면 하위 메뉴가 그 옆에 창으로 뜬다. 알림 창, 관리 창과 같은 틀이고 한 번에 하나만 열린다(AppLayout)
export type NavGroupKey = "students" | "tests" | "docs"

type Leaf = {
  key: string
  to: string
  label: string
  on: (path: string, tab: string | null) => boolean // 이 주소가 이 메뉴의 화면인가. 주소에서 들어가는 안쪽 화면(케이스, 학급 실시 현황)도 그 메뉴로 친다
}
type Group = { key: NavGroupKey; label: string; items: Leaf[] }

// 서류 묶음의 화면들은 주소 하나(/exports)를 함께 쓴다. 고른 서류는 주소의 ?tab= 에 있고, 값이 없거나 모르는 값이면 나이스 업로드다.
// 화면의 제목은 여기 적은 메뉴의 이름과 같다 (F25-w, 결정 161): 이름을 바꾸면 그 화면의 제목과 pageTitle.ts도 함께 바꾼다(backend/tests/test_screen_names.py가 견준다)
const DOC_TABS = ["ledger", "record", "certificate", "results", "summary"]
const onDocs = (...tabs: string[]) => (path: string, tab: string | null) => path === "/exports" && tabs.includes(tab ?? "")

const MENU: (Leaf | Group)[] = [
  { key: "home", to: "/", label: "홈", on: (path) => path === "/" },
  { key: "schedule", to: "/schedule", label: "일정", on: (path) => path === "/schedule" },
  {
    key: "students", label: "학생", items: [
      // 학생 화면과 케이스 화면은 학생 목록에서 들어가는 화면이라 그 메뉴를 켜 둔다 (F22-e)
      { key: "student-list", to: "/students", label: "학생 목록", on: (path) => path === "/students" || (path.startsWith("/students/") && path !== "/students/new") || path.startsWith("/cases/") },
      { key: "student-new", to: "/students/new", label: "학생 등록", on: (path) => path === "/students/new" },
    ],
  },
  {
    key: "tests", label: "검사", items: [
      { key: "assess", to: "/assess", label: "개인 검사", on: (path) => path === "/assess" },
      { key: "assess-class", to: "/assess/class", label: "학급 검사", on: (path) => path === "/assess/class" || path.startsWith("/class/") },
      { key: "external", to: "/external", label: "외부 검사 결과", on: (path) => path === "/external" },
      { key: "assessments", to: "/assessments", label: "검사 관리", on: (path) => path === "/assessments" || path.startsWith("/assessments/") },
    ],
  },
  {
    key: "docs", label: "서류", items: [
      { key: "docs-neis", to: "/exports", label: "나이스 업로드", on: (path, tab) => path === "/exports" && !DOC_TABS.includes(tab ?? "") },
      { key: "docs-ledger", to: "/exports?tab=ledger", label: "상담관리대장", on: onDocs("ledger") },
      { key: "docs-record", to: "/exports?tab=record", label: "상담기록과 확인서", on: onDocs("record", "certificate") },
      { key: "docs-results", to: "/exports?tab=results", label: "검사 결과", on: onDocs("results") },
      { key: "docs-summary", to: "/exports?tab=summary", label: "실적 집계", on: onDocs("summary") },
    ],
  },
  { key: "settings", to: "/settings", label: "설정", on: (path) => path === "/settings" },
]

const GROUPS_KEY = "ieumnote.navgroups" // 접어 둔 묶음의 이름들. 이 브라우저에 기억한다

// 모두 펼친 메뉴가 굴리지 않고 들어가는 창 높이(px): 마우스를 쓰는 PC와 손가락으로 누르는 기기(줄이 44px). 메뉴의 줄 높이(index.css)나 줄 수를 바꾸면 함께 바꾼다(e2e/icons.mjs가 잰다)
const FITS_ALL = { fine: 940, coarse: 1050 }

// 처음에 접어 둘 묶음. 사용자가 접거나 편 기록이 있으면 그대로 따른다.
// 기록이 없으면 KRDS 사이드 메뉴의 기준대로다: "만약 모든 수준의 메뉴를 표시하였을 때 목록이 사이드 메뉴 영역을 벗어나지 않으며 간결하다면 기본으로 모든 메뉴가 보이도록 표현할 수 있다."
// 창이 낮아 벗어나면 가끔 쓰는 서류만 접어 둔다(날마다 쓰는 학생과 검사는 펼친 채로)
function savedCollapsed(): NavGroupKey[] {
  let raw: unknown = null
  try {
    raw = JSON.parse(localStorage.getItem(GROUPS_KEY) ?? "null")
  } catch {
    raw = null // 저장소를 못 쓰거나 값이 깨졌으면 기록이 없는 것으로 본다
  }
  if (Array.isArray(raw)) {
    return MENU.flatMap((one) => ("items" in one && raw.includes(one.key) ? [one.key] : []))
  }
  const fits = window.innerHeight >= (window.matchMedia("(pointer: coarse)").matches ? FITS_ALL.coarse : FITS_ALL.fine)
  return fits ? [] : ["docs"]
}

// 메뉴가 창보다 길어 굴러갈 때, 그 줄이 든 묶음(이름 줄과 그 아래 줄 모두)이 메뉴 안에 보이게 메뉴만 굴린다 (F25-w).
// 서류 화면의 탭 줄을 없앤 뒤로는 메뉴가 서류 사이를 오가는 하나뿐인 길인데, 노트북 높이의 창(1536x730, 1366x650)에서는 서류의 줄 다섯이 모두 메뉴 아래로 숨어 있었다.
// 따른 문서는 위와 같은 KRDS 사이드 메뉴다: "긴 계층 구조를 한 번에 표시할 경우 정보가 복잡해지며 사용자가 뷰포트 바깥에 제공된 링크를 놓칠 수 있다."
// 굴리는 방법은 그 문서에 없어 직접 정했다: 이미 보이면 그대로 두고, 가려져 있으면 보일 만큼만 옮긴다. 묶음이 메뉴보다 길면 그 줄만 보이게 한다.
// 화면은 굴리지 않는다: scrollIntoView는 메뉴 밖의 화면까지 굴릴 수 있어 쓰지 않고 메뉴의 scrollTop만 옮긴다 (e2e/icons.mjs가 본다)
function reveal(nav: HTMLElement | null, row: HTMLElement | null | undefined) {
  if (!nav || !row) {
    return
  }
  const frame = nav.getBoundingClientRect()
  const group = row.closest(".nav-group")?.getBoundingClientRect()
  const target = group && group.height <= frame.height ? group : row.getBoundingClientRect()
  if (target.height === 0) {
    return // 접힌 묶음 안의 줄처럼 그려지지 않은 것은 자리가 없다
  }
  if (target.bottom > frame.bottom) {
    nav.scrollTop += Math.ceil(target.bottom - frame.bottom)
  } else if (target.top < frame.top) {
    nav.scrollTop -= Math.ceil(frame.top - target.top)
  }
}

function NavMenu({ navOpen, flyout, onFlyout, onLeave }: {
  navOpen: boolean // 메뉴를 펼쳤는가. 접으면 그림만 보인다
  flyout: NavGroupKey | null // 접힌 메뉴에서 하위 메뉴 창을 띄운 묶음
  onFlyout: (key: NavGroupKey | null) => void
  onLeave: (event: LinkClick<HTMLAnchorElement>) => void // 적던 글이 있으면 떠나기 전에 묻는다
}) {
  const { pathname, search } = useLocation()
  const tab = new URLSearchParams(search).get("tab")
  const [collapsed, setCollapsed] = useState<NavGroupKey[]>(savedCollapsed)
  const current = MENU.find((one): one is Group => "items" in one && one.items.some((leaf) => leaf.on(pathname, tab)))?.key ?? null // 지금 화면이 든 묶음
  const [closedHere, setClosedHere] = useState<NavGroupKey | null>(null) // 지금 화면이 든 묶음을 사용자가 접었는가
  const [seen, setSeen] = useState(current)
  if (seen !== current) {
    setSeen(current)
    setClosedHere(null) // 다른 묶음의 화면으로 옮기면 그 묶음을 펼쳐 보인다
  }
  const heads = useRef<Partial<Record<NavGroupKey, HTMLButtonElement | null>>>({})
  const panel = useRef<HTMLUListElement>(null)
  const box = useRef<HTMLElement>(null) // 메뉴 상자. 목록이 창보다 길면 이 안에서 굴러간다
  const [opened, setOpened] = useState<{ key: NavGroupKey } | null>(null) // 사용자가 방금 눌러 펼친 묶음. 누를 때마다 새 값이라 같은 묶음을 다시 펼쳐도 아래 효과가 돈다
  const floating = navOpen ? null : flyout

  const isOpen = (key: NavGroupKey) => (key === current ? closedHere !== key : !collapsed.includes(key))

  function toggle(key: NavGroupKey) {
    const open = isOpen(key)
    const next = open ? [...collapsed.filter((one) => one !== key), key] : collapsed.filter((one) => one !== key)
    setCollapsed(next)
    setClosedHere(open && key === current ? key : null)
    if (!open) {
      setOpened({ key })
    }
    try {
      localStorage.setItem(GROUPS_KEY, JSON.stringify(next))
    } catch {
      // 못 적어도 이번 화면에서는 바뀐다
    }
  }

  // 화면을 옮기면(주소로 들어와도) 지금 화면의 묶음이 메뉴 안에 보이게 한다. 메뉴를 접었다 펴도 다시 본다.
  // 메뉴 상자의 크기가 바뀔 때도 다시 본다: 아래의 이름 버튼은 로그인한 사람을 불러온 뒤에 생겨 메뉴가 그만큼 줄고(처음 한 번만 보면 마지막 줄들이 다시 가려진다), 창 크기를 바꿔도 그렇다
  useLayoutEffect(() => {
    const nav = box.current
    if (!nav) {
      return
    }
    const show = () => reveal(nav, nav.querySelector<HTMLElement>('a[aria-current="page"]'))
    show()
    const watcher = new ResizeObserver(show)
    watcher.observe(nav)
    return () => watcher.disconnect()
  }, [pathname, tab, navOpen])

  // 묶음의 이름 줄을 눌러 펼치면 그 아래 줄들이 메뉴 안에 보이게 한다
  useLayoutEffect(() => {
    if (opened) {
      reveal(box.current, heads.current[opened.key])
    }
  }, [opened])

  // 하위 메뉴 창의 자리: 누른 그림의 높이에서 시작하고, 화면 아래로 넘치면 위로 올린다
  useLayoutEffect(() => {
    const head = floating === null ? null : heads.current[floating]
    const box = panel.current
    if (!head || !box) {
      return
    }
    const top = Math.max(12, Math.min(head.getBoundingClientRect().top, window.innerHeight - box.offsetHeight - 12))
    box.style.top = `${top}px`
  }, [floating])

  // 하위 메뉴 창은 Esc, 바깥 누르기로 닫힌다(알림 창, 관리 창과 같게). 초점은 누른 그림으로 돌아간다
  useEffect(() => {
    if (floating === null) {
      return
    }
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node
      if (!panel.current?.contains(target) && !heads.current[floating as NavGroupKey]?.contains(target)) {
        onFlyout(null)
      }
    }
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.isComposing || document.querySelector(".relogin-backdrop")) {
        return // 잠금 창이나 만료 창이 떠 있으면 가로채지 않는다
      }
      const head = heads.current[floating as NavGroupKey]
      const active = document.activeElement
      const inModal = active instanceof Element && active.closest(".modal") !== null // 날짜 창은 이 창이 떠 있으면 Esc를 양보한다(Modal.tsx)
      if (panel.current?.contains(active) || active === head || active === document.body || inModal) {
        event.preventDefault()
        onFlyout(null)
        if (!inModal) {
          head?.focus()
        }
      }
    }
    document.addEventListener("mousedown", onPointerDown)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("mousedown", onPointerDown)
      document.removeEventListener("keydown", onKey)
    }
  }, [floating, onFlyout])

  // 링크 한 줄. 맨 위 링크는 그림(data-nav)과 풍선 글(title)이 있고, 하위 링크는 들여쓴 글자만이다
  function link(leaf: Leaf, top: boolean) {
    const on = leaf.on(pathname, tab)
    return (
      <li key={leaf.key}>
        <Link
          to={leaf.to}
          className={on ? "active" : undefined}
          aria-current={on ? "page" : undefined}
          data-nav={top ? leaf.key : undefined}
          title={top ? leaf.label : undefined}
          onClick={(event) => {
            onLeave(event)
            if (!event.defaultPrevented && floating !== null) {
              onFlyout(null) // 서류에서 다른 서류로 갈 때는 주소의 앞부분(/exports)이 같아 창이 저절로 닫히지 않는다
            }
          }}
        >
          <span className="nav-label">{leaf.label}</span>
        </Link>
      </li>
    )
  }

  return (
    <nav ref={box} className="app-nav" aria-label="주 메뉴">  {/* 이름: 홈에 페이지 번호(nav)가 여럿이라 낭독기 목록에서 구별되게 (F4-2) */}
      <ul>
        {MENU.map((one) => {
          if (!("items" in one)) {
            return link(one, true)
          }
          const shown = navOpen ? isOpen(one.key) : flyout === one.key
          const sub = `nav-sub-${one.key}`
          return (
            <li key={one.key} className="nav-group">
              {/* 묶음의 이름 줄: 누르면 아래가 펼쳐지고 접힌다. 접혀 있거나 메뉴가 접힌 폭일 때 지금 화면이 이 묶음에 있으면 이 줄을 켜 둔다 */}
              <button
                ref={(el) => { heads.current[one.key] = el }}
                type="button"
                className="link-button nav-group-head"
                data-nav={one.key}
                data-current={current === one.key && !(navOpen && shown)}
                title={one.label}
                aria-expanded={shown}
                aria-controls={sub}
                onClick={() => (navOpen ? toggle(one.key) : onFlyout(flyout === one.key ? null : one.key))}
              >
                <span className="nav-label">{one.label}</span>
              </button>
              <ul ref={floating === one.key ? panel : undefined} id={sub} className={floating === one.key ? "nav-sub header-panel nav-flyout" : "nav-sub"} aria-label={one.label} hidden={!shown}>
                {floating === one.key && <li className="nav-flyout-title" aria-hidden="true">{one.label}</li>}
                {one.items.map((leaf) => link(leaf, false))}
              </ul>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}

export default NavMenu
