import { Link } from "react-router"

import { clockText, dayText, studentLabel } from "../format"
import { ALERT_LEVEL_LABEL } from "../labels"
import type { AlertRowOut } from "../types"
import StudentLabel from "./StudentLabel"

// 알림 창과 검사 결과 화면에서 쓰는 알림 한 줄
function AlertRow({
  alert,
  today,
  busy,
  onAck,
}: {
  alert: AlertRowOut
  today: string // '오늘', '어제'를 가르는 기준일
  busy: boolean
  onAck: (alertId: number) => void
}) {
  return (
    <li className="alert-item" data-level={alert.level} data-acked={alert.acknowledged_at !== null}>
      {alert.run_id !== null ? (
        <Link to={`/runs/${alert.run_id}`}>
          <b>
            <StudentLabel student={alert} />
          </b>{" "}
          {alert.detail}
        </Link>
      ) : (
        <span>
          <b>
            <StudentLabel student={alert} />
          </b>{" "}
          {alert.detail}
        </span>
      )}
      <span className="alert-when">
        {ALERT_LEVEL_LABEL[alert.level]}
        {alert.answer_changed && ", 답 바뀜"}, {dayText(alert.created_at, today)}{" "}
        {clockText(alert.created_at)},{" "}
        {alert.acknowledged_at === null
          ? "미확인"
          : `${alert.acknowledged_by_name ?? "상담사"} 확인`}
      </span>
      {alert.acknowledged_at === null && (
        <button
          type="button"
          className="line-button ack-button"
          disabled={busy}
          onClick={() => onAck(alert.id)}
          aria-label={`확인: ${studentLabel(alert)} ${alert.detail}`}
        >
          확인
        </button>
      )}
    </li>
  )
}

export default AlertRow
