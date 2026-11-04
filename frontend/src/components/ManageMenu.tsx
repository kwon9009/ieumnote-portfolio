import { useEffect, useRef, useState, type RefObject } from "react"
import { Link } from "react-router"

import { ApiError, backupNow, getBackupStatus } from "../api"
import { clockText, dayText, todayISO } from "../format"
import type { BackupAttention, BackupStatus } from "../types"

// 헤더 이름 버튼 + '관리' 창 (F5-2b, 결정 31 ④ · 43): 백업 상태 한 줄과 '지금 백업'. 알림 창과 같은 틀 — 버튼 바로 뒤로 펼쳐지는 창(모달이 아님),
// Esc · 바깥 누르기 · '닫기' · 다른 화면으로 가면 닫힌다(초점은 이름 버튼 — 날짜 창이 떠 있으면 그 창으로). 헤더 창은 한 번에 하나라 열림은 AppLayout이 정한다.
// 백업에 문제가 있으면(헤더 폴링의 backup_attention) 이름 뒤에 황토색 점 하나 — 평소엔 아무것도 없다(결정 46). 점은 CSS로 그려 버튼 글자엔 들어가지 않는다
function ManageMenu({ name, attention, open, onOpen, onChanged }: {
  name: string // 로그인한 상담사 이름 — 버튼 글자는 '{이름} 선생님' 그대로
  attention: BackupAttention // 헤더 폴링의 마지막 값
  open: boolean
  onOpen: (open: boolean) => void
  onChanged: () => void // '지금 백업' 뒤 — 헤더 표시를 바로 다시 맞춘다(다음 폴링을 기다리지 않게)
}) {
  const button = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node
      if (!panel.current?.contains(target) && !button.current?.contains(target)) {
        onOpen(false) // 바깥을 누르면 닫는다 (버튼은 제 onClick이 여닫는다)
      }
    }
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.isComposing || document.querySelector(".relogin-backdrop")) {
        return // 잠금 · 만료 창이 떠 있으면 가로채지 않는다
      }
      const active = document.activeElement
      const inModal = active instanceof Element && active.closest(".modal") !== null // 날짜 창 안 — 날짜 창은 헤더 창이 있으면 Esc를 양보한다
      if (panel.current?.contains(active) || active === button.current || active === document.body || inModal) {
        event.preventDefault()
        onOpen(false)
        if (!inModal) {
          const modal = document.querySelector<HTMLElement>(".modal")
          ;(modal ?? button.current)?.focus() // 연 자리로 — 날짜 창이 떠 있으면 그 창으로(창 밖 버튼에 남으면 Esc · Tab이 창에 닿지 않는다), 아니면 이름 버튼으로
        }
      }
    }
    document.addEventListener("mousedown", onPointerDown)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("mousedown", onPointerDown)
      document.removeEventListener("keydown", onKey)
    }
  }, [open, onOpen])

  // '닫기': Esc와 같이 초점을 연 자리로 돌려준다 — 버튼이 사라지면 초점이 body로 떨어진다
  function dismiss() {
    onOpen(false)
    const modal = document.querySelector<HTMLElement>(".modal")
    ;(modal ?? button.current)?.focus()
  }

  const mark = attention === "db" ? "DB 이상" : attention === "backup" ? "백업 확인 필요" : ""
  return (
    <>
      <button
        ref={button}
        type="button"
        className="line-button manage-button"
        aria-expanded={open}
        aria-controls="manage-panel"
        aria-label={mark ? `${name} 선생님, 관리, ${mark}` : `${name} 선생님, 관리`}
        data-attention={attention !== null}
        data-nav="manage"
        title="관리"
        onClick={() => onOpen(!open)}
      >
        <span className="nav-label">{name} 선생님</span>
      </button>
      {open && <ManagePanel panelRef={panel} onClose={dismiss} onChanged={onChanged} />}
    </>
  )
}

// 창의 내용: 열 때 한 번 받는다. '지금 백업'은 끝난 상태로 줄을 바꾼다 — '백업했습니다' 같은 문장은 따로 두지 않는다(줄이 지금 시각으로 바뀐다)
function ManagePanel({ panelRef, onClose, onChanged }: {
  panelRef: RefObject<HTMLDivElement | null>
  onClose: () => void
  onChanged: () => void
}) {
  const [backup, setBackup] = useState<BackupStatus | null>(null) // null = 불러오는 중
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0) // '지금 백업'을 누를 때마다 — 줄을 새로 넣어 글이 같아도 스크린 리더가 다시 읽게
  const nowButton = useRef<HTMLButtonElement>(null)
  const refocus = useRef(false) // '백업 중…'으로 누를 수 없게 되는 순간 초점이 body로 떨어진다 — 끝나면 버튼으로 되돌린다
  const today = todayISO()

  useEffect(() => {
    let stale = false // 받는 사이에 창을 닫으면 늦게 온 응답을 버린다
    getBackupStatus()
      .then((status) => {
        if (!stale) {
          setBackup(status)
        }
      })
      .catch((err) => {
        if (!stale) {
          setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
        }
      })
    return () => { stale = true }
  }, [])

  useEffect(() => {
    if (!busy && refocus.current) {
      refocus.current = false
      if (document.activeElement === document.body) {
        nowButton.current?.focus() // 날짜 창이 떠 있어도 다음 Tab이 그 창으로 끌려가지 않게
      }
    }
  }, [busy])

  // 지금 백업: 끝난 상태로 줄을 바꾸고 헤더 표시를 다시 맞춘다. 백업 실패(503)는 상태의 실패 줄이 까닭을 말한다 — 같은 문장을 두 번 쓰지 않게
  async function backUp() {
    if (busy) {
      return
    }
    refocus.current = document.activeElement === nowButton.current
    setBusy(true)
    setError("")
    try {
      setBackup(await backupNow())
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."
      if (err instanceof ApiError && err.status === 503) {
        try {
          setBackup(await getBackupStatus())
        } catch {
          setError(message)
        }
      } else {
        setError(message) // 409(이미 백업 중) · 연결 끊김
      }
    } finally {
      setBusy(false)
      setAttempt((count) => count + 1)
      onChanged()
    }
  }

  return (
    <div ref={panelRef} id="manage-panel" className="header-panel manage-panel" role="dialog" aria-labelledby="manage-panel-title">
      <div className="header-panel-head">
        <h3 id="manage-panel-title" tabIndex={-1}>관리</h3>
        <button type="button" className="line-button modal-close" onClick={onClose}>닫기</button>
      </div>
      {/* 늘 있는 자리 — 줄이 바뀌면 스크린 리더가 읽는다 */}
      <div className="manage-status" role="status">
        {backup === null ? (
          !error && <p className="muted">불러오는 중…</p>
        ) : (
          <BackupLines key={attempt} backup={backup} today={today} />
        )}
        {error && <p className="form-error">{error}</p>}
      </div>
      <button ref={nowButton} type="button" className="line-button manage-now" disabled={busy} onClick={backUp}>
        {busy ? "백업 중…" : "지금 백업"}
      </button>
      {/* 학교 설정 (F14-a): 학교 이름 · Wee 설치 · 2학기 시작일 · 교시 · 내 나이스 값 */}
      <Link to="/settings" className="manage-settings" onClick={onClose}>학교 설정</Link>
      {/* 검사 관리 (F11): 기본 제공 검사 · 등록 검사 · 검사 등록기 */}
      <Link to="/assessments" className="manage-assessments" onClick={onClose}>검사 관리</Link>
      {/* 실적 내보내기 (F9-b): 나이스 업로드 파일 · 대장 · 서식 — 메뉴 4개 상한이라 관리 창에서 연다 */}
      <Link to="/exports" className="manage-exports" onClick={onClose}>실적 내보내기</Link>
      {/* 준비 중인 기능 목록 (결정 63: 헤더에서 이리로 — 헤더는 태블릿 폭에서도 한 줄) */}
      <Link to="/planned" className="manage-planned" onClick={onClose}>준비 중인 기능</Link>
    </div>
  )
}

// 상태 줄: '마지막 백업: 오늘 09:02' 한 줄(보관 수는 두지 않는다 — 결정 48) + 문제가 있으면 그 까닭과 할 일 한 줄(서버가 정한 글 그대로).
// 백업 폴더를 볼 수 없을 때(USB를 뺐을 때 등)는 '아직 백업이 없습니다'라고 하지 않고 까닭만 보인다
function BackupLines({ backup, today }: { backup: BackupStatus; today: string }) {
  const stale = backup.attention === "backup" && backup.failure === null // 실패는 없는데 마지막 백업이 이틀 넘게 지났다
  return (
    <>
      {backup.last_at !== null ? (
        <p className="manage-line">마지막 백업: {dayText(backup.last_at, today)} {clockText(backup.last_at)}</p>
      ) : backup.running ? (
        <p className="muted">백업 중…</p>
      ) : (
        backup.failure === null && <p className="muted">아직 백업이 없습니다.</p>
      )}
      {backup.failure !== null && <p className="form-error">{backup.failure}</p>}
      {stale && <p className="form-error">마지막 백업이 이틀 넘게 지났습니다. '지금 백업'을 눌러 주세요.</p>}
    </>
  )
}

export default ManageMenu
