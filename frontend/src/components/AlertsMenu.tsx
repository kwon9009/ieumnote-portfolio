import { Fragment, useEffect, useRef, useState, type RefObject } from "react"

import { ackAlert, ApiError, getAlerts } from "../api"
import { todayISO } from "../format"
import { ALERT_LEVEL_LABEL } from "../labels"
import type { AlertRowOut, PendingAlerts } from "../types"
import AlertRow from "./AlertRow"

// 사이드바의 알림 버튼과 알림 창
// 알림 창과 관리 창은 한 번에 하나만 열리므로 열림 상태는 AppLayout이 갖는다
function AlertsMenu({
  pending,
  onChanged,
  open,
  onOpen,
}: {
  pending: PendingAlerts | null // 마지막으로 폴링한 값. 아직 없으면 null
  onChanged: () => void // 알림을 확인했을 때. 버튼의 수와 홈 화면을 다시 맞춘다
  open: boolean
  onOpen: (open: boolean) => void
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

  const unacked = pending?.unacked ?? 0
  const crisis = pending?.crisis_unacked ?? 0
  return (
    <>
      <button
        ref={button}
        type="button"
        className="line-button alerts-button"
        aria-expanded={open}
        aria-controls="alerts-panel"
        aria-label={
          unacked > 0
            ? `알림, 미확인 ${unacked}건${crisis > 0 ? `, ${ALERT_LEVEL_LABEL.crisis} ${crisis}건` : ""}`
            : "알림"
        }
        data-crisis={crisis > 0}
        data-nav="alerts"
        title="알림"
        onClick={() => onOpen(!open)}
      >
        <span className="nav-label">알림</span>
        {unacked > 0 && <span className="alerts-count">{unacked}</span>}
      </button>
      {open && (
        <AlertsPanel
          panelRef={panel}
          onClose={() => onOpen(false)}
          onDismiss={dismiss}
          onChanged={onChanged}
        />
      )}
    </>
  )
}

// 확인한 알림은 목록에서 빼지 않고 확인한 사람을 표시한다
function AlertsPanel({
  panelRef,
  onClose,
  onDismiss,
  onChanged,
}: {
  panelRef: RefObject<HTMLDivElement | null>
  onClose: () => void
  onDismiss: () => void
  onChanged: () => void
}) {
  const [unacked, setUnacked] = useState<AlertRowOut[] | null>(null) // null이면 불러오는 중
  const [acked, setAcked] = useState<AlertRowOut[]>([])
  const [more, setMore] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [acking, setAcking] = useState<number | null>(null)
  const [error, setError] = useState("")
  const today = todayISO()

  useEffect(() => {
    let stale = false // 창을 닫은 뒤에 온 응답은 버린다
    getAlerts()
      .then((page) => {
        if (!stale) {
          setUnacked(page.unacked)
          setAcked(page.acked)
          setMore(page.more)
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

  // 이 창에서 방금 확인한 알림이 다음 묶음에 또 오면 뺀다
  async function loadMore() {
    const last = acked[acked.length - 1]
    if (!last || loadingMore) {
      return
    }
    setLoadingMore(true)
    setError("")
    try {
      const page = await getAlerts(last.id)
      setAcked((rows) => {
        const seen = new Set([...(unacked ?? []), ...rows].map((row) => row.id))
        return [...rows, ...page.acked.filter((row) => !seen.has(row.id))]
      })
      setMore(page.more)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setLoadingMore(false)
    }
  }

  // 확인 버튼이 사라지므로 초점은 창 제목으로 옮긴다
  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    setError("")
    try {
      const done = await ackAlert(alertId)
      setUnacked(
        (rows) =>
          rows &&
          rows.map((row) =>
            row.id === alertId
              ? {
                  ...row,
                  acknowledged_at: done.acknowledged_at,
                  acknowledged_by_name: done.acknowledged_by_name,
                }
              : row,
          ),
      )
      onChanged()
      document.getElementById("alerts-panel-title")?.focus()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setAcking(null)
    }
  }

  const left = unacked?.filter((row) => row.acknowledged_at === null).length ?? 0
  // 위기 응답을 확인 권장보다 먼저 보여 준다
  const groups: [string, AlertRowOut[]][] = [
    [`미확인 ${ALERT_LEVEL_LABEL.crisis}`, (unacked ?? []).filter((row) => row.level === "crisis")],
    [`미확인 ${ALERT_LEVEL_LABEL.check}`, (unacked ?? []).filter((row) => row.level !== "crisis")],
  ]
  return (
    // 지금 화면과 같은 주소의 링크를 눌러도 닫는다
    <div
      ref={panelRef}
      id="alerts-panel"
      className="header-panel alerts-panel"
      role="dialog"
      aria-labelledby="alerts-panel-title"
      onClick={(event) => {
        if ((event.target as HTMLElement).closest("a")) onClose()
      }}
    >
      <div className="header-panel-head">
        <h3 id="alerts-panel-title" tabIndex={-1}>
          알림
        </h3>
        {left > 0 && <span className="badge-crisis">미확인 {left}</span>}
        <button type="button" className="line-button modal-close" onClick={onDismiss}>
          닫기
        </button>
      </div>
      {error && <p className="form-error">{error}</p>}
      {unacked === null ? (
        !error && <p className="muted">불러오는 중…</p>
      ) : unacked.length === 0 && acked.length === 0 ? (
        <p className="muted">알림이 없습니다.</p>
      ) : (
        <>
          {groups.map(
            ([title, rows]) =>
              rows.length > 0 && (
                <Fragment key={title}>
                  <p className="alerts-section">{title}</p>
                  <ul className="alert-list">
                    {rows.map((alert) => (
                      <AlertRow
                        key={alert.id}
                        alert={alert}
                        today={today}
                        busy={acking !== null}
                        onAck={ack}
                      />
                    ))}
                  </ul>
                </Fragment>
              ),
          )}
          {acked.length > 0 && (
            <>
              <p className="alerts-section">확인한 알림</p>
              <ul className="alert-list">
                {acked.map((alert) => (
                  <AlertRow
                    key={alert.id}
                    alert={alert}
                    today={today}
                    busy={acking !== null}
                    onAck={ack}
                  />
                ))}
              </ul>
            </>
          )}
          {more && (
            <button
              type="button"
              className="link-button alerts-more"
              disabled={loadingMore}
              onClick={loadMore}
            >
              {loadingMore ? "불러오는 중…" : "더 보기"}
            </button>
          )}
        </>
      )}
    </div>
  )
}

export default AlertsMenu
