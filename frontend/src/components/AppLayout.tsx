import { useEffect, useState } from "react"
import { Link, NavLink, Outlet, useNavigate } from "react-router"

import { getMe, lockScreen, logout } from "../api"
import type { CounselorOut } from "../types"
import ServerCheck from "./ServerCheck"

// 로그인한 뒤의 공통 틀: 위쪽 머리말(로고, 메뉴, 서버 끊김 알림, 준비 중인 기능, 이름, 잠금, 로그아웃) + 아래 내용(Outlet)
function AppLayout() {
    const navigate = useNavigate() // 코드에서 다른 주소로 이동할 때 쓰는 함수
    const [me, setMe] = useState<CounselorOut | null>(null) // 로그인한 사람 정보. 없으면 null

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

    function handleLogout() {
        logout() // 접속기록에 남기고 브라우저의 토큰을 지운다 (P5-4)
        navigate("/login", { replace: true}) // 로그인 화면으로 보내고, 뒤로 가기로 돌아오지 않게
    }

    return (
        <>
      <header className="app-header">
        <span className="brand">이음노트</span>
        {/* NavLink : 지금 주소와 맞으면 class="active"가 붙는 링크 — 어느 메뉴에 있는지 색으로 보인다 */}
        <nav className="app-nav">
          <NavLink to="/" end>홈</NavLink>  {/* end : 정확히 "/"일 때만 active — 아니면 모든 주소에서 켜진다 */}
          <NavLink to="/schedule">일정</NavLink>  {/* 월간 일정 (4-11) — 홈 다음이 시간 축. 메뉴는 4개 상한 */}
          <NavLink to="/students">학생 목록</NavLink>
          <NavLink to="/assess">검사 시작</NavLink>
        </nav>
        <ServerCheck />
        <div className="account">
          <Link to="/planned" className="account-link">준비 중인 기능</Link>  {/* 메뉴가 아니라 이름 옆 링크 — 메뉴는 4개 상한 (F1, 결정 27) */}
          {me && <span>{me.name} 선생님</span>}
          <button type="button" onClick={lockScreen}>잠금</button>  {/* 즉시 잠금 (F1, 피드백 ⑦) — 15분 자리 비움 잠금과 같은 창, 비밀번호로 풀린다 */}
          <button type="button" onClick={handleLogout}>로그아웃</button>
        </div>
      </header>

      <main className="app-main">
        {/* 학생 목록 · 케이스 화면 등이 이 자리에 들어간다 */}
        <Outlet />
      </main>
    </>
    )
}

export default AppLayout
