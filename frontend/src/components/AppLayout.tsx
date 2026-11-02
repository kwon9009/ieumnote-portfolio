import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router"

import { ApiError, RESTORED_EVENT, getMe, getPendingAlerts, lockScreen, logout, screenBeforeRestore } from "../api"
import type { CounselorOut, PendingAlerts } from "../types"
import AlertsMenu from "./AlertsMenu"
import ManageMenu from "./ManageMenu"
import ServerCheck from "./ServerCheck"

const POLL_MS = 20_000 // 새 알림을 몇 초마다 묻나 — 설치형 PC 한 대면 폴링으로 충분 (DEV_FLOW 4-2). 머리말이 묻는다(F2) — 어느 화면에서든 수가 보이게, 전엔 홈만

// 안쪽 화면이 받는 것 (Outlet context) — 홈은 이 값이 바뀌면 대시보드를 다시 받는다 (F2: 폴링은 머리말 한 곳)
export type AlertsContext = {
    pending: PendingAlerts | null // 마지막으로 받은 미확인 수 · 번호. 아직 모르면 null
    pollFailed: boolean // 폴링이 1분 넘게(3번 연속) 실패 — 홈이 '연결이 끊겨…'를 띄운다
    refreshPending: () => void // 확인 처리 뒤 — 머리말 수를 바로 다시 맞춘다 (다음 폴링을 기다리지 않게)
    openAlerts: (open: boolean) => void // 홈 카드 '알림 보기'가 헤더 '알림' 창을 연다 (결정 60 — 홈엔 알림 내역이 없다)
}

// 같은 값이면 상태를 바꾸지 않는다 — 20초마다 홈이 괜히 다시 비교하지 않게
function samePending(a: PendingAlerts, b: PendingAlerts): boolean {
    return a.unacked === b.unacked && a.crisis_unacked === b.crisis_unacked
        && a.newest_crisis_id === b.newest_crisis_id && a.newest_unacked_id === b.newest_unacked_id && a.backup_attention === b.backup_attention
}

// 헤더에서 여는 창 — 한 번에 하나만(F5-2b: 키보드로 알림 창을 연 채 이름을 눌러도 두 창이 겹치지 않게)
type HeaderPanel = "alerts" | "manage"

// 로그인한 뒤의 공통 틀: 위쪽 헤더(로고, 메뉴, 서버 끊김 알림 · DB 이상 한 줄, 준비 중인 기능, 알림, 이름('관리' 창), 잠금, 로그아웃) + 아래 내용(Outlet)
function AppLayout() {
    const navigate = useNavigate() // 코드에서 다른 주소로 이동할 때 쓰는 함수
    const { pathname } = useLocation()
    const [me, setMe] = useState<CounselorOut | null>(null) // 로그인한 사람 정보. 없으면 null
    const [pending, setPending] = useState<PendingAlerts | null>(null)
    const [pollFailed, setPollFailed] = useState(false)
    const [beforeRestore, setBeforeRestore] = useState(screenBeforeRestore) // 이 화면이 복구 전에 연 것인가 (F5-2c) — 알게 되면 헤더에 한 줄
    const pollFailures = useRef(0) // 폴링 연속 실패 수 — 한두 번 끊김은 조용히, 1분 넘게 끊기면 알린다
    const [panelOn, setPanelOn] = useState<{ which: HeaderPanel; path: string } | null>(null) // 연 헤더 창과 연 화면의 주소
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
            } catch {
                // 401이면 apiFetch가 만료 창(SessionExpired)을 띄웠고, 서버가 꺼졌으면 옆의 서버 상태가 알려 준다.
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
                return // 복구 전에 연 화면 — 헤더 한 줄이 알려 준다. 연결 실패로 세지 않는다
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

    const alertsContext = useMemo<AlertsContext>(() => ({ pending, pollFailed, refreshPending, openAlerts }), [pending, pollFailed, refreshPending, openAlerts])

    function handleLogout() {
        logout() // 접속기록에 남기고 브라우저의 토큰을 지운다 (P5-4)
        navigate("/login", { replace: true}) // 로그인 화면으로 보내고, 뒤로 가기로 돌아오지 않게
    }

    return (
        <>
      <header className="app-header">
        <span className="brand">이음노트</span>
        {/* NavLink : 지금 주소와 맞으면 class="active"가 붙는 링크 — 어느 메뉴에 있는지 색으로 보인다 */}
        <nav className="app-nav" aria-label="주 메뉴">  {/* 이름 — 홈에 쪽 번호(nav)가 여럿 생겨(F4-2) 낭독기 목록에서 구별되게 */}
          <NavLink to="/" end>홈</NavLink>  {/* end : 정확히 "/"일 때만 active — 아니면 모든 주소에서 켜진다 */}
          <NavLink to="/schedule">일정</NavLink>  {/* 월간 일정 (4-11) — 홈 다음이 시간 축. 메뉴는 4개 상한 */}
          <NavLink to="/students">학생 목록</NavLink>
          <NavLink to="/assess">검사 시작</NavLink>
        </nav>
        <ServerCheck />
        {/* DB 이상은 그때만 헤더에 한 줄 — 상한 DB는 학생을 빠뜨린 채 보일 수 있다(F5-2b, 결정 46). 드물고 급한 일이라 나타날 때 스크린 리더가 바로 읽는다(alert) */}
        {pending?.backup_attention === "db" && (
          <span className="db-notice" role="alert">기록 파일(DB)에 이상이 있습니다. 이음노트 담당자에게 바로 알려 주세요.</span>
        )}
        {/* 복구 전에 연 화면 (F5-2c): 저장은 서버가 거절한다. 창으로 덮지 않는다 — 쓰던 글을 복사해 둘 수 있게. 버튼은 페이지를 새로 불러 홈부터 */}
        {beforeRestore && (
          <span className="db-notice" role="alert">
            이음노트를 백업 때로 되돌렸습니다. 이 화면은 그 전에 연 것이라 저장되지 않습니다. 쓰던 글은 복사해 두세요.{" "}
            <button type="button" className="line-button" onClick={() => window.location.replace("/")}>처음 화면으로</button>
          </span>
        )}
        <div className="account">
          <Link to="/planned" className="account-link">준비 중인 기능</Link>  {/* 메뉴가 아니라 이름 옆 링크 — 메뉴는 4개 상한 (F1, 결정 27) */}
          <AlertsMenu pending={pending} onChanged={refreshPending} open={openPanel === "alerts"} onOpen={openAlerts} />  {/* 알림 버튼 + 창 (F2, 피드백 ①) — 메뉴가 아니라 헤더 버튼 */}
          {me && (
            <ManageMenu name={me.name} attention={pending?.backup_attention ?? null} open={openPanel === "manage"} onOpen={openManage} onChanged={refreshPending} />
          )}  {/* 이름 버튼 + '관리' 창 (F5-2b) — 백업 상태 한 줄 · 지금 백업 */}
          <button type="button" className="line-button" onClick={lockScreen}>잠금</button>  {/* 즉시 잠금 (F1, 피드백 ⑦) — 15분 자리 비움 잠금과 같은 창, 비밀번호로 풀린다 */}
          <button type="button" className="line-button" onClick={handleLogout}>로그아웃</button>
        </div>
      </header>

      <main className="app-main">
        {/* 학생 목록 · 케이스 화면 등이 이 자리에 들어간다. 홈은 알림 수(context)를 받아 바뀌면 다시 불러온다 */}
        <Outlet context={alertsContext} />
      </main>
    </>
    )
}

export default AppLayout
