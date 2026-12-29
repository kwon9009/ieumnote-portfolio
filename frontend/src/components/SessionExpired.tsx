import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import { ApiError, EMAIL_KEY, enterTrial, LOCK_EVENT, LOCK_KEY, LOCK_TICKET_EVENT, SESSION_EXPIRED_EVENT, TOKEN_KEY, clearLockTicket, clearSavedEmail, expiredDuringLoad, getLockTicket, getSavedEmail, getToken, lockNow, login, logout, resetExpired, tokenSubject, unlockWithPin, type LockTicket } from "../api"
import { getTestRun } from "../testMode"
import { TRIAL } from "../trial"
import TrialDoor from "./TrialDoor"

const IDLE_LOCK_MINUTES = 15 // 자리 비움 잠금 (4-8): 이만큼 조작이 없으면 잠근다. 설정 화면 없이 값은 여기 하나 — 학운위가 '자동 차단 시간'을 물으면 이 값
const IDLE_MS = IDLE_LOCK_MINUTES * 60 * 1000
const LAST_ACTIVE_KEY = "ieumnote.lastActive" // 같은 브라우저의 어느 창에서든 마지막 조작 시각(localStorage) — 자리 비움은 창이 아니라 PC 기준. 보조 모니터의 학생 창 · 다른 탭이 쓰고 있으면 잠그지 않는다

// 로그인이 만료됐을 때(8시간) 화면 위에 덮는 창 (P5-3). 쓰던 화면 — 일지 초안 · 입력 중인 종이 응답 · 학생이 고른 답 — 은 그대로 두고 비밀번호만 다시 받는다.
// apiFetch가 401을 받으면 알리고(SESSION_EXPIRED_EVENT) 여기서 듣는다. 로그인 화면으로 보내지 않는 이유: 보내면 페이지를 새로 불러와 쓰던 글이 사라진다.
// 검사 모드(학생이 보는 화면)면 상담사 이메일을 보이지 않고 '선생님 확인' 말투로 — 학생은 선생님을 부르면 된다.
// 같은 창이 자리 비움 잠금(4-8)도 맡는다: 15분 동안 조작이 없으면 브라우저의 토큰을 지우고 '잠겼습니다'로 덮는다 — 상담실 PC는 학생 · 담임이 드나드는 자리라
// 담당 학생 전원의 위험도 · 점수가 빈자리에 떠 있으면 안 된다. 서버의 토큰은 그대로이므로 이것은 '화면 가리기'다.
// 잠금은 PIN으로 푼다 (F20-b, 결정 96): 잠글 때 서버가 준 잠금 표(LOCK_KEY)가 이 브라우저에 있고 그 상담사가 PIN을 정해 두었으면 PIN 칸을 먼저 보인다 —
// 다른 상담 도구처럼 숫자 몇 자리로 자리에 돌아온다. '비밀번호로 풀기'는 늘 있고, 만료(401)는 표가 없으니 비밀번호만. 표는 다른 브라우저 · 다른 PC엔 없으니 PIN만으로는 못 들어온다.
function SessionExpired() {
  const navigate = useNavigate()
  const [reason, setReason] = useState<"expired" | "locked" | null>(null) // null = 창 없음. expired = 서버가 401, locked = 자리 비움 · 머리말 잠금
  const reasonRef = useRef<"expired" | "locked" | null>(null) // 한 번 만들어 둔 storage 처리기가 지금 상태를 보려고
  reasonRef.current = reason
  const [ticket, setTicket] = useState<LockTicket | null>(getLockTicket) // 잠금 표 (F20-b) — 있고 PIN이 있으면 PIN 칸. 잠근 직후엔 아직 없다가 서버 답이 오면 생긴다
  const [usePin, setUsePin] = useState(true) // PIN 칸 ↔ 비밀번호 칸 ('비밀번호로 풀기' · 'PIN으로 풀기')
  const [pin, setPin] = useState("")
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

  // 잠긴 창을 걷고 쓰던 자리로 — PIN · 비밀번호 · 다른 창의 새 토큰이 다 이 길로 온다
  function reopen(reload: boolean) {
    resetExpired()
    setPassword("")
    setPin("")
    setError("")
    setReason(null)
    if (reload) {
      window.location.reload()
    } else {
      restoreFocus()
    }
  }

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
        setTicket(getLockTicket())
        setUsePin(true)
        setReason((current) => current ?? "locked")
      } else if (event.key === TOKEN_KEY && event.newValue !== null && sessionSub !== null && tokenSubject(event.newValue) === sessionSub && (getTestRun() !== null || reasonRef.current !== null)) {
        // 같은 상담사가 다른 창에서 풀면(새 토큰) 잠긴 이 창도 이어진다 — 검사 모드 창(보조 모니터의 학생 화면)은 학생 쪽에서 상담사 비밀번호를 치지 않게(F1 검토),
        // 상담사의 다른 탭은 PIN을 탭마다 다시 치지 않게(F20-b). 다른 상담사의 토큰이면 그대로 잠겨 있다(그 사람이 풀면 새로 불러온다)
        if (expiredDuringLoad()) {
          window.location.reload()
          return
        }
        reopen(false)
      } else if (event.key === LOCK_KEY) {
        setTicket(getLockTicket()) // 다른 창이 잠그며 받은 표(또는 지운 표) — 이 창의 PIN 칸도 따라간다
      } else if (event.key === EMAIL_KEY) {
        setEmail(event.newValue ?? "") // 다른 창에서 다른 사람이 로그인했으면 잠긴 창의 이메일도 그 사람으로 — 보이는 이메일과 비밀번호를 맞춰 볼 계정이 어긋나지 않게
      }
    }
    // 머리말 '잠금' 단추 (F1, 피드백 ⑦): 자리 비움을 기다리지 않고 바로 — 토큰을 지우고(접속기록엔 lock) 같은 '잠겼습니다' 창. 다른 창은 토큰이 지워져 storage로 같이 잠긴다
    const onLock = () => {
      rememberFocus()
      if (getToken() !== null) {
        lockNow("lock")
      }
      setEmail(getSavedEmail() ?? "")
      setTicket(getLockTicket())
      setUsePin(true)
      setReason((current) => current ?? "locked")
    }
    const onTicket = () => setTicket(getLockTicket()) // 잠근 뒤 서버가 준 표가 도착 — 비밀번호 칸이 PIN 칸으로 바뀐다
    window.addEventListener(SESSION_EXPIRED_EVENT, show)
    window.addEventListener("storage", onStorage)
    window.addEventListener(LOCK_EVENT, onLock)
    window.addEventListener(LOCK_TICKET_EVENT, onTicket)
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, show)
      window.removeEventListener("storage", onStorage)
      window.removeEventListener(LOCK_EVENT, onLock)
      window.removeEventListener(LOCK_TICKET_EVENT, onTicket)
    }
  }, [sessionSub])

  // 자리 비움 잠금 (4-8): 마우스 움직임 · 누르기 · 키 · 스크롤이 15분 없으면 토큰을 지우고 창을 덮는다 — 쓰던 글은 그대로, PIN이나 비밀번호를 넣으면 이어서.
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
        lockNow("idle") // 접속기록엔 로그아웃(idle)으로 남기고 토큰을 지운다 (P5-4), 잠금 표를 받아 둔다(F20-b) — 창을 닫는 길은 PIN이나 비밀번호뿐
      }
      setEmail(getSavedEmail() ?? "")
      setTicket(getLockTicket())
      setUsePin(true)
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

  const pinMode = reason === "locked" && ticket !== null && ticket.has_pin && usePin // 만료(401)는 표가 없으니 비밀번호만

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
      reopen(loadFailed || (sessionEmail !== null && target !== sessionEmail))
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

  // PIN으로 풀기 (F20-b): 표를 받은 그 상담사의 같은 자리이므로 이메일 확인은 없다. 틀리면 서버가 남은 횟수를 적어 주고, 다 틀리면 표가 끝나 비밀번호 칸으로 넘어간다
  async function handlePinSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSubmitting(true)
    const loadFailed = expiredDuringLoad()
    try {
      await unlockWithPin(pin)
      reopen(loadFailed)
    } catch (err) {
      setPin("")
      setTicket(getLockTicket()) // 423이면 표가 지워져 있다 → 비밀번호 칸
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSubmitting(false)
    }
  }

  // 체험판 (trial.ts): 방문자는 비밀번호를 모르므로 버튼 하나로 다시 들어간다. 불러오다 만료됐으면 화면을 새로 불러오는 것은 비밀번호로 풀 때와 같다
  async function reenter() {
    const loadFailed = expiredDuringLoad()
    await enterTrial()
    reopen(loadFailed)
  }

  // 다른 계정으로: 토큰 · 잠금 표 · 저장된 이메일을 지우고 로그인 화면으로. 쓰던 글은 사라지므로 한 번 묻는다 — 잠긴 자리엔 상담사가 아닌 사람이 올 수 있다
  function handleLogout() {
    if (!window.confirm("저장하지 않은 내용은 사라집니다. 다른 계정으로 로그인할까요?")) {
      return
    }
    logout() // 토큰이 남아 있으면(만료만 됐을 때) 기록도 남긴다 — 잠긴 뒤라면 지우기만 (P5-4)
    clearLockTicket()
    clearSavedEmail()
    navigate("/login", { replace: true })
  }

  function switchMode() {
    setUsePin(!usePin)
    setError("")
    setPin("")
    setPassword("")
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
            <p className="muted">작성 중인 내용은 그대로 유지됩니다.</p>
          </>
        )}
        {TRIAL ? <TrialDoor label={testMode ? "확인" : reason === "locked" ? "잠금 해제" : "다시 들어가기"} enter={reenter} /> : <form onSubmit={pinMode ? handlePinSubmit : handleSubmit}>
          {savedEmail && !testMode && <p className="relogin-email">{savedEmail}</p>}
          {pinMode ? (
            <label>
              {testMode ? "선생님 PIN" : "PIN"}
              <input
                className="relogin-pin"
                type="password"
                inputMode="numeric"
                pattern="[0-9]*"
                maxLength={6}
                value={pin}
                onChange={(e) => setPin(e.target.value.replace(/[^0-9]/g, ""))}
                autoComplete="one-time-code" // 브라우저가 저장된 비밀번호를 채우지 않게
                autoFocus
                required
              />
            </label>
          ) : (
            <>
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
            </>
          )}
          {error && <p className="form-error">{error}</p>}
          <button type="submit" disabled={submitting}>
            {submitting ? "확인 중…" : testMode ? "확인" : reason === "locked" ? "잠금 해제" : "다시 로그인"}
          </button>
        </form>}
        {/* 아래 링크 둘은 왼쪽(푸는 방법 바꾸기)과 오른쪽(다른 계정)으로 떨어뜨린다 — 붙어 있으면 한 문장처럼 읽힌다 (F20-c, 사용자 피드백 2026-11-10) */}
        <div className="relogin-links">
          {reason === "locked" && ticket?.has_pin && !TRIAL && (
            <button type="button" className="link-button relogin-switch" onClick={switchMode}>{usePin ? "비밀번호로 풀기" : "PIN으로 풀기"}</button>
          )}
          {!testMode && !TRIAL && (
            <button type="button" className="link-button relogin-other" onClick={handleLogout}>다른 계정으로 로그인</button>
          )}
        </div>
      </section>
    </div>
  )
}

export default SessionExpired
