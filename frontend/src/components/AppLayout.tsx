import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react"
import { NavLink, Outlet, useLocation, useNavigate } from "react-router"

import { recordVisit } from "../back"

import { ApiError, RESTORED_EVENT, getMe, getPendingAlerts, lockScreen, logout, screenBeforeRestore } from "../api"
import { confirmLeave, hasDraft } from "../draft"
import { loadSettings } from "../settings"
import type { CounselorOut, PendingAlerts } from "../types"
import AlertsMenu from "./AlertsMenu"
import ErrorBoundary, { ScreenTrouble } from "./ErrorBoundary"
import ManageMenu from "./ManageMenu"
import ServerCheck from "./ServerCheck"
import ToastProvider from "./Toast"

const POLL_MS = 20_000 // 새 알림을 몇 초마다 묻나 — 설치형 PC 한 대면 폴링으로 충분 (DEV_FLOW 4-2). 사이드바가 묻는다(F2) — 어느 화면에서든 수가 보이게
const NAV_KEY = "ieumnote.nav" // 사이드바를 접어 둔 채인가 — 이 브라우저에 기억한다 (결정 69)

// 사이드바를 펼친 채 시작할까: 전에 고른 것이 있으면 그대로, 없으면 PC(1200px 이상)는 펼치고 태블릿은 접는다
function initialNavOpen(): boolean {
    try {
        const saved = localStorage.getItem(NAV_KEY)
        if (saved === "open" || saved === "closed") {
            return saved === "open"
        }
    } catch {
        // 저장소를 못 쓰는 브라우저 — 기본값으로
    }
    return window.matchMedia("(min-width: 1200px)").matches
}

// 안쪽 화면이 받는 것 (Outlet context) — 홈은 이 값이 바뀌면 대시보드를 다시 받는다 (F2: 폴링은 사이드바 한 곳)
export type AlertsContext = {
    pending: PendingAlerts | null // 마지막으로 받은 미확인 수 · 번호. 아직 모르면 null
    pollFailed: boolean // 폴링이 1분 넘게(3번 연속) 실패 — 홈이 '연결이 끊겨…'를 띄운다
    refreshPending: () => void // 확인 처리 뒤 — 사이드바의 수를 바로 다시 맞춘다 (다음 폴링을 기다리지 않게)
    openAlerts: (open: boolean) => void // 홈 카드 '알림 보기'가 사이드바 '알림' 창을 연다 (결정 60 — 홈엔 알림 내역이 없다)
}

// 같은 값이면 상태를 바꾸지 않는다 — 20초마다 홈이 괜히 다시 비교하지 않게
function samePending(a: PendingAlerts, b: PendingAlerts): boolean {
    return a.unacked === b.unacked && a.crisis_unacked === b.crisis_unacked
        && a.newest_crisis_id === b.newest_crisis_id && a.newest_unacked_id === b.newest_unacked_id && a.backup_attention === b.backup_attention
}

// 사이드바에서 여는 창 — 한 번에 하나만(F5-2b: 키보드로 알림 창을 연 채 이름을 눌러도 두 창이 겹치지 않게)
type HeaderPanel = "alerts" | "manage"

// 로그인한 뒤의 공통 틀 (결정 69, 다른 상담 도구처럼): 왼쪽 세로 사이드바(로고, 메뉴 넷, 아래에 알림 · 이름('관리' 창) · 잠금 · 로그아웃, 접고 펼치기) + 오른쪽 내용(Outlet).
// 서버 끊김 · DB 이상 · 복구 전 화면 알림은 내용 맨 위 한 줄 — 사이드바를 접어도 보이게. 클래스 이름(.app-header, .app-nav, .account)은 전 머리말 때 그대로
function AppLayout() {
    const navigate = useNavigate() // 코드에서 다른 주소로 이동할 때 쓰는 함수
    const location = useLocation()
    const { pathname } = location
    useEffect(() => {
        recordVisit(location.pathname + location.search) // '← 돌아가기'가 갈 곳을 알게 (F18-f, back.ts)
    }, [location.pathname, location.search])
    const [me, setMe] = useState<CounselorOut | null>(null) // 로그인한 사람 정보. 없으면 null
    const [pending, setPending] = useState<PendingAlerts | null>(null)
    const [pollFailed, setPollFailed] = useState(false)
    const [beforeRestore, setBeforeRestore] = useState(screenBeforeRestore) // 이 화면이 복구 전에 연 것인가 (F5-2c) — 알게 되면 한 줄
    const [navOpen, setNavOpen] = useState(initialNavOpen)
    const pollFailures = useRef(0) // 폴링 연속 실패 수 — 한두 번 끊김은 조용히, 1분 넘게 끊기면 알린다
    const [panelOn, setPanelOn] = useState<{ which: HeaderPanel; path: string } | null>(null) // 연 창과 연 화면의 주소
    if (panelOn !== null && panelOn.path !== pathname) {
        setPanelOn(null) // 다른 화면으로 가면 닫는다 — 마우스 없이 떠났다가 돌아와도 창이 저절로 다시 열리지 않게
    }
    const openPanel = panelOn !== null && panelOn.path === pathname ? panelOn.which : null
    const openAlerts = useCallback((open: boolean) => setPanelOn(open ? { which: "alerts", path: pathname } : null), [pathname])
    const openManage = useCallback((open: boolean) => setPanelOn(open ? { which: "manage", path: pathname } : null), [pathname])

    // 틀이 처음 그려진 뒤 한 번: 내가 누구인지 서버에 묻는다
    useEffect(() => {
        async function loadMe() {
            try {
                setMe(await getMe()) // 성공하면 로그인한 사람 정보를 상태에 넣는다
                loadSettings(true) // 학교 설정 · 내 나이스 값(F14-a) — 틀마다 한 번, 다른 계정으로 바뀌어도 새로
            } catch {
                // 401이면 apiFetch가 만료 창(SessionExpired)을 띄웠고, 서버가 꺼졌으면 맨 위 서버 상태가 알려 준다.
            }
        }
        loadMe()
    }, [])

    // 새 알림이 있나 (P4 4-2 → F2에서 머리말로): 수와 번호만 묻는 주소라 열람 기록이 남지 않고, 로그인 시간도 늘리지 않는다(background)
    const refreshPending = useCallback(async () => {
        try {
            const fresh = await getPendingAlerts()
            pollFailures.current = 0
            setPollFailed(false)
            setPending((current) => (current !== null && samePending(current, fresh) ? current : fresh))
        } catch (err) {
            if (err instanceof ApiError && err.status === 401) {
                return // 로그인 만료 — 이유는 만료 창이 알려 준다. 연결 실패로 세지 않는다 (다시 로그인하면 다음 폴링부터 그대로 이어진다)
            }
            if (screenBeforeRestore()) {
                return // 복구 전에 연 화면 — 맨 위 한 줄이 알려 준다. 연결 실패로 세지 않는다
            }
            pollFailures.current += 1
            if (pollFailures.current >= 3) {
                setPollFailed(true)
            }
        }
    }, [])

    // 처음 한 번 묻고, 그 뒤엔 POLL_MS마다. 탭이 안 보이면 쉰다
    useEffect(() => {
        refreshPending()
        const timer = setInterval(() => {
            if (!document.hidden) {
                refreshPending()
            }
        }, POLL_MS)
        return () => clearInterval(timer)
    }, [refreshPending])

    // 복구 전에 연 화면 (F5-2c): apiFetch가 알면 알린다. 틀이 그려지기 전에(로그인 · 검사 모드 종료에서) 이미 알았으면 처음부터 켠다
    useEffect(() => {
        const show = () => setBeforeRestore(true)
        window.addEventListener(RESTORED_EVENT, show)
        return () => window.removeEventListener(RESTORED_EVENT, show)
    }, [])

    // 탭을 닫거나 새로 고칠 때 적던 글이 있으면 브라우저가 묻는다 (결정 69, draft.ts)
    useEffect(() => {
        function warn(event: BeforeUnloadEvent) {
            if (hasDraft()) {
                event.preventDefault()
            }
        }
        window.addEventListener("beforeunload", warn)
        return () => window.removeEventListener("beforeunload", warn)
    }, [])

    // 메뉴로 다른 화면에 갈 때 적던 글이 있으면 묻는다 — 아니요면 그대로 머문다
    function leaveGuard(event: MouseEvent<HTMLAnchorElement>) {
        if (!confirmLeave()) {
            event.preventDefault()
        }
    }

    const alertsContext = useMemo<AlertsContext>(() => ({ pending, pollFailed, refreshPending, openAlerts }), [pending, pollFailed, refreshPending, openAlerts])

    // 사이드바 접기 · 펼치기: 고른 쪽을 이 브라우저에 기억한다
    function toggleNav() {
        const next = !navOpen
        setNavOpen(next)
        try {
            localStorage.setItem(NAV_KEY, next ? "open" : "closed")
        } catch {
            // 못 적어도 이번 화면에선 바뀐다
        }
    }

    function handleLogout() {
        logout() // 접속기록에 남기고 브라우저의 토큰을 지운다 (P5-4)
        navigate("/login", { replace: true}) // 로그인 화면으로 보내고, 뒤로 가기로 돌아오지 않게
    }

    const navTitle = navOpen ? "메뉴 접기" : "메뉴 펼치기"
    return (
        <div className="app-shell" data-nav={navOpen ? "open" : "closed"}>
      {/* 잠깐 뜨는 알림의 자리는 이 틀 안이다 (F22-f): 화면을 옮겨도 남고, 상담사 화면의 색과 글꼴 값을 그대로 쓴다 */}
      <ToastProvider>
      <header className="app-header">
        <div className="app-header-top">
          <span className="brand nav-label">이음노트</span>
          <button type="button" className="link-button nav-toggle" aria-expanded={navOpen} aria-label={navTitle} title={navTitle} onClick={toggleNav}>☰</button>
        </div>
        {/* NavLink : 지금 주소와 맞으면 class="active"가 붙는 링크 — 어느 메뉴에 있는지 색으로 보인다. 그림은 data-nav 값마다 index.css(::before)가 그린다 — 링크 글자엔 안 들어가고, 이모지는 소스에 두지 않는다 */}
        <nav className="app-nav" aria-label="주 메뉴">  {/* 이름 — 홈에 쪽 번호(nav)가 여럿 생겨(F4-2) 낭독기 목록에서 구별되게 */}
          <NavLink to="/" end data-nav="home" title="홈" onClick={leaveGuard}><span className="nav-label">홈</span></NavLink>  {/* end : 정확히 "/"일 때만 active — 아니면 모든 주소에서 켜진다 */}
          <NavLink to="/schedule" data-nav="schedule" title="일정" onClick={leaveGuard}><span className="nav-label">일정</span></NavLink>  {/* 월간 일정 (4-11) — 홈 다음이 시간 축. 메뉴는 4개 상한 */}
          {/* 케이스 화면은 학생 목록에서 들어가는 화면이라 그 메뉴를 켜 둔다 (F22-e): 어느 메뉴 아래에 있는지 보이게 */}
          <NavLink to="/students" data-nav="students" title="학생 목록" onClick={leaveGuard} className={({ isActive }) => (isActive || pathname.startsWith("/cases/") ? "active" : "")}><span className="nav-label">학생 목록</span></NavLink>
          <NavLink to="/assess" data-nav="assess" title="검사 시작" onClick={leaveGuard}><span className="nav-label">검사 시작</span></NavLink>
          {/* 가끔 하는 일 (F22-e): 전엔 이름 버튼의 '관리' 창 안에 있어 두 번 눌러야 했다. 자주 쓰는 화면은 모두 왼쪽 메뉴에 둔다(요구 사항 2026-11-13, 메뉴 넷 상한은 없앴다).
              선 하나로 날마다 하는 일(위 넷)과 가른다 */}
          <span className="nav-gap" aria-hidden="true" />
          <NavLink to="/exports" data-nav="exports" title="실적 내보내기" onClick={leaveGuard}><span className="nav-label">실적 내보내기</span></NavLink>
          <NavLink to="/assessments" data-nav="assessments" title="검사 관리" onClick={leaveGuard}><span className="nav-label">검사 관리</span></NavLink>
          <NavLink to="/settings" data-nav="settings" title="설정" onClick={leaveGuard}><span className="nav-label">설정</span></NavLink>
        </nav>
        <div className="account">
          <AlertsMenu pending={pending} onChanged={refreshPending} open={openPanel === "alerts"} onOpen={openAlerts} />  {/* 알림 버튼 + 창 (F2, 피드백 ①) */}
          {me && (
            <ManageMenu name={me.name} attention={pending?.backup_attention ?? null} open={openPanel === "manage"} onOpen={openManage} onChanged={refreshPending} />
          )}  {/* 이름 버튼 + '관리' 창 (F5-2b) — 백업 상태 한 줄 · 지금 백업 */}
          <button type="button" className="line-button" data-nav="lock" title="잠금" onClick={lockScreen}><span className="nav-label">잠금</span></button>  {/* 즉시 잠금 (F1, 피드백 ⑦) — 15분 자리 비움 잠금과 같은 창, PIN이나 비밀번호로 풀린다(F20-b) */}
          <button type="button" className="line-button" data-nav="logout" title="로그아웃" onClick={() => { if (confirmLeave()) handleLogout() }}><span className="nav-label">로그아웃</span></button>
        </div>
      </header>

      <main className="app-main">
        {/* 알림 줄: 서버 끊김 · 시연 서버의 '베타 테스트' 표시, DB 이상(F5-2b, 결정 46 — 상한 DB는 학생을 빠뜨린 채 보일 수 있다), 복구 전 화면(F5-2c). 글이 없으면 줄도 없다(:empty) */}
        <div className="app-notices">
          <ServerCheck />
          {pending?.backup_attention === "db" && (
            <span className="db-notice" role="alert">기록 파일(DB)에 이상이 있습니다. 이음노트 담당자에게 바로 알려 주세요.</span>
          )}
          {beforeRestore && (
            <span className="db-notice" role="alert">
              이음노트를 백업 때로 되돌렸습니다. 이 화면은 그 전에 연 것이라 저장되지 않습니다. 쓰던 글은 복사해 두세요.{" "}
              <button type="button" className="line-button" onClick={() => window.location.replace("/")}>처음 화면으로</button>
            </span>
          )}
        </div>
        {/* 학생 목록 · 상담 화면 등이 이 자리에 들어간다. 홈은 알림 수(context)를 받아 바뀌면 다시 불러온다 */}
        {/* 화면 하나를 그리다 오류가 나면 이 자리에만 안내를 보인다 (F23-j). 사이드바는 그대로라 다른 메뉴로 갈 수 있고, 주소가 바뀌면 안내를 걷는다 */}
        <ErrorBoundary resetKey={pathname} fallback={<ScreenTrouble />}>
          <Outlet context={alertsContext} />
        </ErrorBoundary>
      </main>
      </ToastProvider>
    </div>
    )
}

export default AppLayout
