import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, EMAIL_KEY, LOCK_EVENT, SESSION_EXPIRED_EVENT, TOKEN_KEY, clearSavedEmail, expiredDuringLoad, getSavedEmail, getToken, login, logout, resetExpired, tokenSubject } from "../api"
import { getTestRun } from "../testMode"

const IDLE_LOCK_MINUTES = 15 // 자리 비움 잠금 (4-8): 이만큼 조작이 없으면 잠근다. 설정 화면 없이 값은 여기 하나 — 학운위가 '자동 차단 시간'을 물으면 이 값
const IDLE_MS = IDLE_LOCK_MINUTES * 60 * 1000
const LAST_ACTIVE_KEY = "ieumnote.lastActive" // 같은 브라우저의 어느 창에서든 마지막 조작 시각(localStorage) — 자리 비움은 창이 아니라 PC 기준. 보조 모니터의 학생 창 · 다른 탭이 쓰고 있으면 잠그지 않는다

// 로그인이 만료됐을 때(8시간) 화면 위에 덮는 창 (P5-3). 쓰던 화면 — 일지 초안 · 입력 중인 종이 응답 · 학생이 고른 답 — 은 그대로 두고 비밀번호만 다시 받는다.
// apiFetch가 401을 받으면 알리고(SESSION_EXPIRED_EVENT) 여기서 듣는다. 로그인 화면으로 보내지 않는 이유: 보내면 페이지를 새로 불러와 쓰던 글이 사라진다.
// 검사 모드(학생이 보는 화면)면 상담사 이메일을 보이지 않고 '선생님 확인' 말투로 — 학생은 선생님을 부르면 된다.
// 같은 창이 자리 비움 잠금(4-8)도 맡는다: 15분 동안 조작이 없으면 브라우저의 토큰을 지우고 '잠겼습니다'로 덮는다 — 상담실 PC는 학생 · 담임이 드나드는 자리라
// 담당 학생 전원의 위험도 · 점수가 빈자리에 떠 있으면 안 된다. 서버의 토큰은 그대로이므로 이것은 '화면 가리기'다.
function SessionExpired() {
  const navigate = useNavigate()
  const [reason, setReason] = useState<"expired" | "locked" | null>(null) // null = 창 없음. expired = 서버가 401, locked = 자리 비움 잠금
  const [sessionEmail] = useState(getSavedEmail) // 이 창을 연 사람 — 처음 한 번만 읽는다. 다른 사람의 비밀번호로 창을 열면 새로 불러오는 기준
  const [sessionSub] = useState(() => tokenSubject(getToken())) // 이 창을 연 상담사 번호 — 검사 모드 창이 같은 상담사의 새 토큰이면 저절로 이어진다 (F1 검토)
  const returnFocus = useRef<HTMLElement | null>(null) // 덮기 전에 초점이 있던 자리 — 풀면 그리로 (키보드로 쓰던 사람이 자리를 잃지 않게)
  const restorePending = useRef(false) // 덮개를 걷었고 초점을 돌려줄 차례
  const savedEmail = getSavedEmail() // 마지막으로 로그인한 이메일 — 있으면 비밀번호만 묻는다
  const [email, setEmail] = useState(savedEmail ?? "")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const testMode = getTestRun() !== null

  // 덮기 직전의 초점 자리를 기억한다 — 잠금 창 안의 칸이면 기억하지 않는다.
  // 화면 위에 창(Modal — 월간 일정의 날짜 창)이 떠 있으면 그 창을 기억한다: 창이 열린 채 머리말 '잠금'을 마우스로 누르면 초점이 창 밖 단추에 있는데,
  // 풀고 나서 그 단추로 돌아가면 Esc · Tab이 창에 닿지 않는다 — 쓰던 창 안으로 돌아가게 (F1)
  function rememberFocus() {
    const active = document.activeElement
    if (active instanceof HTMLElement && active.closest(".relogin-backdrop")) {
      return
    }
    const modal = document.querySelector<HTMLElement>(".modal")
    if (modal && !(active instanceof HTMLElement && modal.contains(active))) {
      returnFocus.current = modal
    } else if (active instanceof HTMLElement && active !== document.body) {
      returnFocus.current = active
    }
  }

  // 덮개를 걷을 때 부른다 — 초점은 걷힌 그림이 들어간 뒤에 아래 효과가 돌려준다
  function restoreFocus() {
    restorePending.current = true
  }

  // 덮개가 걷힌 다음(reason이 null로 그려진 뒤) 초점을 돌려준다. 숨겨 둔 화면이 다시 보여야 초점이 들어간다 —
  // 걷기 전에(setTimeout 0은 그림보다 먼저 돌 수 있다) 넣으면 숨은 단추라 들어가지 않고 body로 떨어진다 (F1 검토)
  useEffect(() => {
    if (reason !== null || !restorePending.current) {
      return
    }
    restorePending.current = false
    const target = returnFocus.current
    returnFocus.current = null
    if (target?.isConnected) {
      target.focus()
    }
  }, [reason])

  useEffect(() => {
    const show = () => {
      rememberFocus()
      setEmail(getSavedEmail() ?? "") // 창을 열 때 다시 읽는다 — 이 부품은 로그인한 내내 살아 있어서, 그사이 저장된 이메일이 생기거나 바뀌었을 수 있다
      setReason((current) => current ?? "expired") // 잠긴 채로 폴링이 401을 받아도 '잠겼습니다'가 '만료'로 바뀌지 않는다
    }
    // 다른 창이 잠그거나(토큰을 지움) 로그아웃하면 이 창도 바로 같은 창으로 가린다 — 뒤늦은 '만료' 창이나 로그인 화면으로 튕기는 일이 없게
    const onStorage = (event: StorageEvent) => {
      if (event.key === TOKEN_KEY && event.newValue === null) {
        rememberFocus()
        setEmail(getSavedEmail() ?? "")
        setReason((current) => current ?? "locked")
      } else if (event.key === TOKEN_KEY && getTestRun() !== null && sessionSub !== null && tokenSubject(event.newValue) === sessionSub) {
        // 검사 모드 창(보조 모니터의 학생 화면): 같은 상담사가 자기 창에서 잠금을 풀면(새 토큰) 이 창도 이어진다 — 학생 쪽 화면에서 상담사 비밀번호를 치지 않게 (F1 검토)
        if (expiredDuringLoad()) {
          window.location.reload()
          return
        }
        resetExpired()
        setPassword("")
        setError("")
        setReason(null)
        restoreFocus()
      } else if (event.key === EMAIL_KEY) {
        setEmail(event.newValue ?? "") // 다른 창에서 다른 사람이 로그인했으면 잠긴 창의 이메일도 그 사람으로 — 보이는 이메일과 비밀번호를 맞춰 볼 계정이 어긋나지 않게
      }
    }
    // 머리말 '잠금' 단추 (F1, 피드백 ⑦): 자리 비움을 기다리지 않고 바로 — 토큰을 지우고(접속기록엔 lock) 같은 '잠겼습니다' 창. 다른 창은 토큰이 지워져 storage로 같이 잠긴다
    const onLock = () => {
      rememberFocus()
      if (getToken() !== null) {
        logout("lock")
      }
      setEmail(getSavedEmail() ?? "")
      setReason((current) => current ?? "locked")
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, show)
    window.addEventListener("storage", onStorage)
    window.addEventListener(LOCK_EVENT, onLock)
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, show)
      window.removeEventListener("storage", onStorage)
      window.removeEventListener(LOCK_EVENT, onLock)
    }
  }, [sessionSub])

  // 자리 비움 잠금 (4-8): 마우스 움직임 · 누르기 · 키 · 스크롤이 15분 없으면 토큰을 지우고 창을 덮는다 — 쓰던 글은 그대로, 비밀번호를 넣으면 이어서.
  // 조작 시각은 같은 브라우저의 모든 창이 나눠 보므로(localStorage) 다른 창 — 보조 모니터에서 답하는 학생 · 일지를 쓰는 다른 탭 — 이 쓰고 있으면 잠그지 않는다.
  // 이 탭이 검사 모드(학생이 답하는 중)면 잠그지 않는다: 한 문항을 오래 생각할 수 있다. 잠근 뒤엔 조작이 있어야 다시 재기 시작한다
  useEffect(() => {
    let timer: number | undefined
    let lastWrite = 0
    function lock() {
      if (getTestRun() !== null) {
        arm(IDLE_MS) // 이 탭이 검사 중 — 다음 15분을 다시 잰다 (조작 시각은 건드리지 않는다: 버려진 학생 탭이 다른 창의 잠금을 막지 않게)
        return
      }
      const idle = Date.now() - Number(localStorage.getItem(LAST_ACTIVE_KEY))
      if (idle < IDLE_MS) {
        arm(IDLE_MS - idle) // 다른 창에서 조작이 있었다 — 남은 만큼만 다시 잰다
        return
      }
      rememberFocus()
      if (getToken() !== null) {
        logout("idle") // 접속기록엔 로그아웃(idle)으로 남기고 토큰을 지운다 (P5-4) — 창을 닫는 길은 비밀번호뿐
      }
      setEmail(getSavedEmail() ?? "")
      setReason((current) => current ?? "locked")
    }
    function arm(ms: number) {
      window.clearTimeout(timer)
      timer = window.setTimeout(lock, ms)
    }
    function touch() {
      const now = Date.now()
      if (now - lastWrite >= 1000) {
        lastWrite = now
        localStorage.setItem(LAST_ACTIVE_KEY, String(now)) // 1초에 한 번만 적는다 — 마우스가 움직일 때마다 쓰지 않게
      }
      arm(IDLE_MS)
    }
    const events = ["pointermove", "pointerdown", "keydown", "wheel", "touchstart"] as const
    events.forEach((name) => window.addEventListener(name, touch, { passive: true }))
    touch()
    return () => {
      window.clearTimeout(timer)
      events.forEach((name) => window.removeEventListener(name, touch))
    }
  }, [])

  if (reason === null) {
    return null
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSubmitting(true)
    // 보낼 이메일은 지금 저장된 것(창에 보이는 것) — 없을 때만 입력 칸의 값. 둘을 제출 시점에 정해 보이는 것과 보내는 것이 어긋나지 않게
    const current = getSavedEmail()
    const target = current ?? email
    const loadFailed = expiredDuringLoad() // login()이 지우기 전에 읽어 둔다
    try {
      await login(target, password) // 맞으면 새 토큰이 저장된다 — 아래 화면의 다음 요청부터 그 토큰으로 간다
      // 불러오다(GET) 만료됐으면 그 화면은 빈 채로 멈춰 있다(효과는 저절로 다시 돌지 않는다) → 새로 불러온다.
      // 이 창을 연 사람(sessionEmail)과 다른 이메일로 열었어도 새로 — 떠난 사람이 불러 둔 화면이 다음 사람에게 보이지 않게(새로 불러오면 남의 케이스는 404, 홈은 제 것).
      // 저장 · 제출하다 만료됐으면 새로 불러오지 않는다 — 쓰던 글이 그대로 있고, 같은 단추를 한 번 더 누르면 된다
      const reload = loadFailed || (sessionEmail !== null && target !== sessionEmail)
      resetExpired()
      setPassword("")
      setReason(null)
      if (reload) {
        window.location.reload()
      } else {
        restoreFocus()
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("비밀번호가 맞지 않습니다.")
      } else {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    } finally {
      setSubmitting(false)
    }
  }

  // 다른 계정으로: 토큰과 저장된 이메일을 지우고 로그인 화면으로. 쓰던 글은 사라지므로 한 번 묻는다 — 잠긴 자리엔 상담사가 아닌 사람이 올 수 있다
  function handleLogout() {
    if (!window.confirm("저장하지 않은 내용은 사라집니다. 다른 계정으로 로그인할까요?")) {
      return
    }
    logout() // 토큰이 남아 있으면(만료만 됐을 때) 기록도 남긴다 — 잠긴 뒤라면 지우기만 (P5-4)
    clearSavedEmail()
    navigate("/login", { replace: true })
  }

  return (
    <div className="relogin-backdrop" role="dialog" aria-modal="true" aria-labelledby="relogin-title">
      <section className="login relogin">
        {testMode ? (
          <>
            <h2 id="relogin-title">선생님 확인이 필요해요</h2>
            <p className="muted">선생님을 불러 주세요. 선생님이 확인하면 이어서 할 수 있어요.</p>
          </>
        ) : (
          <>
            <h2 id="relogin-title">{reason === "locked" ? "잠겼습니다" : "로그인이 만료되었습니다"}</h2>
            <p className="muted">{reason === "locked" ? "쓰던 내용은 그대로 있습니다. 비밀번호를 입력하면 이어서 할 수 있습니다." : "쓰던 내용은 그대로 있습니다. 비밀번호를 다시 입력하면 이어서 할 수 있습니다."}</p>
          </>
        )}
        <form onSubmit={handleSubmit}>
          {savedEmail && !testMode && <p className="relogin-email">{savedEmail}</p>}
          {!savedEmail && (
            // 저장된 이메일이 없을 때만(이 기능 전에 로그인한 채로 만료된 경우) 묻는다
            <label>
              {testMode ? "상담사 이메일" : "이메일"}
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
            </label>
          )}
          <label>
            {testMode ? "상담사 비밀번호" : "비밀번호"}
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={testMode ? "new-password" : "current-password"} // 학생 화면에선 브라우저가 저장된 비밀번호를 채워 주지 않게
              autoFocus
              required
            />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button type="submit" disabled={submitting}>
            {submitting ? "확인 중…" : testMode ? "확인" : reason === "locked" ? "잠금 풀기" : "다시 로그인"}
          </button>
        </form>
        {!testMode && (
          <button type="button" className="link-button" onClick={handleLogout}>다른 계정으로 로그인</button>
        )}
      </section>
    </div>
  )
}

export default SessionExpired
