import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent as LinkClick } from "react"
import { Link, useLocation } from "react-router"

export type NavGroupKey = "students" | "tests" | "docs"

type Leaf = {
  key: string
  to: string
  label: string
  // 이 메뉴의 화면인지. 메뉴에 없는 안쪽 화면(케이스, 학급 현황)도 속한 메뉴로 친다
  on: (path: string, tab: string | null) => boolean
}
type Group = { key: NavGroupKey; label: string; items: Leaf[] }

// 서류 화면은 주소가 모두 /exports이고 ?tab=으로 구분한다. 값이 없거나 모르는 값이면 나이스 업로드
// 이름을 바꾸면 화면의 제목과 pageTitle.ts도 바꾼다(tests/test_screen_names.py에서 확인한다)
const DOC_TABS = ["ledger", "record", "certificate", "results", "summary"]
const onDocs =
  (...tabs: string[]) =>
  (path: string, tab: string | null) =>
    path === "/exports" && tabs.includes(tab ?? "")

const MENU: (Leaf | Group)[] = [
  { key: "home", to: "/", label: "홈", on: (path) => path === "/" },
  { key: "schedule", to: "/schedule", label: "일정", on: (path) => path === "/schedule" },
  {
    key: "students",
    label: "학생",
    items: [
      // 학생 화면과 케이스 화면도 학생 목록에 속한다
      {
        key: "student-list",
        to: "/students",
        label: "학생 목록",
        on: (path) =>
          path === "/students" ||
          (path.startsWith("/students/") && path !== "/students/new") ||
          path.startsWith("/cases/"),
      },
      {
        key: "student-new",
        to: "/students/new",
        label: "학생 등록",
        on: (path) => path === "/students/new",
      },
    ],
  },
  {
    key: "tests",
    label: "검사",
    items: [
      { key: "assess", to: "/assess", label: "개인 검사", on: (path) => path === "/assess" },
      {
        key: "assess-class",
        to: "/assess/class",
        label: "학급 검사",
        on: (path) => path === "/assess/class" || path.startsWith("/class/"),
      },
      {
        key: "external",
        to: "/external",
        label: "외부 검사 결과",
        on: (path) => path === "/external",
      },
      {
        key: "assessments",
        to: "/assessments",
        label: "검사 관리",
        on: (path) => path === "/assessments" || path.startsWith("/assessments/"),
      },
    ],
  },
  {
    key: "docs",
    label: "서류",
    items: [
      {
        key: "docs-neis",
        to: "/exports",
        label: "나이스 업로드",
        on: (path, tab) => path === "/exports" && !DOC_TABS.includes(tab ?? ""),
      },
      {
        key: "docs-ledger",
        to: "/exports?tab=ledger",
        label: "상담관리대장",
        on: onDocs("ledger"),
      },
      {
        key: "docs-record",
        to: "/exports?tab=record",
        label: "상담기록과 확인서",
        on: onDocs("record", "certificate"),
      },
      {
        key: "docs-results",
        to: "/exports?tab=results",
        label: "검사 결과",
        on: onDocs("results"),
      },
      {
        key: "docs-summary",
        to: "/exports?tab=summary",
        label: "실적 집계",
        on: onDocs("summary"),
      },
    ],
  },
  { key: "settings", to: "/settings", label: "설정", on: (path) => path === "/settings" },
]

const GROUPS_KEY = "ieumnote.navgroups" // 접어 둔 묶음

// 메뉴를 모두 펼쳐도 스크롤이 생기지 않는 창 높이(px). 터치 기기는 줄이 더 높다
// 줄 높이나 줄 수를 바꾸면 함께 고친다(e2e/icons.mjs에서 확인한다)
const FITS_ALL = { fine: 940, coarse: 1050 }

// 접거나 편 기록이 없으면 모두 펼치고, 창이 낮으면 서류만 접는다
function savedCollapsed(): NavGroupKey[] {
  let raw: unknown = null
  try {
    raw = JSON.parse(localStorage.getItem(GROUPS_KEY) ?? "null")
  } catch {
    raw = null
  }
  if (Array.isArray(raw)) {
    return MENU.flatMap((one) => ("items" in one && raw.includes(one.key) ? [one.key] : []))
  }
  const fits =
    window.innerHeight >=
    (window.matchMedia("(pointer: coarse)").matches ? FITS_ALL.coarse : FITS_ALL.fine)
  return fits ? [] : ["docs"]
}

// 메뉴가 창보다 길 때 row가 속한 묶음이 보이도록 메뉴만 스크롤한다
// scrollIntoView는 화면 전체를 스크롤할 수 있어 쓰지 않는다
function reveal(nav: HTMLElement | null, row: HTMLElement | null | undefined) {
  if (!nav || !row) {
    return
  }
  const frame = nav.getBoundingClientRect()
  const group = row.closest(".nav-group")?.getBoundingClientRect()
  const target = group && group.height <= frame.height ? group : row.getBoundingClientRect()
  if (target.height === 0) {
    return // 접힌 묶음 안에 있어 그려지지 않은 줄
  }
  if (target.bottom > frame.bottom) {
    nav.scrollTop += Math.ceil(target.bottom - frame.bottom)
  } else if (target.top < frame.top) {
    nav.scrollTop -= Math.ceil(frame.top - target.top)
  }
}

// 왼쪽 메뉴. 두 단계까지만 두고, 묶음을 누르면 하위 메뉴가 펼쳐진다
// KRDS의 사이드 메뉴와 IBM Carbon의 UI shell left panel을 따랐다
function NavMenu({
  navOpen,
  flyout,
  onFlyout,
  onLeave,
}: {
  navOpen: boolean // 접으면 아이콘만 보인다
  flyout: NavGroupKey | null // 접힌 메뉴에서 하위 메뉴 창을 띄운 묶음
  onFlyout: (key: NavGroupKey | null) => void
  onLeave: (event: LinkClick<HTMLAnchorElement>) => void // 쓰던 글이 있으면 떠나기 전에 묻는다
}) {
  const { pathname, search } = useLocation()
  const tab = new URLSearchParams(search).get("tab")
  const [collapsed, setCollapsed] = useState<NavGroupKey[]>(savedCollapsed)
  const current =
    MENU.find(
      (one): one is Group => "items" in one && one.items.some((leaf) => leaf.on(pathname, tab)),
    )?.key ?? null
  // 지금 화면이 있는 묶음을 사용자가 접었는지
  const [closedHere, setClosedHere] = useState<NavGroupKey | null>(null)
  const [seen, setSeen] = useState(current)
  if (seen !== current) {
    setSeen(current)
    setClosedHere(null) // 다른 묶음의 화면으로 옮기면 그 묶음은 펼친다
  }
  const heads = useRef<Partial<Record<NavGroupKey, HTMLButtonElement | null>>>({})
  const panel = useRef<HTMLUListElement>(null)
  const box = useRef<HTMLElement>(null)
  // 누를 때마다 새 객체라 같은 묶음을 다시 펼쳐도 effect가 실행된다
  const [opened, setOpened] = useState<{ key: NavGroupKey } | null>(null)
  const floating = navOpen ? null : flyout

  const isOpen = (key: NavGroupKey) =>
    key === current ? closedHere !== key : !collapsed.includes(key)

  function toggle(key: NavGroupKey) {
    const open = isOpen(key)
    const next = open
      ? [...collapsed.filter((one) => one !== key), key]
      : collapsed.filter((one) => one !== key)
    setCollapsed(next)
    setClosedHere(open && key === current ? key : null)
    if (!open) {
      setOpened({ key })
    }
    try {
      localStorage.setItem(GROUPS_KEY, JSON.stringify(next))
    } catch {
      // 저장하지 못해도 이번 화면에서는 바뀐다
    }
  }

  // 화면을 옮기면 지금 메뉴가 보이게 스크롤한다
  // 이름 버튼이 늦게 그려지거나 창 크기가 바뀌면 메뉴의 높이가 달라지므로 그때도 다시 맞춘다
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

  // 펼친 묶음의 하위 메뉴가 보이게 스크롤한다
  useLayoutEffect(() => {
    if (opened) {
      reveal(box.current, heads.current[opened.key])
    }
  }, [opened])

  // 누른 아이콘의 높이에 띄우고, 화면 아래로 넘치면 올린다
  useLayoutEffect(() => {
    const head = floating === null ? null : heads.current[floating]
    const box = panel.current
    if (!head || !box) {
      return
    }
    const top = Math.max(
      12,
      Math.min(head.getBoundingClientRect().top, window.innerHeight - box.offsetHeight - 12),
    )
    box.style.top = `${top}px`
  }, [floating])

  useEffect(() => {
    if (floating === null) {
      return
    }
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node
      if (
        !panel.current?.contains(target) &&
        !heads.current[floating as NavGroupKey]?.contains(target)
      ) {
        onFlyout(null)
      }
    }
    function onKey(event: KeyboardEvent) {
      if (
        event.key !== "Escape" ||
        event.isComposing ||
        document.querySelector(".relogin-backdrop")
      ) {
        return // 잠금 창이 떠 있으면 키를 가로채지 않는다
      }
      const head = heads.current[floating as NavGroupKey]
      const active = document.activeElement
      // 날짜 창(Modal)은 이 창이 열려 있으면 Esc를 처리하지 않는다
      const inModal = active instanceof Element && active.closest(".modal") !== null
      if (
        panel.current?.contains(active) ||
        active === head ||
        active === document.body ||
        inModal
      ) {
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
              onFlyout(null) // 서류끼리 옮길 때는 경로가 같아 저절로 닫히지 않는다
            }
          }}
        >
          <span className="nav-label">{leaf.label}</span>
        </Link>
      </li>
    )
  }

  return (
    <nav ref={box} className="app-nav" aria-label="주 메뉴">
      <ul>
        {MENU.map((one) => {
          if (!("items" in one)) {
            return link(one, true)
          }
          const shown = navOpen ? isOpen(one.key) : flyout === one.key
          const sub = `nav-sub-${one.key}`
          return (
            <li key={one.key} className="nav-group">
              {/* 접혀 있으면 지금 화면이 있는 묶음을 활성으로 표시한다 */}
              <button
                ref={(el) => {
                  heads.current[one.key] = el
                }}
                type="button"
                className="link-button nav-group-head"
                data-nav={one.key}
                data-current={current === one.key && !(navOpen && shown)}
                title={one.label}
                aria-expanded={shown}
                aria-controls={sub}
                onClick={() =>
                  navOpen ? toggle(one.key) : onFlyout(flyout === one.key ? null : one.key)
                }
              >
                <span className="nav-label">{one.label}</span>
              </button>
              <ul
                ref={floating === one.key ? panel : undefined}
                id={sub}
                className={floating === one.key ? "nav-sub header-panel nav-flyout" : "nav-sub"}
                aria-label={one.label}
                hidden={!shown}
              >
                {floating === one.key && (
                  <li className="nav-flyout-title" aria-hidden="true">
                    {one.label}
                  </li>
                )}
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
