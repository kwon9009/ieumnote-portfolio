import { useEffect, useRef, useState, type RefObject } from "react"
import { Link } from "react-router"

import { ApiError, backupNow, getBackupStatus } from "../api"
import { clockText, dayText, todayISO } from "../format"
import type { BackupAttention, BackupStatus } from "../types"

// 사이드바의 이름 버튼과 관리 창. 백업 상태를 보여 주고 바로 백업할 수 있다
function ManageMenu({
  name,
  attention,
  open,
  onOpen,
  onChanged,
}: {
  name: string
  attention: BackupAttention // 마지막으로 폴링한 값
  open: boolean
  onOpen: (open: boolean) => void
  onChanged: () => void // 백업한 뒤 이름 버튼의 표시를 다시 맞춘다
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
        onOpen(false)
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
      const active = document.activeElement
      // 날짜 창(Modal)은 이 창이 열려 있으면 Esc를 처리하지 않는다
      const inModal = active instanceof Element && active.closest(".modal") !== null
      if (
        panel.current?.contains(active) ||
        active === button.current ||
        active === document.body ||
        inModal
      ) {
        event.preventDefault()
        onOpen(false)
        if (!inModal) {
          const modal = document.querySelector<HTMLElement>(".modal")
          ;(modal ?? button.current)?.focus() // 날짜 창이 떠 있으면 버튼 대신 그 창으로 초점을 돌려준다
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

  // 닫기 버튼이 사라지면 초점이 body로 가므로 연 자리로 돌려준다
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

function ManagePanel({
  panelRef,
  onClose,
  onChanged,
}: {
  panelRef: RefObject<HTMLDivElement | null>
  onClose: () => void
  onChanged: () => void
}) {
  const [backup, setBackup] = useState<BackupStatus | null>(null) // null이면 불러오는 중
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  // 누를 때마다 줄을 새로 그려 같은 문장도 스크린 리더가 다시 읽게 한다
  const [attempt, setAttempt] = useState(0)
  const nowButton = useRef<HTMLButtonElement>(null)
  const refocus = useRef(false) // 백업하는 동안 버튼이 비활성화되어 초점을 잃으므로 끝나면 되돌린다
  const today = todayISO()

  useEffect(() => {
    let stale = false // 창을 닫은 뒤에 온 응답은 버린다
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
    return () => {
      stale = true
    }
  }, [])

  useEffect(() => {
    if (!busy && refocus.current) {
      refocus.current = false
      if (document.activeElement === document.body) {
        nowButton.current?.focus()
      }
    }
  }, [busy])

  // 백업에 실패하면(503) 상태 줄에 이유가 나오므로 오류를 따로 띄우지 않는다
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
        setError(message) // 이미 백업 중(409)이거나 연결이 끊겼을 때
      }
    } finally {
      setBusy(false)
      setAttempt((count) => count + 1)
      onChanged()
    }
  }

  return (
    <div
      ref={panelRef}
      id="manage-panel"
      className="header-panel manage-panel"
      role="dialog"
      aria-labelledby="manage-panel-title"
    >
      <div className="header-panel-head">
        <h3 id="manage-panel-title" tabIndex={-1}>
          관리
        </h3>
        <button type="button" className="line-button modal-close" onClick={onClose}>
          닫기
        </button>
      </div>
      {/* 내용이 바뀌면 스크린 리더가 읽도록 항상 그려 둔다 */}
      <div className="manage-status" role="status">
        {backup === null ? (
          !error && <p className="muted">불러오는 중…</p>
        ) : (
          <BackupLines key={attempt} backup={backup} today={today} />
        )}
        {error && <p className="form-error">{error}</p>}
      </div>
      <button
        ref={nowButton}
        type="button"
        className="line-button manage-now"
        disabled={busy}
        onClick={backUp}
      >
        {busy ? "백업 중…" : "지금 백업"}
      </button>
      <Link to="/me" className="manage-me" onClick={onClose}>
        내 정보
      </Link>
      <Link to="/planned" className="manage-planned" onClick={onClose}>
        준비 중인 기능
      </Link>
    </div>
  )
}

// 백업 폴더를 볼 수 없으면(USB를 뺐을 때 등) 백업이 없다고 적지 않는다
function BackupLines({ backup, today }: { backup: BackupStatus; today: string }) {
  // 실패는 없지만 마지막 백업이 이틀 넘게 지났을 때
  const stale = backup.attention === "backup" && backup.failure === null
  return (
    <>
      {backup.last_at !== null ? (
        <p className="manage-line">
          마지막 백업: {dayText(backup.last_at, today)} {clockText(backup.last_at)}
        </p>
      ) : backup.running ? (
        <p className="muted">백업 중…</p>
      ) : (
        backup.failure === null && <p className="muted">아직 백업이 없습니다.</p>
      )}
      {backup.failure !== null && <p className="form-error">{backup.failure}</p>}
      {stale && (
        <p className="form-error">마지막 백업이 이틀 넘게 지났습니다. '지금 백업'을 눌러 주세요.</p>
      )}
    </>
  )
}

export default ManageMenu
