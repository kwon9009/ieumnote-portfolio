import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router"

import { ackAlert, ApiError, deleteRun, getRun } from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, useGoBack } from "../back"
import { DocEndRow } from "../components/DocSigns"
import DocTitle from "../components/DocTitle"
import KeepWords from "../components/KeepWords"
import { RecordColumns, form4When } from "../components/RecordExport"
import StudentLabel from "../components/StudentLabel"
import { clockText, dateText, seatText, timeText, todayISO, weekdayText } from "../format"
import { ALERT_LEVEL_LABEL, MODE_LABEL } from "../labels"
import type { AlertLevel, PastChoice, RunDetail, RunGate, RunItemOut, RunMode } from "../types"

function answerText(item: RunItemOut, mode: RunMode, stopped: boolean): string {
  if (item.status === "answered") {
    return item.label ?? ""
  }
  if (item.status === "skipped") {
    return "무응답"
  }
  if (stopped && item.no > 0) {
    return "묻지 않음" // 먼저 묻는 질문에서 끝난 실시
  }
  return mode === "paper" ? "미입력" : "아직 안 봄"
}

// 먼저 묻는 질문을 문항과 같은 모양으로 바꿔 표의 맨 위에 둔다. 번호 0은 화면에 적지 않는다
function gateRow(gate: RunGate): RunItemOut {
  return {
    no: 0,
    text: gate.text,
    crisis_item: false,
    status: gate.status,
    value: gate.value,
    label: gate.label,
    score: null,
    group: null,
    counted: false,
    risk: false,
    note: null,
    answered_at: gate.answered_at,
    history: gate.history,
  }
}

function resultRows(detail: RunDetail): RunItemOut[] {
  return detail.gate ? [gateRow(detail.gate), ...detail.items] : detail.items
}

// "며칠 동안 09:12"
function pastText(old: PastChoice): string {
  const choice = old.skipped ? "무응답" : (old.label ?? "")
  return old.at ? `${choice} ${old.at.slice(11, 16)}` : choice
}

// 묶음에서 총점에 들어가지 않은 점수는 괄호로 적는다
function scoreText(item: RunItemOut): string {
  if (item.score === null) return "-"
  return item.counted ? String(item.score) : `(${item.score})`
}

// "9~12번, 13~14번", 이어지지 않으면 "9, 11번". 묶음이 없는 검사면 null
function groupRanges(items: RunItemOut[]): string | null {
  const byGroup = new Map<string, number[]>()
  for (const item of items) {
    if (item.group) byGroup.set(item.group, [...(byGroup.get(item.group) ?? []), item.no])
  }
  if (byGroup.size === 0) return null
  return [...byGroup.values()]
    .map((nos) => {
      const contiguous = nos.every((no, i) => i === 0 || no === nos[i - 1] + 1)
      return contiguous && nos.length > 1
        ? `${nos[0]}~${nos[nos.length - 1]}번`
        : `${nos.join(", ")}번`
    })
    .join(", ")
}

// 화면과 서류에서 함께 쓰는 문장
const GROUP_NOTE =
  "은 원판에서 한 문항 안의 여러 진술입니다. 묶음마다 가장 높은 점수 하나만 총점에 들어가고, 괄호 점수는 넣지 않은 것입니다."
const FOOT_NOTE = "선별 참고용 검사이며 진단이 아닙니다"

// 화면 실시는 시작과 제출 시각까지, 종이 실시는 학생이 답한 날만 적는다
function sheetWhen(detail: RunDetail): string {
  const start = detail.started_at
  if (detail.mode === "paper") {
    return `${start.slice(0, 4)}년 ${start.slice(5, 7)}월 ${start.slice(8, 10)}일(${weekdayText(start.slice(0, 10))[0]})`
  }
  if (detail.finished_at === null) {
    return `${form4When(start, null)} 시작`
  }
  const sameDay = detail.finished_at.slice(0, 10) === start.slice(0, 10)
  return `${form4When(start, null)}~${sameDay ? clockText(detail.finished_at) : form4When(detail.finished_at, null)}`
}

// 결과 화면을 인쇄할 때만 보이는 서류. 성명, 학년/반, 검사일시는 교육부 Wee 가이드 서식 7의 칸 이름을 따른다
function ResultSheet({
  detail,
  alertLevel,
  groupNote,
  seenCount,
  skippedCount,
}: {
  detail: RunDetail
  alertLevel: Record<number, AlertLevel> // 문항 번호별 알림 상태
  groupNote: string | null // 묶음이 있는 검사만. 묶음의 문항 번호
  seenCount: number
  skippedCount: number
}) {
  const finishedAt = detail.finished_at
  const categorical = detail.assessment.scoring === "category" // 총점 대신 위험 구분으로 채점하는 검사
  return (
    <div className="case-sheet result-sheet">
      <DocTitle>
        <h2 className="case-sheet-title">검사 결과</h2>
      </DocTitle>
      <table className="form-table case-sheet-table">
        <RecordColumns />
        <tbody>
          <tr>
            <th>성명</th>
            <td>{detail.student.name}</td>
            <th>학년/반</th>
            <td>{seatText(detail.student.display_code)}</td>
          </tr>
          <tr>
            <th>검사</th>
            <td>{detail.assessment.name}</td>
            <th>방식</th>
            <td>{MODE_LABEL[detail.mode]}</td>
          </tr>
          <tr>
            <th>출력일</th>
            <td>{todayISO()}</td>
            <th>검사일시</th>
            <td>{sheetWhen(detail)}</td>
          </tr>
          {detail.mode === "paper" && finishedAt !== null && (
            <tr>
              <th>입력</th>
              <td colSpan={3}>{form4When(finishedAt, null)}</td>
            </tr>
          )}
        </tbody>
      </table>
      <table className="form-table case-sheet-table">
        <RecordColumns />
        <tbody>
          {finishedAt === null && (
            <tr>
              <th>{categorical ? "위험 구분" : "총점"}</th>
              <td colSpan={3}>
                실시 중, {seenCount} / {detail.items.length}문항
              </td>
            </tr>
          )}
          {finishedAt !== null && categorical && (
            <tr>
              <th>위험 구분</th>
              <td colSpan={3}>{detail.band_label ?? `없음, 무응답 ${skippedCount}개`}</td>
            </tr>
          )}
          {finishedAt !== null && !categorical && detail.total_score === null && (
            <tr>
              <th>총점</th>
              <td colSpan={3}>없음, 무응답 {skippedCount}개</td>
            </tr>
          )}
          {finishedAt !== null && detail.total_score !== null && (
            <tr>
              <th>총점</th>
              <td>
                {detail.total_score} / {detail.max_score}
                {detail.total_prorated && " (무응답 보정)"}
                {detail.total_prorated && (
                  <span className="doc-session">
                    무응답 {skippedCount}개, 답한 문항으로 비례 계산한 총점
                  </span>
                )}
              </td>
              <th>수준</th>
              <td>{detail.band_label ?? ""}</td>
            </tr>
          )}
          {detail.band_guidance && (
            <tr>
              <th>권고</th>
              <td colSpan={3}>
                {detail.band_guidance}
                {detail.cutoff_note && <span className="doc-session">{detail.cutoff_note}</span>}
              </td>
            </tr>
          )}
          <tr>
            <th>위기 알림</th>
            <td colSpan={3}>
              {detail.alerts.length === 0 && "없음"}
              {detail.alerts.map((alert) => (
                <span key={alert.id} className="doc-session result-sheet-alert">
                  {alert.created_at.slice(0, 10)} {clockText(alert.created_at)} {alert.detail},{" "}
                  {ALERT_LEVEL_LABEL[alert.level]}
                  {alert.answer_changed && ", 답 바뀜"},{" "}
                  {alert.acknowledged_at !== null
                    ? `${alert.acknowledged_by_name ?? "상담사"} 확인 ${alert.acknowledged_at.slice(0, 10)} ${clockText(alert.acknowledged_at)}`
                    : "미확인"}
                </span>
              ))}
            </td>
          </tr>
        </tbody>
      </table>
      {/* 여러 장으로 인쇄되어도 첫 장에서 점수와 함께 읽히도록 여기에 둔다 */}
      <p className="result-sheet-note">{FOOT_NOTE}</p>
      {detail.assessment.source && <p className="result-sheet-note">{detail.assessment.source}</p>}

      <h3 className="case-sheet-bar">문항별 응답</h3>
      <table className="form-table case-sheet-table result-sheet-items">
        {/* 세로선이 위 표와 같은 자리에 오도록 폭을 맞춘다 */}
        <colgroup>
          <col />
          <col className="result-sheet-answer" />
          <col className="result-sheet-score" />
        </colgroup>
        <thead>
          <tr>
            <th>문항</th>
            <th>응답</th>
            <th>{categorical ? "위험 응답" : "점수"}</th>
          </tr>
        </thead>
        <tbody>
          {resultRows(detail).map((item) => (
            <tr key={item.no} data-alert={alertLevel[item.no]}>
              <td>
                {item.no > 0 && `${item.no}. `}
                {item.text}
                {item.crisis_item && <span className="result-sheet-tag">위기 문항</span>}
                {item.note && <span className="doc-session">{`학생의 말: "${item.note}"`}</span>}
                {item.history.length > 0 && (
                  <span className="doc-session">
                    변경 전의 답: {item.history.map(pastText).join(", ")}
                  </span>
                )}
              </td>
              <td>{answerText(item, detail.mode, detail.stopped)}</td>
              <td>{categorical ? (item.risk ? "해당" : "") : scoreText(item)}</td>
            </tr>
          ))}
          {/* 표 뒤에 따로 두면 다음 장에 홀로 남을 수 있어 표의 마지막 줄로 둔다 */}
          {groupNote && (
            <DocEndRow span={3} signs={false}>
              <p className="result-sheet-note">
                {groupNote}
                {GROUP_NOTE}
              </p>
            </DocEndRow>
          )}
        </tbody>
      </table>
    </div>
  )
}

const RESULT_PARENTS = [HOME, STUDENT, CASE, SCHEDULE, CLASS_SESSION] // 돌아갈 수 있는 앞 화면

function RunResultPage() {
  const { runId = "" } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [detail, setDetail] = useState<RunDetail | null>(null) // null이면 불러오는 중
  const [error, setError] = useState("")
  const [ackError, setAckError] = useState("") // 결과는 그대로 두고 알림 아래에 보여 준다
  const [acking, setAcking] = useState<number | null>(null) // 확인 처리 중인 알림
  const [deleteError, setDeleteError] = useState("")
  const [deleting, setDeleting] = useState(false)
  const goBack = useGoBack(
    RESULT_PARENTS,
    detail === null ? "/students" : `/students/${detail.student.id}`,
  )

  // 열 때마다 서버에 열람 기록이 남는다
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

  async function ack(alertId: number) {
    if (acking !== null) {
      return
    }
    setAcking(alertId)
    setAckError("")
    try {
      const done = await ackAlert(alertId)
      setDetail(
        (current) =>
          current && {
            ...current,
            alerts: current.alerts.map((alert) =>
              alert.id === alertId
                ? {
                    ...alert,
                    acknowledged_by: done.acknowledged_by,
                    acknowledged_by_name: done.acknowledged_by_name,
                    acknowledged_at: done.acknowledged_at,
                  }
                : alert,
            ),
          },
      )
      document.getElementById(`alert-${alertId}`)?.focus() // 버튼이 사라지므로 초점을 그 알림으로 옮긴다
    } catch (err) {
      setAckError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setAcking(null)
    }
  }

  // 답이 하나도 없는 제출 전 실시만 지울 수 있다
  async function remove() {
    if (detail === null) {
      return
    }
    const studentScreen =
      detail.mode === "onscreen" ? " 검사 모드가 아직 열려 있다면 먼저 닫아 주세요." : ""
    if (!window.confirm(`이 검사를 삭제할까요?${studentScreen}`)) {
      return
    }
    setDeleting(true)
    setDeleteError("")
    try {
      await deleteRun(detail.id)
      goBack({ replace: true }) // 뒤로 가기로 지운 실시에 돌아오지 않게 한다
    } catch (err) {
      setDeleteError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      setDeleting(false)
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
  // 답했거나 건너뛴 문항의 수
  const seenCount = detail.items.filter((item) => item.status !== "unanswered").length

  const groupNote = groupRanges(detail.items) // 묶음이 있는 검사(CATS-2)만

  // 문항 번호별 알림 상태. 하나라도 crisis면 crisis
  const alertLevel: Record<number, AlertLevel> = {}
  for (const alert of detail.alerts) {
    if (alert.item_no !== null && alertLevel[alert.item_no] !== "crisis") {
      alertLevel[alert.item_no] = alert.level
    }
  }
  const headline: AlertLevel | null = detail.alerts.some((alert) => alert.level === "crisis")
    ? "crisis"
    : detail.alerts.length > 0
      ? "check"
      : null
  // 종이 실시는 상담사가 입력한 시각을 적는다
  const whenText =
    detail.mode === "paper"
      ? finishedAt !== null
        ? `입력 ${finishedAt.slice(0, 10) === detail.started_at.slice(0, 10) ? "" : `${dateText(finishedAt, detail.started_at)} `}${timeText(finishedAt)}`
        : "" // 입력 전에는 날짜와 방식만 적는다
      : `${timeText(detail.started_at)}${finishedAt !== null ? `부터 ${timeText(finishedAt)}까지` : " 시작"}`

  const categorical = detail.assessment.scoring === "category" // 총점 대신 위험 구분으로 채점하는 검사
  const rows = resultRows(detail)

  return (
    <section className="result">
      <button type="button" className="link-button" onClick={() => goBack()}>
        ← 돌아가기
      </button>
      <ResultSheet
        detail={detail}
        alertLevel={alertLevel}
        groupNote={groupNote}
        seenCount={seenCount}
        skippedCount={skippedCount}
      />
      <div className="result-head">
        <h2>
          <Link
            className="result-student"
            to={
              detail.student.case_id !== null
                ? `/cases/${detail.student.case_id}`
                : `/students/${detail.student.id}`
            }
          >
            <StudentLabel student={detail.student} />
          </Link>{" "}
          <KeepWords text={detail.assessment.name} /> 결과
        </h2>
        <span className="result-when">
          {dateText(detail.started_at)} {MODE_LABEL[detail.mode]}
          {whenText && `, ${whenText}`}
        </span>
        {detail.assessment.source && (
          <span className="result-source">{detail.assessment.source}</span>
        )}
        {headline && (
          <span className="result-flag" data-level={headline}>
            {ALERT_LEVEL_LABEL[headline]}
          </span>
        )}
        <button type="button" className="line-button print-button" onClick={() => window.print()}>
          인쇄
        </button>
      </div>

      {/* 학급 검사에서 마치지 못한 실시도 여기서 이어서 실시할 수 있다 */}
      {finishedAt === null && (
        <div className="result-open">
          <p>
            실시 중, {seenCount} / {detail.items.length}문항
          </p>
          {(detail.mode === "onscreen" || detail.mode === "class") && (
            // 검사 모드를 마친 뒤 뒤로 가기로 점수가 보이지 않게 한다
            <button
              type="button"
              className="fill-button"
              onClick={() =>
                navigate(`/runs/${detail.id}/take`, { replace: location.key !== "default" })
              }
            >
              이어서 실시
            </button>
          )}
          {detail.mode === "paper" && (
            // 입력 화면의 '돌아가기'가 결과 화면을 건너뛰게 한다
            <button
              type="button"
              className="fill-button"
              onClick={() =>
                navigate(`/runs/${detail.id}/paper`, { replace: location.key !== "default" })
              }
            >
              이어서 입력
            </button>
          )}
          {/* 잘못 시작한 실시는 지울 수 있다 */}
          {seenCount === 0 && detail.gate?.status !== "answered" && (
            <button type="button" className="line-button" disabled={deleting} onClick={remove}>
              {deleting ? "삭제 중…" : "이 검사 삭제"}
            </button>
          )}
          {deleteError && <p className="form-error result-small">{deleteError}</p>}
        </div>
      )}

      {(finishedAt !== null || detail.alerts.length > 0) && (
        <div className="result-summary">
          {finishedAt !== null && (
            <div className="result-card">
              <h3 className="result-label">{categorical ? "위험 구분" : "총점"}</h3>
              {categorical ? (
                detail.band_label !== null ? (
                  <p className="result-total">
                    <span className="result-category" data-crisis={detail.crisis_flag}>
                      {detail.band_label}
                    </span>
                  </p>
                ) : (
                  <p className="result-small">구분 없음, 무응답 {skippedCount}개</p>
                )
              ) : detail.total_score !== null ? (
                <>
                  <p className="result-total">
                    <span className="result-total-number" data-crisis={detail.crisis_flag}>
                      {detail.total_score}
                    </span>
                    <span>
                      / {detail.max_score}, {detail.band_label}
                    </span>
                    {detail.total_prorated && <span className="result-badge">무응답 보정</span>}
                  </p>
                  {detail.total_prorated && (
                    <p className="result-small">
                      무응답 {skippedCount}개, 답한 문항으로 비례 계산한 총점
                    </p>
                  )}
                </>
              ) : (
                <p className="result-small">총점 없음, 무응답 {skippedCount}개</p>
              )}
            </div>
          )}

          <div className="result-card result-card-alerts">
            <h3 className="result-label">위기 알림</h3>
            {detail.alerts.length === 0 ? (
              <p className="result-small">없음</p>
            ) : (
              <ul className="result-alerts">
                {detail.alerts.map((alert) => (
                  <li
                    key={alert.id}
                    id={`alert-${alert.id}`}
                    tabIndex={-1}
                    data-level={alert.level}
                    data-acked={alert.acknowledged_at !== null}
                  >
                    <span className="result-clock">{clockText(alert.created_at)}</span>
                    <span>
                      {alert.detail}
                      <span className="result-alert-level">
                        {ALERT_LEVEL_LABEL[alert.level]}
                        {alert.answer_changed && ", 답 바뀜"},{" "}
                        <span className="result-alert-ack">
                          {alert.acknowledged_at !== null
                            ? `${alert.acknowledged_by_name ?? "상담사"} 확인, ${dateText(alert.acknowledged_at, detail.started_at)} ${clockText(alert.acknowledged_at)}`
                            : "미확인"}
                        </span>
                      </span>
                    </span>
                    {alert.acknowledged_at === null && (
                      <button
                        type="button"
                        className="line-button ack-button"
                        disabled={acking !== null}
                        onClick={() => ack(alert.id)}
                      >
                        확인
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {ackError && <p className="form-error result-small">{ackError}</p>}
          </div>

          {detail.band_guidance && (
            <div className="result-card">
              <h3 className="result-label">권고</h3>
              <p className="result-guidance">{detail.band_guidance}</p>
              {detail.cutoff_note && <p className="result-small">{detail.cutoff_note}</p>}
            </div>
          )}
        </div>
      )}

      <div className="result-items-block" data-scoring={detail.assessment.scoring}>
        <h3 className="result-label">문항별 응답</h3>
        <div className="result-row result-row-head">
          <span>문항</span>
          <span>응답</span>
          <span>{categorical ? "위험 응답" : "점수"}</span>
        </div>
        <ol className="result-items">
          {rows.map((item, index) => (
            // data-group-start, data-group-end: 이어진 두 묶음이 붙어 보이지 않게 틈을 둔다
            <li
              key={item.no}
              className="result-item"
              data-alert={alertLevel[item.no]}
              data-group={item.group ?? undefined}
              data-group-start={(item.group && rows[index - 1]?.group !== item.group) || undefined}
              data-group-end={(item.group && rows[index + 1]?.group !== item.group) || undefined}
            >
              <div className="result-row">
                <span>
                  {item.no > 0 && `${item.no}. `}
                  {item.text}
                  {item.crisis_item && <span className="badge-crisis">위기 문항</span>}
                </span>
                <span className="result-answer" data-status={item.status}>
                  {answerText(item, detail.mode, detail.stopped)}
                </span>
                <span
                  className="result-score"
                  data-counted={item.score !== null && !item.counted ? "no" : undefined}
                >
                  {categorical ? (item.risk ? "해당" : "") : scoreText(item)}
                </span>
              </div>
              {item.note && (
                <p className="result-note">
                  <span className="result-note-label">학생의 말</span>
                  <span className="result-note-text">"{item.note}"</span>
                </p>
              )}
              {/* 바뀌기 전의 답 */}
              {item.history.length > 0 && (
                <p className="result-history">
                  변경 기록: {item.history.map(pastText).join(" → ")} → 지금 답
                </p>
              )}
            </li>
          ))}
        </ol>
        {/* 괄호로 적은 점수의 뜻 */}
        {groupNote && (
          <p className="result-small result-group-note">
            {groupNote}
            {GROUP_NOTE}
          </p>
        )}
      </div>

      <p className="result-foot">{FOOT_NOTE}</p>
    </section>
  )
}

export default RunResultPage
