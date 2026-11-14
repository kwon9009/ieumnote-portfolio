import { Fragment, useEffect, useRef, useState, type RefObject } from "react"

import { ackAlert, ApiError, getAlerts } from "../api"
import { todayISO } from "../format"
import { ALERT_LEVEL_LABEL } from "../labels"
import type { AlertRowOut, PendingAlerts } from "../types"
import AlertRow from "./AlertRow"

// 사이드바 '알림' 단추 + 알림 창 (F2, 피드백 ① — 많아도 전부 확인; 결정 69 — 머리말에서 사이드바로). 수는 사이드바의 폴링(AppLayout)이 준다 — 어느 화면에서든 보인다.
// 창은 단추 아래로 펼쳐지는 목록이다(모달이 아님 — 뒤 화면을 어둡게 가리지 않고, 날짜 창 위에서도 열린다). 미확인은 전부, 확인한 알림은 20건씩 '더 보기'.
// 열 때마다 서버에 열람 기록 한 줄(학생 이름 · 위기 내용이 나오므로). Esc · 바깥 누르기 · '닫기' · 다른 화면으로 가면 닫힌다(Esc · '닫기'는 초점을 버튼으로 — 날짜 창이 떠 있으면 그 창으로 — 돌려준다).
// 헤더 창(알림 · 관리)은 한 번에 하나라 열림은 AppLayout이 정한다(F5-2b)
function AlertsMenu({ pending, onChanged, open, onOpen }: {
  pending: PendingAlerts | null // 머리말 폴링의 마지막 값 — 아직 모르면 null
  onChanged: () => void // 창에서 확인 처리를 했을 때 — 머리말 수와 홈 화면을 바로 다시 맞춘다
  open: boolean // AppLayout이 연 화면의 주소와 함께 기억한다 — 다른 화면으로 가면(줄의 결과 링크 포함) 저절로 닫힌다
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
        onOpen(false) // 바깥을 누르면 닫는다 (버튼은 제 onClick이 여닫는다)
      }
    }
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.isComposing || document.querySelector(".relogin-backdrop")) {
        return // 잠금 · 만료 창이 떠 있으면 가로채지 않는다
      }
      const active = document.activeElement
      const inModal = active instanceof Element && active.closest(".modal") !== null // 날짜 창 안 — 날짜 창은 헤더 창이 있으면 Esc를 양보한다(F5-2b)
      if (panel.current?.contains(active) || active === button.current || active === document.body || inModal) {
        event.preventDefault()
        onOpen(false)
        if (!inModal) {
          const modal = document.querySelector<HTMLElement>(".modal")
          ;(modal ?? button.current)?.focus() // 연 자리로 — 날짜 창이 떠 있으면 그 창으로(창 밖 단추에 남으면 Esc · Tab이 창에 닿지 않는다), 아니면 단추로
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

  // '닫기': Esc와 같이 초점을 연 자리로 돌려준다 — 버튼이 사라지면 초점이 body로 떨어진다(F5-2b)
  function dismiss() {
    onOpen(false)
    const modal = document.querySelector<HTMLElement>(".modal")
    ;(modal ?? button.current)?.focus()
  }

  const unacked = pending?.unacked ?? 0
  const crisis = pending?.crisis_unacked ?? 0 // 그중 아직 위기 응답인 것 — 수 배지가 점토색, 낭독기 이름엔 'M건' (F4-4 사용자 리뷰: 글자 뱃지 없이 예전처럼)
  return (
    <>
      <button
        ref={button}
        type="button"
        className="line-button alerts-button"
        aria-expanded={open}
        aria-controls="alerts-panel"
        aria-label={unacked > 0 ? `알림, 미확인 ${unacked}건${crisis > 0 ? `, ${ALERT_LEVEL_LABEL.crisis} ${crisis}건` : ""}` : "알림"}
        data-crisis={crisis > 0}
        data-nav="alerts"
        title="알림"
        onClick={() => onOpen(!open)}
      >
        <span className="nav-label">알림</span>{unacked > 0 && <span className="alerts-count">{unacked}</span>}
      </button>
      {open && <AlertsPanel panelRef={panel} onClose={() => onOpen(false)} onDismiss={dismiss} onChanged={onChanged} />}
    </>
  )
}

// 창의 내용: 열 때 한 번 받는다(미확인 전부 + 확인한 알림 20건). 확인 처리는 그 줄만 고친다 — 줄이 사라지지 않고 '○○ 확인'으로 남아 무엇을 했는지 보인다
function AlertsPanel({ panelRef, onClose, onDismiss, onChanged }: {
  panelRef: RefObject<HTMLDivElement | null>
  onClose: () => void // 결과 링크를 눌러 다른 화면으로 갈 때
  onDismiss: () => void // '닫기' — 초점을 연 자리로
  onChanged: () => void
}) {
  const [unacked, setUnacked] = useState<AlertRowOut[] | null>(null) // null = 불러오는 중
  const [acked, setAcked] = useState<AlertRowOut[]>([])
  const [more, setMore] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)
  const [acking, setAcking] = useState<number | null>(null)
  const [error, setError] = useState("")
  const today = todayISO()

  useEffect(() => {
    let stale = false // 받는 사이에 창을 닫으면 늦게 온 응답을 버린다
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
    return () => { stale = true }
  }, [])

  // '더 보기': 받은 확인한 알림의 마지막 번호로 이어 받는다. 창에서 방금 확인한 오래된 알림이 다음 장에 다시 오면 겹치지 않게 뺀다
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

  // 확인 처리(4-2와 같은 주소): 그 줄을 '○○ 확인'으로 바꾸고, 머리말 수 · 홈을 다시 맞춘다. 단추가 사라지니 초점은 창 제목으로
  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    setError("")
    try {
      const done = await ackAlert(alertId)
      setUnacked((rows) => rows && rows.map((row) => (
        row.id === alertId ? { ...row, acknowledged_at: done.acknowledged_at, acknowledged_by_name: done.acknowledged_by_name } : row
      )))
      onChanged()
      document.getElementById("alerts-panel-title")?.focus()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setAcking(null)
    }
  }

  const left = unacked?.filter((row) => row.acknowledged_at === null).length ?? 0
  // 미확인은 급한 것부터 묶는다 (F22-f): 위기 응답이 확인 권장 사이에 묻히지 않게. 묶음 안에서는 새것부터.
  // 급한 정도로 묶는 것은 IBM Carbon의 알림 문서를 따랐다. 한꺼번에 확인하는 버튼은 두지 않는다(학생을 하나씩 본다)
  const groups: [string, AlertRowOut[]][] = [
    [`미확인 ${ALERT_LEVEL_LABEL.crisis}`, (unacked ?? []).filter((row) => row.level === "crisis")],
    [`미확인 ${ALERT_LEVEL_LABEL.check}`, (unacked ?? []).filter((row) => row.level !== "crisis")],
  ]
  return (
    // 줄의 결과 링크를 누르면 닫는다 — 같은 주소로 가는 링크여도
    <div
      ref={panelRef}
      id="alerts-panel"
      className="header-panel alerts-panel"
      role="dialog"
      aria-labelledby="alerts-panel-title"
      onClick={(event) => { if ((event.target as HTMLElement).closest("a")) onClose() }}
    >
      <div className="header-panel-head">
        <h3 id="alerts-panel-title" tabIndex={-1}>알림</h3>  {/* tabIndex -1 : 확인 처리 뒤 초점을 받을 수 있게 (Tab 순서엔 안 들어감) */}
        {left > 0 && <span className="badge-crisis">미확인 {left}</span>}
        <button type="button" className="line-button modal-close" onClick={onDismiss}>닫기</button>
      </div>
      {error && <p className="form-error">{error}</p>}
      {unacked === null ? (
        !error && <p className="muted">불러오는 중…</p>
      ) : unacked.length === 0 && acked.length === 0 ? (
        <p className="muted">알림이 없습니다.</p>
      ) : (
        <>
          {/* 오래된 미확인도 맨 위에 둔다: 확인한 알림 뒤로 묻히지 않게 */}
          {groups.map(([title, rows]) => rows.length > 0 && (
            <Fragment key={title}>
              <p className="alerts-section">{title}</p>
              <ul className="alert-list">
                {rows.map((alert) => <AlertRow key={alert.id} alert={alert} today={today} busy={acking !== null} onAck={ack} />)}
              </ul>
            </Fragment>
          ))}
          {acked.length > 0 && (
            <>
              <p className="alerts-section">확인한 알림</p>
              <ul className="alert-list">
                {acked.map((alert) => <AlertRow key={alert.id} alert={alert} today={today} busy={acking !== null} onAck={ack} />)}
              </ul>
            </>
          )}
          {more && (
            <button type="button" className="link-button alerts-more" disabled={loadingMore} onClick={loadMore}>
              {loadingMore ? "불러오는 중…" : "더 보기"}
            </button>
          )}
        </>
      )}
    </div>
  )
}

export default AlertsMenu
