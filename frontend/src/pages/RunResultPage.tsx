import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router"

import { ackAlert, ApiError, getRun } from "../api"
import { clockText, dateText, timeText } from "../format"
import { ALERT_LEVEL_LABEL, MODE_LABEL } from "../labels"
import type { AlertLevel, PastChoice, RunDetail, RunItemOut } from "../types"

// 문항 한 줄의 '응답' 칸: 고른 보기 이름, 아니면 건너뜀 · 아직 안 봄(제출 전)
function answerText(item: RunItemOut): string {
  if (item.status === "answered") {
    return item.label ?? ""
  }
  return item.status === "skipped" ? "건너뜀" : "아직 안 봄"
}

// 바뀌기 전 답 하나: "며칠 동안 09:12"
function pastText(old: PastChoice): string {
  const choice = old.skipped ? "건너뜀" : (old.label ?? "")
  return old.at ? `${choice} ${old.at.slice(11, 16)}` : choice
}

// 검사 결과 상세(④) — design/RunDetail.dc.html. 상담사용: 문항별 응답 · 점수 · 학생의 말, 총점 · 구간, 위기 알림, 권고
// 지난 회차 비교 · 추이 그래프(4-3) · 상담사 메모는 P4에서 (알림 확인 처리는 4-2에서 들어옴)
function RunResultPage() {
  const { runId = "" } = useParams() // 주소 /runs/:runId의 값 (글자)
  const navigate = useNavigate()
  const location = useLocation()
  const [detail, setDetail] = useState<RunDetail | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("") // 불러오기 실패 — 결과 대신 보여 준다
  const [ackError, setAckError] = useState("") // 확인 처리 실패 — 결과는 그대로 두고 알림 목록 아래에 알려만 준다
  const [acking, setAcking] = useState<number | null>(null) // 확인 처리 중인 알림 — 버튼을 잠근다

  // 처음 그려진 뒤(그리고 주소의 실시 번호가 바뀌면): 결과를 불러온다. 서버는 열 때마다 열람 기록을 남긴다
  useEffect(() => {
    async function load() {
      try {
        setDetail(await getRun(runId))
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [runId])

  // 알림 확인 처리(4-2): 서버가 누가 · 언제를 남기고, 화면은 그 알림 줄만 응답으로 고친다
  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    setAckError("")
    try {
      const done = await ackAlert(alertId)
      setDetail((current) => current && {
        ...current,
        alerts: current.alerts.map((alert) => (alert.id === alertId
          ? { ...alert, acknowledged_by: done.acknowledged_by, acknowledged_by_name: done.acknowledged_by_name, acknowledged_at: done.acknowledged_at }
          : alert)),
      })
      document.getElementById(`alert-${alertId}`)?.focus() // 버튼이 글로 바뀌니 초점을 그 알림 줄에 둔다
    } catch (err) {
      setAckError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setAcking(null)
    }
  }

  // 돌아가기: 들어온 곳으로. 주소를 직접 쳐서 연 첫 페이지면 학생 목록으로 (검사 시작 화면과 같은 방식)
  function goBack() {
    if (location.key === "default") {
      navigate("/students")
    } else {
      navigate(-1)
    }
  }

  if (error) {
    return (
      <section>
        <p className="form-error">{error}</p>
        <Link to="/students">← 학생 목록으로</Link>
      </section>
    )
  }
  if (detail === null) {
    return <p className="muted">결과를 불러오는 중…</p>
  }

  const finishedAt = detail.finished_at // 비어 있으면 제출 전
  const skippedCount = detail.items.filter((item) => item.status === "skipped").length
  const seenCount = detail.items.filter((item) => item.status !== "unanswered").length // 답했거나 건너뛴 문항

  // 문항 번호 → 그 문항 알림의 지금 상태. 위기 알림이 하나라도 그대로면 crisis가 이긴다
  const alertLevel: Record<number, AlertLevel> = {}
  for (const alert of detail.alerts) {
    if (alert.item_no !== null && alertLevel[alert.item_no] !== "crisis") {
      alertLevel[alert.item_no] = alert.level
    }
  }
  // 머리에 띄울 표시: 위기 > 확인 권장 > 없음
  const headline: AlertLevel | null = detail.alerts.some((alert) => alert.level === "crisis")
    ? "crisis"
    : detail.alerts.length > 0 ? "check" : null
  // 시각: 화면 실시는 시작–제출. 종이(2-6)는 머리의 날짜가 실시일(학생이 답한 날)이고, 여기엔 상담사가 입력(채점)한 때 — 다른 날이면 날짜도
  const whenText = detail.mode === "paper"
    ? (finishedAt !== null
      ? `입력 ${finishedAt.slice(0, 10) === detail.started_at.slice(0, 10) ? "" : `${dateText(finishedAt, detail.started_at)} `}${timeText(finishedAt)}`
      : "입력 전")
    : `${timeText(detail.started_at)}${finishedAt !== null ? ` – ${timeText(finishedAt)}` : " 시작"}`

  return (
    <section className="result">
      <div className="result-head">
        <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>
        <h2>
          <span className="result-student">{detail.student.display_code}</span> {detail.assessment.name} 결과
        </h2>
        <span className="result-when">
          {dateText(detail.started_at)} · {MODE_LABEL[detail.mode]} · {whenText}
        </span>
        {headline && (
          <span className="result-flag" data-level={headline}>{headline === "crisis" ? "위기 문항 응답" : "확인 권장"}</span>
        )}
      </div>

      {/* 제출 전: 지금까지의 답. 화면 실시면 이어서 실시(저장된 답부터, 2-5 ②-b), 종이면 이어서 입력(2-6) */}
      {finishedAt === null && (
        <div className="result-open">
          <p>아직 제출 전입니다 — 지금까지 {seenCount} / {detail.items.length}문항의 답입니다.</p>
          {detail.mode === "onscreen" && (
            <>
              <button type="button" onClick={() => navigate(`/runs/${detail.id}/take`)}>이어서 실시</button>
              <p className="result-small">누르면 이 화면이 학생용 검사 모드로 바뀌고, 저장된 답 다음 문항부터 이어집니다.</p>
            </>
          )}
          {detail.mode === "paper" && (
            <button type="button" onClick={() => navigate(`/runs/${detail.id}/paper`)}>이어서 입력</button>
          )}
        </div>
      )}

      <div className="result-columns">
        <div className="result-main">
          <h3 className="result-label">문항별 응답</h3>
          <div className="result-row result-row-head"><span>문항</span><span>응답</span><span>점수</span></div>
          <ol className="result-items">
            {detail.items.map((item) => (
              // data-alert : 이 문항에 알림이 있으면 그 상태(crisis · check) — 위기면 줄 전체를 점토색으로
              <li key={item.no} className="result-item" data-alert={alertLevel[item.no]}>
                <div className="result-row">
                  <span>
                    {item.no}. {item.text}
                    {item.crisis_item && <span className="badge-crisis">위기 문항</span>}
                  </span>
                  <span className="result-answer" data-status={item.status}>{answerText(item)}</span>
                  <span className="result-score">{item.score ?? "—"}</span>
                </div>
                {/* 학생의 말은 그 문항 줄 안에 (화면 표기 규칙 2026-09-10) */}
                {item.note && (
                  <p className="result-note">
                    <span className="result-note-label">학생의 말</span>
                    <span className="result-note-text">"{item.note}"</span>
                  </p>
                )}
                {/* 바뀌기 전 답들 — 종이의 '지운 흔적' (2-4 ②-b) */}
                {item.history.length > 0 && (
                  <p className="result-history">바꾼 기록 · {item.history.map(pastText).join(" → ")} → 지금 답</p>
                )}
              </li>
            ))}
          </ol>
        </div>

        <aside className="result-side">
          <div>
            <h3 className="result-label">총점</h3>
            {detail.total_score !== null ? (
              <>
                <p className="result-total">
                  <span className="result-total-number" data-crisis={detail.crisis_flag}>{detail.total_score}</span>
                  <span>/ {detail.max_score} · {detail.band_label}</span>
                  {detail.total_prorated && <span className="badge-soon">환산</span>}
                </p>
                {detail.total_prorated && (
                  <p className="result-small">건너뛴 문항 {skippedCount}개 — 답한 문항으로 비례 환산한 점수입니다.</p>
                )}
              </>
            ) : finishedAt !== null ? (
              <p className="result-small">총점 없음 — 건너뛴 문항이 {skippedCount}개라 이 검사의 무응답 규칙상 총점을 내지 않습니다.</p>
            ) : (
              <p className="result-small">제출하면 채점됩니다.</p>
            )}
          </div>

          <div>
            <h3 className="result-label">위기 알림</h3>
            {detail.alerts.length === 0 ? (
              <p className="result-small">없음</p>
            ) : (
              <ul className="result-alerts">
                {detail.alerts.map((alert) => (
                  <li key={alert.id} id={`alert-${alert.id}`} tabIndex={-1} data-level={alert.level}>
                    <span className="result-clock">{alert.created_at.slice(11, 19)}</span>
                    <span>
                      {alert.detail}
                      <span className="result-alert-level">
                        {ALERT_LEVEL_LABEL[alert.level]}{alert.answer_changed && " · 답 바뀜"}
                      </span>
                      {/* 확인 처리(4-2): 누가 · 언제 확인했는지, 아직이면 확인하기 */}
                      <span className="result-alert-ack">
                        {alert.acknowledged_at !== null
                          ? `${alert.acknowledged_by_name ?? "상담사"} 확인 · ${dateText(alert.acknowledged_at, detail.started_at)} ${clockText(alert.acknowledged_at)}`
                          : <button type="button" className="ack-button" disabled={acking !== null} onClick={() => ack(alert.id)}>확인하기</button>}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {ackError && <p className="form-error result-small">{ackError}</p>}
          </div>

          {detail.band_guidance && (
            <div>
              <h3 className="result-label">권고</h3>
              <p className="result-guidance">{detail.band_guidance}</p>
              {detail.cutoff_note && <p className="result-small">{detail.cutoff_note}</p>}
            </div>
          )}

          <p className="result-foot">이 결과는 선별 참고 정보이며 진단이 아닙니다 · 최종 판단과 개입 결정은 상담사가 합니다</p>
        </aside>
      </div>
    </section>
  )
}

export default RunResultPage
