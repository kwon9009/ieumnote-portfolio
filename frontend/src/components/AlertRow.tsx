import { Link } from "react-router"

import { clockText, dayText, studentLabel } from "../format"
import { ALERT_LEVEL_LABEL } from "../labels"
import type { AlertRowOut } from "../types"
import StudentLabel from "./StudentLabel"

// 알림 한 줄 — 홈 알림 내역(4-1)과 머리말 알림 창(F2)이 같은 부품: 학생 · 내용(결과 화면 링크) · 단계(위기 응답 · 확인 권장) · 시각 · 확인한 사람, 미확인이면 '확인하기'.
// 단계는 두 단계 모두 글자로 — 색만으로 알리지 않는다 (F4-4, 피드백 ⑨)
function AlertRow({ alert, today, busy, onAck }: {
  alert: AlertRowOut
  today: string // '오늘 · 어제'를 가르는 기준
  busy: boolean // 확인 처리 중 — '확인하기'를 잠근다 (두 번 누르기 방지)
  onAck: (alertId: number) => void
}) {
  return (
    // data-acked : 확인한 알림은 흐리게, 미확인 위기 알림의 시각 줄은 점토색 (시안)
    <li className="alert-item" data-level={alert.level} data-acked={alert.acknowledged_at !== null}>
      {alert.run_id !== null
        ? <Link to={`/runs/${alert.run_id}`}><b><StudentLabel student={alert} /></b> {alert.detail}</Link>
        : <span><b><StudentLabel student={alert} /></b> {alert.detail}</span>}
      <span className="alert-when">
        {ALERT_LEVEL_LABEL[alert.level]}{alert.answer_changed && ", 답 바뀜"}, {dayText(alert.created_at, today)} {clockText(alert.created_at)},{" "}
        {alert.acknowledged_at === null ? "미확인" : `${alert.acknowledged_by_name ?? "상담사"} 확인`}
      </span>
      {alert.acknowledged_at === null && (
        <button type="button" className="line-button ack-button" disabled={busy} onClick={() => onAck(alert.id)} aria-label={`확인: ${studentLabel(alert)} ${alert.detail}`}>
          확인
        </button>
      )}
    </li>
  )
}

export default AlertRow
