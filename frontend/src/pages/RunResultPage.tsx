import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router"

import { ApiError, getRun } from "../api"
import { ALERT_LEVEL_LABEL, MODE_LABEL } from "../labels"
import type { AlertLevel, PastChoice, RunDetail, RunItemOut } from "../types"

// 서버 시각("2026-10-22T09:02:13+09:00", 한국 시간)을 화면 글자로. 글자에서 바로 잘라 쓴다 — Date로 바꾸면 이 PC의 시간대가 끼어들 수 있어서
function dateText(iso: string): string {
  return `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일` // "10월 22일"
}

function timeText(iso: string): string {
  const hour = Number(iso.slice(11, 13))
  const minute = Number(iso.slice(14, 16))
  return `${hour < 12 ? "오전" : "오후"} ${hour % 12 === 0 ? 12 : hour % 12}시 ${minute}분` // "오전 9시 2분"
}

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
// 지난 회차 비교 · 추이 그래프 · 알림 확인 처리 · 상담사 메모는 P4에서
function RunResultPage() {
  const { runId = "" } = useParams() // 주소 /runs/:runId의 값 (글자)
  const navigate = useNavigate()
  const location = useLocation()
  const [detail, setDetail] = useState<RunDetail | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("")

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

  return (
    <section className="result">
      <div className="result-head">
        <button type="button" className="link-button" onClick={goBack}>← 돌아가기</button>
        <h2>
          <span className="result-student">{detail.student.display_code}</span> {detail.assessment.name} 결과
        </h2>
        <span className="result-when">
          {dateText(detail.started_at)} · {MODE_LABEL[detail.mode]} · {timeText(detail.started_at)}
          {finishedAt !== null ? ` – ${timeText(finishedAt)}` : " 시작"}
        </span>
        {headline && (
          <span className="result-flag" data-level={headline}>{headline === "crisis" ? "위기 문항 응답" : "확인 권장"}</span>
        )}
      </div>

      {/* 제출 전: 지금까지의 답. 화면 실시였으면 여기서 이어서 실시할 수 있다 (저장된 답부터, 2-5 ②-b) */}
      {finishedAt === null && (
        <div className="result-open">
          <p>아직 제출 전입니다 — 지금까지 {seenCount} / {detail.items.length}문항의 답입니다.</p>
          {detail.mode === "onscreen" && (
            <>
              <button type="button" onClick={() => navigate(`/runs/${detail.id}/take`)}>이어서 실시</button>
              <p className="result-small">누르면 이 화면이 학생용 검사 모드로 바뀌고, 저장된 답 다음 문항부터 이어집니다.</p>
            </>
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
                  <li key={alert.id} data-level={alert.level}>
                    <span className="result-clock">{alert.created_at.slice(11, 19)}</span>
                    <span>
                      {alert.detail}
                      <span className="result-alert-level">
                        {ALERT_LEVEL_LABEL[alert.level]}{alert.answer_changed && " · 답 바뀜"}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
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
