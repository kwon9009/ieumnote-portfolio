import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { useNavigate } from "react-router"

import {
  ApiError,
  EMAIL_KEY,
  enterTrial,
  LOCK_EVENT,
  LOCK_KEY,
  LOCK_TICKET_EVENT,
  SESSION_EXPIRED_EVENT,
  TOKEN_KEY,
  clearLockTicket,
  clearSavedEmail,
  expiredDuringLoad,
  getLockTicket,
  getSavedEmail,
  getToken,
  lockNow,
  login,
  logout,
  resetExpired,
  tokenSubject,
  unlockWithPin,
  type LockTicket,
} from "../api"
import { getTestRun } from "../testMode"
import { TRIAL } from "../trial"
import TrialDoor from "./TrialDoor"

const IDLE_LOCK_MINUTES = 15
const IDLE_MS = IDLE_LOCK_MINUTES * 60 * 1000
// 다른 창에서 쓰고 있으면 잠그지 않도록 마지막 조작 시각을 창끼리 공유한다
const LAST_ACTIVE_KEY = "ieumnote.lastActive"

// 로그인이 만료되거나 화면이 잠기면 화면 위에 띄우는 로그인 창
//
// 로그인 화면으로 보내면 쓰던 일지나 입력 중인 응답이 사라지므로, 화면은 그대로 두고 비밀번호나 PIN만 다시 받는다
// PIN은 잠금 토큰(LOCK_KEY)이 있는 브라우저에서만 쓸 수 있고, 만료됐을 때는 비밀번호가 필요하다
// 검사 모드는 학생이 보는 화면이라 상담사의 이메일을 보여 주지 않는다
function SessionExpired() {
  const navigate = useNavigate()
  // expired: 서버가 401로 응답, locked: 자리 비움이나 잠금 버튼
  const [reason, setReason] = useState<"expired" | "locked" | null>(null)
  const reasonRef = useRef<"expired" | "locked" | null>(null) // storage 이벤트를 처리할 때 지금 상태를 읽는다
  reasonRef.current = reason
  // 잠근 직후에는 없다가 서버의 응답이 오면 생긴다
  const [ticket, setTicket] = useState<LockTicket | null>(getLockTicket)
  const [usePin, setUsePin] = useState(true)
  const [pin, setPin] = useState("")
  // 이 창을 연 사람. 다른 사람이 로그인하면 화면을 새로 불러온다
  const [sessionEmail] = useState(getSavedEmail)
  const [sessionSub] = useState(() => tokenSubject(getToken())) // 이 창을 연 상담사의 번호
  const returnFocus = useRef<HTMLElement | null>(null) // 잠기기 전에 초점이 있던 곳
  const restorePending = useRef(false)
  const savedEmail = getSavedEmail() // 있으면 비밀번호만 묻는다
  const [email, setEmail] = useState(savedEmail ?? "")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const testMode = getTestRun() !== null

  // Modal이 떠 있으면 그 창을 기억한다. 창 밖의 버튼으로 돌아가면 Esc와 Tab이 창에 닿지 않는다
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

  function restoreFocus() {
    restorePending.current = true
  }

  // 가려 둔 화면이 다시 그려진 뒤에야 초점을 옮길 수 있다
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
      setEmail(getSavedEmail() ?? "") // 그사이 저장된 이메일이 바뀌었을 수 있다
      setReason((current) => current ?? "expired") // 잠긴 상태에서 401을 받아도 '만료'로 바꾸지 않는다
    }
    // 다른 창에서 잠그거나 로그아웃하면 이 창도 잠근다
    const onStorage = (event: StorageEvent) => {
      if (event.key === TOKEN_KEY && event.newValue === null) {
        rememberFocus()
        setEmail(getSavedEmail() ?? "")
        setTicket(getLockTicket())
        setUsePin(true)
        setReason((current) => current ?? "locked")
      } else if (
        event.key === TOKEN_KEY &&
        event.newValue !== null &&
        sessionSub !== null &&
        tokenSubject(event.newValue) === sessionSub &&
        (getTestRun() !== null || reasonRef.current !== null)
      ) {
        // 같은 상담사가 다른 창에서 잠금을 풀면 이 창도 이어서 쓴다. 다른 상담사의 토큰이면 잠긴 채로 둔다
        if (expiredDuringLoad()) {
          window.location.reload()
          return
        }
        reopen(false)
      } else if (event.key === LOCK_KEY) {
        setTicket(getLockTicket())
      } else if (event.key === EMAIL_KEY) {
        setEmail(event.newValue ?? "") // 다른 창에서 로그인한 사람의 이메일로 맞춘다
      }
    }
    // 잠금 버튼. 토큰이 지워지면 다른 창도 storage 이벤트로 함께 잠긴다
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
    const onTicket = () => setTicket(getLockTicket()) // 잠금 토큰이 도착하면 비밀번호 칸이 PIN 칸으로 바뀐다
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

  // 15분 동안 조작이 없으면 잠근다. 검사 모드에서는 학생이 한 문항을 오래 생각할 수 있어 잠그지 않는다
  useEffect(() => {
    let timer: number | undefined
    let lastWrite = 0
    function lock() {
      if (getTestRun() !== null) {
        arm(IDLE_MS) // 마지막 조작 시각은 바꾸지 않는다. 열어 둔 학생 탭이 다른 창의 잠금을 막지 않게 한다
        return
      }
      const idle = Date.now() - Number(localStorage.getItem(LAST_ACTIVE_KEY))
      if (idle < IDLE_MS) {
        arm(IDLE_MS - idle) // 다른 창에서 조작했으면 남은 시간만큼 다시 잰다
        return
      }
      rememberFocus()
      if (getToken() !== null) {
        lockNow("idle")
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
        localStorage.setItem(LAST_ACTIVE_KEY, String(now)) // 1초에 한 번만 저장한다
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

  // 만료됐을 때는 잠금 토큰이 없어 비밀번호만 받는다
  const pinMode = reason === "locked" && ticket !== null && ticket.has_pin && usePin

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    setSubmitting(true)
    // 화면에 보이는 이메일로 보낸다
    const current = getSavedEmail()
    const target = current ?? email
    const loadFailed = expiredDuringLoad() // login()이 지우기 전에 읽어 둔다
    try {
      await login(target, password)
      // 불러오다가 만료된 화면은 비어 있고, 다른 사람이 로그인하면 앞 사람의 화면이 남으므로 새로 불러온다
      // 저장하다가 만료됐으면 쓰던 글이 남도록 그대로 둔다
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

  // 틀리면 서버가 남은 횟수를 알려 주고, 모두 틀리면 비밀번호 칸으로 바뀐다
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
      setTicket(getLockTicket()) // 423이면 잠금 토큰이 지워져 있다
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setSubmitting(false)
    }
  }

  // 체험판 방문자는 비밀번호를 모르므로 버튼으로 다시 들어간다
  async function reenter() {
    const loadFailed = expiredDuringLoad()
    await enterTrial()
    reopen(loadFailed)
  }

  function handleLogout() {
    if (!window.confirm("저장하지 않은 내용은 사라집니다. 다른 계정으로 로그인할까요?")) {
      return
    }
    logout() // 토큰이 남아 있으면 접속기록에 로그아웃을 남긴다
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
    <div
      className="relogin-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="relogin-title"
    >
      <section className="login relogin">
        {testMode ? (
          <>
            <h2 id="relogin-title">선생님 확인이 필요해요</h2>
            <p className="muted">선생님을 불러 주세요. 선생님이 확인하면 이어서 할 수 있어요.</p>
          </>
        ) : (
          <>
            <h2 id="relogin-title">
              {reason === "locked" ? "잠겼습니다" : "로그인이 만료되었습니다"}
            </h2>
            <p className="muted">작성 중인 내용은 그대로 유지됩니다.</p>
          </>
        )}
        {TRIAL ? (
          <TrialDoor
            label={testMode ? "확인" : reason === "locked" ? "잠금 해제" : "다시 들어가기"}
            enter={reenter}
          />
        ) : (
          <form onSubmit={pinMode ? handlePinSubmit : handleSubmit}>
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
                  autoComplete="one-time-code" // 저장된 비밀번호가 자동으로 채워지지 않게 한다
                  autoFocus
                  required
                />
              </label>
            ) : (
              <>
                {!savedEmail && (
                  <label>
                    {testMode ? "상담사 이메일" : "이메일"}
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      autoComplete="username"
                      required
                    />
                  </label>
                )}
                <label>
                  {testMode ? "상담사 비밀번호" : "비밀번호"}
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    // 학생 화면에서는 저장된 비밀번호를 채우지 않는다
                    autoComplete={testMode ? "new-password" : "current-password"}
                    autoFocus
                    required
                  />
                </label>
              </>
            )}
            {error && <p className="form-error">{error}</p>}
            <button type="submit" disabled={submitting}>
              {submitting
                ? "확인 중…"
                : testMode
                  ? "확인"
                  : reason === "locked"
                    ? "잠금 해제"
                    : "다시 로그인"}
            </button>
          </form>
        )}
        <div className="relogin-links">
          {reason === "locked" && ticket?.has_pin && !TRIAL && (
            <button type="button" className="link-button relogin-switch" onClick={switchMode}>
              {usePin ? "비밀번호로 풀기" : "PIN으로 풀기"}
            </button>
          )}
          {!testMode && !TRIAL && (
            <button type="button" className="link-button relogin-other" onClick={handleLogout}>
              다른 계정으로 로그인
            </button>
          )}
        </div>
      </section>
    </div>
  )
}

export default SessionExpired
