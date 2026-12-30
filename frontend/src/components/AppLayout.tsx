import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react"
import { Outlet, useLocation, useNavigate } from "react-router"

import { recordVisit } from "../back"

import {
  ApiError,
  RESTORED_EVENT,
  getMe,
  getPendingAlerts,
  lockScreen,
  logout,
  screenBeforeRestore,
} from "../api"
import { confirmLeave, hasDraft } from "../draft"
import { loadSettings } from "../settings"
import type { CounselorOut, PendingAlerts } from "../types"
import AlertsMenu from "./AlertsMenu"
import ErrorBoundary, { ScreenTrouble } from "./ErrorBoundary"
import ManageMenu from "./ManageMenu"
import NavMenu, { type NavGroupKey } from "./NavMenu"
import ServerCheck from "./ServerCheck"
import ToastProvider from "./Toast"

const POLL_MS = 20_000 // 새 알림을 확인하는 간격
const NAV_KEY = "ieumnote.nav" // 사이드바를 펼쳤는지
const PHONE = "(max-width: 600px)" // index.css의 휴대폰 규칙과 같은 폭

// 고른 적이 없으면 PC에서는 펼치고 태블릿에서는 접는다. 휴대폰에서는 메뉴가 내용을 덮으므로 항상 접는다
function initialNavOpen(): boolean {
  if (window.matchMedia(PHONE).matches) {
    return false
  }
  try {
    const saved = localStorage.getItem(NAV_KEY)
    if (saved === "open" || saved === "closed") {
      return saved === "open"
    }
  } catch {
    // localStorage를 쓸 수 없으면 기본값을 쓴다
  }
  return window.matchMedia("(min-width: 1200px)").matches
}

// Outlet context. 홈은 이 값이 바뀌면 대시보드를 다시 불러온다
export type AlertsContext = {
  pending: PendingAlerts | null // 마지막으로 폴링한 값. 아직 없으면 null
  pollFailed: boolean // 폴링이 1분 넘게(3번 연속) 실패했는지
  refreshPending: () => void // 알림을 확인한 뒤 다음 폴링을 기다리지 않고 바로 묻는다
  openAlerts: (open: boolean) => void // 홈의 '알림 보기'에서 알림 창을 연다
}

// 값이 같으면 상태를 바꾸지 않아 홈이 다시 그려지지 않는다
function samePending(a: PendingAlerts, b: PendingAlerts): boolean {
  return (
    a.unacked === b.unacked &&
    a.crisis_unacked === b.crisis_unacked &&
    a.newest_crisis_id === b.newest_crisis_id &&
    a.newest_unacked_id === b.newest_unacked_id &&
    a.backup_attention === b.backup_attention
  )
}

// 사이드바에서 여는 창. 한 번에 하나만 연다
type HeaderPanel = "alerts" | "manage" | `nav-${NavGroupKey}`

// 로그인한 뒤의 공통 레이아웃. 왼쪽은 사이드바, 오른쪽은 화면(Outlet)
function AppLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const { pathname } = location
  useEffect(() => {
    recordVisit(location.pathname + location.search) // 돌아가기 버튼에서 쓴다(back.ts)
  }, [location.pathname, location.search])
  const [me, setMe] = useState<CounselorOut | null>(null)
  const [pending, setPending] = useState<PendingAlerts | null>(null)
  const [pollFailed, setPollFailed] = useState(false)
  const [beforeRestore, setBeforeRestore] = useState(screenBeforeRestore) // 이 화면을 DB 복구 전에 열었는지
  const [navOpen, setNavOpen] = useState(initialNavOpen)
  const pollFailures = useRef(0) // 연속으로 실패한 횟수
  // 연 창과 그때의 주소
  const [panelOn, setPanelOn] = useState<{ which: HeaderPanel; path: string } | null>(null)
  if (panelOn !== null && panelOn.path !== pathname) {
    setPanelOn(null) // 돌아왔을 때 창이 다시 열리지 않게 닫는다
  }
  const openPanel = panelOn !== null && panelOn.path === pathname ? panelOn.which : null
  const openAlerts = useCallback(
    (open: boolean) => setPanelOn(open ? { which: "alerts", path: pathname } : null),
    [pathname],
  )
  const openManage = useCallback(
    (open: boolean) => setPanelOn(open ? { which: "manage", path: pathname } : null),
    [pathname],
  )
  const openFlyout = useCallback(
    (key: NavGroupKey | null) =>
      setPanelOn(key === null ? null : { which: `nav-${key}`, path: pathname }),
    [pathname],
  )
  const flyout =
    openPanel !== null && openPanel !== "alerts" && openPanel !== "manage"
      ? (openPanel.slice(4) as NavGroupKey)
      : null

  useEffect(() => {
    async function loadMe() {
      try {
        setMe(await getMe())
        loadSettings(true) // 계정이 바뀌었을 수 있어 새로 받는다
      } catch {
        // 만료 창(SessionExpired)이나 서버 상태(ServerCheck)가 알려 준다
      }
    }
    loadMe()
  }, [])

  // 열람 기록을 남기지 않고 세션도 늘리지 않는 요청으로 묻는다
  const refreshPending = useCallback(async () => {
    try {
      const fresh = await getPendingAlerts()
      pollFailures.current = 0
      setPollFailed(false)
      setPending((current) => (current !== null && samePending(current, fresh) ? current : fresh))
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        return // 로그인 만료는 연결 실패로 세지 않는다
      }
      if (screenBeforeRestore()) {
        return // 복구 전에 연 화면도 연결 실패로 세지 않는다
      }
      pollFailures.current += 1
      if (pollFailures.current >= 3) {
        setPollFailed(true)
      }
    }
  }, [])

  // 탭이 보이지 않는 동안에는 묻지 않는다
  useEffect(() => {
    refreshPending()
    const timer = setInterval(() => {
      if (!document.hidden) {
        refreshPending()
      }
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [refreshPending])

  // 로그인이나 검사 모드에서 이미 알았을 수 있어 처음 값도 확인한다
  useEffect(() => {
    const show = () => setBeforeRestore(true)
    window.addEventListener(RESTORED_EVENT, show)
    return () => window.removeEventListener(RESTORED_EVENT, show)
  }, [])

  // 쓰던 글이 있으면 탭을 닫기 전에 브라우저가 묻는다
  useEffect(() => {
    function warn(event: BeforeUnloadEvent) {
      if (hasDraft()) {
        event.preventDefault()
      }
    }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [])

  // 쓰던 글이 있으면 다른 화면으로 가기 전에 묻는다
  function leaveGuard(event: MouseEvent<HTMLAnchorElement>) {
    if (!confirmLeave()) {
      event.preventDefault()
    } else if (window.matchMedia(PHONE).matches) {
      setNavOpen(false) // 휴대폰에서 내용을 덮던 메뉴를 닫는다
    }
  }

  const alertsContext = useMemo<AlertsContext>(
    () => ({ pending, pollFailed, refreshPending, openAlerts }),
    [pending, pollFailed, refreshPending, openAlerts],
  )

  function toggleNav() {
    const next = !navOpen
    setNavOpen(next)
    if (flyout !== null) {
      setPanelOn(null) // 하위 메뉴 창은 접힌 메뉴에서만 쓴다
    }
    try {
      localStorage.setItem(NAV_KEY, next ? "open" : "closed")
    } catch {
      // 저장하지 못해도 이번 화면에서는 바뀐다
    }
  }

  function handleLogout() {
    logout()
    navigate("/login", { replace: true })
  }

  const navTitle = navOpen ? "메뉴 접기" : "메뉴 펼치기"
  return (
    <div className="app-shell" data-nav={navOpen ? "open" : "closed"}>
      {/* 화면을 옮겨도 알림이 남도록 레이아웃에서 감싼다 */}
      <ToastProvider>
        <header className="app-header">
          <div className="app-header-top">
            <span className="brand nav-label">이음노트</span>
            <button
              type="button"
              className="link-button nav-toggle"
              aria-expanded={navOpen}
              aria-label={navTitle}
              title={navTitle}
              onClick={toggleNav}
            >
              ☰
            </button>
          </div>
          <NavMenu navOpen={navOpen} flyout={flyout} onFlyout={openFlyout} onLeave={leaveGuard} />
          <div className="account">
            <AlertsMenu
              pending={pending}
              onChanged={refreshPending}
              open={openPanel === "alerts"}
              onOpen={openAlerts}
            />
            {me && (
              <ManageMenu
                name={me.name}
                attention={pending?.backup_attention ?? null}
                open={openPanel === "manage"}
                onOpen={openManage}
                onChanged={refreshPending}
              />
            )}
            <button
              type="button"
              className="line-button"
              data-nav="lock"
              title="잠금"
              onClick={lockScreen}
            >
              <span className="nav-label">잠금</span>
            </button>
            <button
              type="button"
              className="line-button"
              data-nav="logout"
              title="로그아웃"
              onClick={() => {
                if (confirmLeave()) handleLogout()
              }}
            >
              <span className="nav-label">로그아웃</span>
            </button>
          </div>
        </header>

        <main className="app-main">
          {/* 서버 끊김, 시연 서버 표시, DB 이상, 복구 전 화면. 내용이 없으면 CSS(:empty)로 숨긴다 */}
          <div className="app-notices">
            <ServerCheck />
            {pending?.backup_attention === "db" && (
              <span className="db-notice" role="alert">
                기록 파일(DB)에 이상이 있습니다. 이음노트 담당자에게 바로 알려 주세요.
              </span>
            )}
            {beforeRestore && (
              <span className="db-notice" role="alert">
                이음노트를 백업 시점으로 복원했습니다. 이 화면은 그 전에 연 것이라 저장되지
                않습니다. 쓰던 글은 복사해 두세요.{" "}
                <button
                  type="button"
                  className="line-button"
                  onClick={() => window.location.replace("/")}
                >
                  처음 화면으로
                </button>
              </span>
            )}
          </div>
          {/* 화면 하나에서 오류가 나도 사이드바는 남긴다. 서류 화면들은 경로가 같아 ? 뒤까지 비교한다 */}
          <ErrorBoundary resetKey={pathname + location.search} fallback={<ScreenTrouble />}>
            <Outlet context={alertsContext} />
          </ErrorBoundary>
        </main>
      </ToastProvider>
    </div>
  )
}

export default AppLayout
