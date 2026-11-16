import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router"

import { ackAlert, ApiError, deleteRun, getRun } from "../api"
import { CASE, CLASS_SESSION, HOME, SCHEDULE, STUDENT, useGoBack } from "../back"
import { DocEndRow } from "../components/DocSigns"
import DocTitle from "../components/DocTitle"
import { RecordColumns, form4When } from "../components/RecordExport"
import { clockText, dateText, seatText, studentLabel, timeText, todayISO, weekdayText } from "../format"
import { ALERT_LEVEL_LABEL, MODE_LABEL } from "../labels"
import type { AlertLevel, PastChoice, RunDetail, RunGate, RunItemOut, RunMode } from "../types"

// 문항 한 줄의 '응답' 칸: 고른 보기 이름, 아니면 무응답 · 아직 안 봄(화면 실시 중) · 미입력(종이 입력 중)
function answerText(item: RunItemOut, mode: RunMode, stopped: boolean): string {
  if (item.status === "answered") {
    return item.label ?? ""
  }
  if (item.status === "skipped") {
    return "무응답"
  }
  if (stopped && item.no > 0) {
    return "묻지 않음" // 먼저 묻는 질문에서 마친 실시 (F23-e): 이 문항은 묻지 않았다
  }
  return mode === "paper" ? "미입력" : "아직 안 봄"
}

// 먼저 묻는 질문 (F23-e, P4 Screener)을 문항 줄과 같은 모양의 한 줄로 만든다. 번호는 0으로 두고 화면은 번호를 적지 않는다.
// 문항별 응답의 표가 이 줄을 맨 위에 둔다(화면과 서류가 같은 줄을 쓴다). 고른 답과 바꾼 기록이 문항과 같은 꼴로 보인다
function gateRow(gate: RunGate): RunItemOut {
  return { no: 0, text: gate.text, crisis_item: false, status: gate.status, value: gate.value, label: gate.label, score: null,
    group: null, counted: false, risk: false, note: null, answered_at: gate.answered_at, history: gate.history }
}

// 문항별 응답에 그릴 줄: 먼저 묻는 질문이 있으면 그 줄을 맨 위에
function resultRows(detail: RunDetail): RunItemOut[] {
  return detail.gate ? [gateRow(detail.gate), ...detail.items] : detail.items
}

// 바뀌기 전 답 하나: "며칠 동안 09:12"
function pastText(old: PastChoice): string {
  const choice = old.skipped ? "무응답" : (old.label ?? "")
  return old.at ? `${choice} ${old.at.slice(11, 16)}` : choice
}

// 점수 칸 글(F19-b): 묶음(group)에서 총점에 들어가지 않은 진술은 괄호로. 점수 칸의 괄호 없는 숫자를 더하면 총점과 같다
function scoreText(item: RunItemOut): string {
  if (item.score === null) return "-"
  return item.counted ? String(item.score) : `(${item.score})`
}

// 묶음 진술의 번호 범위 글: 같은 묶음 이름의 문항 번호를 "9~12번, 13~14번"처럼 (이어지지 않으면 "9, 11번"). 묶음이 없는 검사면 null
function groupRanges(items: RunItemOut[]): string | null {
  const byGroup = new Map<string, number[]>()
  for (const item of items) {
    if (item.group) byGroup.set(item.group, [...(byGroup.get(item.group) ?? []), item.no])
  }
  if (byGroup.size === 0) return null
  return [...byGroup.values()].map((nos) => {
    const contiguous = nos.every((no, i) => i === 0 || no === nos[i - 1] + 1)
    return contiguous && nos.length > 1 ? `${nos[0]}~${nos[nos.length - 1]}번` : `${nos.join(", ")}번`
  }).join(", ")
}

// 화면과 서류가 같이 쓰는 글
const GROUP_NOTE = "은 원판에서 한 문항 안의 여러 진술입니다. 묶음마다 가장 높은 점수 하나만 총점에 들어가고, 괄호 점수는 넣지 않은 것입니다."
const FOOT_NOTE = "선별 참고용 검사이며 진단이 아닙니다"

// 서류의 실시일. 화면 실시와 학급 실시는 시작한 때부터 제출한 때까지 적는다(학생별 상담기록의 상담 일시와 같은 꼴: 연도와 요일, 시작한 시각과 제출한 시각).
// 종이 실시는 학생이 답한 날만 적는다(상담사가 입력한 때는 '입력' 칸에 따로)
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

// 인쇄할 때만 나오는 서류 (F22-i): 결과 화면을 인쇄하면 화면 대신 이 양식이 찍힌다. 케이스의 서류(CaseSheet)와 같은 모양이다.
// 제목은 가운데, 비슷한 항목은 표 하나로 묶는다(누구의 어떤 검사인지, 결과, 문항별 응답). 이름 칸은 가운데에 옅은 바탕이고 세로선은 표마다 같은 자리다.
// 칸의 이름은 결과 화면과 실적 내보내기의 검사 결과 파일에 있는 말 그대로다. 날짜는 연도까지 적는다.
// 맨 위 표의 성명, 학년/반, 검사일시는 교육부 Wee 가이드 [서식 7] 심리평가 보고서(예시)의 칸 이름이다 (F22-j).
// 화면에서는 숨기고(index.css의 화면 규칙 21번) 종이에서는 화면 쪽을 뺀다(인쇄 블록의 끝)
function ResultSheet({ detail, alertLevel, groupNote, seenCount, skippedCount }: {
  detail: RunDetail
  alertLevel: Record<number, AlertLevel> // 문항 번호와 그 문항 알림의 지금 상태
  groupNote: string | null // 묶음 진술이 있는 검사만: 묶음의 문항 번호
  seenCount: number
  skippedCount: number
}) {
  const finishedAt = detail.finished_at
  const categorical = detail.assessment.scoring === "category" // 위험 구분 채점 (F23-a, P4 Screener): 총점 대신 구분, 점수 대신 위험 응답
  return (
    <div className="case-sheet result-sheet">
      <DocTitle><h2 className="case-sheet-title">검사 결과</h2></DocTitle>
      <table className="form-table case-sheet-table">
        <RecordColumns />
        <tbody>
          <tr><th>성명</th><td>{detail.student.name}</td><th>학년/반</th><td>{seatText(detail.student.display_code)}</td></tr>
          <tr><th>검사</th><td>{detail.assessment.name}</td><th>방식</th><td>{MODE_LABEL[detail.mode]}</td></tr>
          <tr><th>출력일</th><td>{todayISO()}</td><th>검사일시</th><td>{sheetWhen(detail)}</td></tr>
          {detail.mode === "paper" && finishedAt !== null && <tr><th>입력</th><td colSpan={3}>{form4When(finishedAt, null)}</td></tr>}
        </tbody>
      </table>
      <table className="form-table case-sheet-table">
        <RecordColumns />
        <tbody>
          {finishedAt === null && <tr><th>{categorical ? "위험 구분" : "총점"}</th><td colSpan={3}>실시 중, {seenCount} / {detail.items.length}문항</td></tr>}
          {finishedAt !== null && categorical && <tr><th>위험 구분</th><td colSpan={3}>{detail.band_label ?? `없음, 무응답 ${skippedCount}개`}</td></tr>}
          {finishedAt !== null && !categorical && detail.total_score === null && <tr><th>총점</th><td colSpan={3}>없음, 무응답 {skippedCount}개</td></tr>}
          {finishedAt !== null && detail.total_score !== null && (
            <tr>
              <th>총점</th>
              <td>
                {detail.total_score} / {detail.max_score}{detail.total_prorated && " (무응답 보정)"}
                {detail.total_prorated && <span className="doc-session">무응답 {skippedCount}개, 답한 문항으로 비례 계산한 총점</span>}
              </td>
              <th>수준</th><td>{detail.band_label ?? ""}</td>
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
                  {alert.created_at.slice(0, 10)} {clockText(alert.created_at)} {alert.detail}, {ALERT_LEVEL_LABEL[alert.level]}{alert.answer_changed && ", 답 바뀜"},{" "}
                  {alert.acknowledged_at !== null
                    ? `${alert.acknowledged_by_name ?? "상담사"} 확인 ${alert.acknowledged_at.slice(0, 10)} ${clockText(alert.acknowledged_at)}`
                    : "미확인"}
                </span>
              ))}
            </td>
          </tr>
        </tbody>
      </table>
      {/* 안내 글과 출처는 점수 바로 아래에 둔다. 문항이 많아 여러 장이 되어도 첫 장에서 점수와 함께 읽힌다 */}
      <p className="result-sheet-note">{FOOT_NOTE}</p>
      {detail.assessment.source && <p className="result-sheet-note">{detail.assessment.source}</p>}

      <h3 className="case-sheet-bar">문항별 응답</h3>
      <table className="form-table case-sheet-table result-sheet-items">
        {/* 문항과 응답 사이의 세로선은 위 표의 세로선(왼쪽에서 62%)과 같은 자리에 선다 */}
        <colgroup>
          <col /><col className="result-sheet-answer" /><col className="result-sheet-score" />
        </colgroup>
        <thead>
          <tr><th>문항</th><th>응답</th><th>{categorical ? "위험 응답" : "점수"}</th></tr>
        </thead>
        <tbody>
          {resultRows(detail).map((item) => (
            // data-alert : 이 문항에 알림이 있으면 그 상태. 위기 응답이 그대로인 줄은 종이에서 굵은 글자로
            <tr key={item.no} data-alert={alertLevel[item.no]}>
              <td>
                {item.no > 0 && `${item.no}. `}{item.text}
                {item.crisis_item && <span className="result-sheet-tag">위기 문항</span>}
                {item.note && <span className="doc-session">{`학생의 말: "${item.note}"`}</span>}
                {item.history.length > 0 && <span className="doc-session">바꾸기 전의 답: {item.history.map(pastText).join(", ")}</span>}
              </td>
              <td>{answerText(item, detail.mode, detail.stopped)}</td>
              <td>{categorical ? (item.risk ? "해당" : "") : scoreText(item)}</td>
            </tr>
          ))}
          {/* 묶음 문항의 안내 글은 표의 마지막 줄로 둔다: 표 뒤에 따로 두면 표가 페이지 끝에서 끝날 때 다음 장에 홀로 남는다 (DocEndRow).
              서명 줄은 두지 않는다(요구 사항 2026-11-15: 검사 쪽 서류에는 넣지 않는다) */}
          {groupNote && <DocEndRow span={3} signs={false}><p className="result-sheet-note">{groupNote}{GROUP_NOTE}</p></DocEndRow>}
        </tbody>
      </table>
    </div>
  )
}

const RESULT_PARENTS = [HOME, STUDENT, CASE, SCHEDULE, CLASS_SESSION]   // 돌아가기가 갈 수 있는 앞 화면 (F18-f) — 실적 내보내기 같은 메뉴 화면에서 왔으면 그 학생 화면으로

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
  const [deleteError, setDeleteError] = useState("") // 빈 실시 지우기 실패 — 결과는 그대로 두고 그 자리에 알려 준다
  const [deleting, setDeleting] = useState(false)
  const goBack = useGoBack(RESULT_PARENTS, detail === null ? "/students" : `/students/${detail.student.id}`)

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

  // 잘못 시작한 실시 지우기(4-2-c): 답이 하나도 없는 '제출 전' 실시만 보여 주고, 규칙은 서버가 지킨다(아니면 409).
  // 지우면 들어온 곳으로(케이스 · 대시보드 · 학생 화면 — 다시 그려지며 지운 실시가 빠진다). 주소를 직접 쳐서 연 첫 페이지면 학생 화면으로
  async function remove() {
    if (detail === null) {
      return
    }
    const studentScreen = detail.mode === "onscreen" ? " 검사 모드가 아직 열려 있다면 먼저 닫아 주세요." : ""
    if (!window.confirm(`이 검사를 지울까요?${studentScreen}`)) {
      return
    }
    setDeleting(true)
    setDeleteError("")
    try {
      await deleteRun(detail.id)
      goBack({ replace: true }) // 돌아가기와 같은 곳으로. replace : 뒤로 가기로 지운 실시에 돌아오지 않게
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
  const seenCount = detail.items.filter((item) => item.status !== "unanswered").length // 답했거나 건너뛴 문항

  const groupNote = groupRanges(detail.items) // 묶음 진술이 있는 검사(CATS-2)만: 표 아래 한 줄 안내 (F19-b)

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
      : "") // 입력 전이면 머리엔 날짜 · 방식만 — 상태는 아래 '실시 중' 한 줄에
    : `${timeText(detail.started_at)}${finishedAt !== null ? `부터 ${timeText(finishedAt)}까지` : " 시작"}`

  const categorical = detail.assessment.scoring === "category" // 위험 구분 채점 (F23-a): 총점 자리에 구분 이름, 점수 칸에 위험 응답(원판 양식의 음영 칸)
  const rows = resultRows(detail) // 문항별 응답의 줄: 먼저 묻는 질문(F23-e)이 있으면 맨 위에

  return (
    <section className="result">
      {/* '돌아가기'는 제목 줄 위에 (F22-e): 케이스, 학생 등록, 검사 시작 화면과 같은 자리 */}
      <button type="button" className="link-button" onClick={() => goBack()}>← 돌아가기</button>
      {/* 인쇄용 서류 (F22-i): 화면에는 보이지 않고 종이에만 찍힌다 */}
      <ResultSheet detail={detail} alertLevel={alertLevel} groupNote={groupNote} seenCount={seenCount} skippedCount={skippedCount} />
      <div className="result-head">
        <h2>
          {/* 학생 코드는 케이스로 (케이스가 없으면 학생 화면으로) — 결과에서 바로 그 학생의 기록으로 (4-4) */}
          <Link className="result-student" to={detail.student.case_id !== null ? `/cases/${detail.student.case_id}` : `/students/${detail.student.id}`}>
            {studentLabel(detail.student)}
          </Link>{" "}
          {detail.assessment.name} 결과
        </h2>
        <span className="result-when">
          {dateText(detail.started_at)} {MODE_LABEL[detail.mode]}{whenText && `, ${whenText}`}
        </span>
        {/* 출처 · 사용 조건 한 줄 (F18-b, 결정 88) — 결과지 바닥글과 같은 글 */}
        {detail.assessment.source && <span className="result-source">{detail.assessment.source}</span>}
        {headline && (
          <span className="result-flag" data-level={headline}>{ALERT_LEVEL_LABEL[headline]}</span>
        )}
        {/* 인쇄 버튼 (F22-j, 요구 사항 2026-11-15): 인쇄되는 화면에는 늘 보이는 버튼을 둔다. Ctrl+P를 모르는 사람도 인쇄할 수 있게 */}
        <button type="button" className="line-button print-button" onClick={() => window.print()}>인쇄</button>
      </div>

      {/* 제출 전: 지금까지의 답. 화면 실시면 이어서 실시(저장된 답부터, 2-5 ②-b), 종이면 이어서 입력(2-6).
          학급 실시에서 마치지 못한 실시도 이어서 실시로 마친다 (F23-l): 세션이 끝나면 학생 기기에서는 더 답할 수 없으니 상담사 옆에서 마저 한다 */}
      {finishedAt === null && (
        <div className="result-open">
          <p>실시 중, {seenCount} / {detail.items.length}문항</p>
          {(detail.mode === "onscreen" || detail.mode === "class") && (
            // replace : 결과 화면이 검사 화면 바로 뒤에 남지 않게 — 검사 모드를 마친 뒤 뒤로 가기 한 번에 점수가 보이면 안 된다 ('이어서 입력'과 같게)
            <button type="button" className="fill-button" onClick={() => navigate(`/runs/${detail.id}/take`, { replace: location.key !== "default" })}>이어서 실시</button>
          )}
          {detail.mode === "paper" && (
            // replace : 결과 화면은 거쳐 가는 단계 — 입력 화면의 '← 돌아가기' · 지운 뒤의 이동이 결과 화면이 아니라 그 앞으로 가게 (첫 페이지면 그대로 둔다)
            <button type="button" className="fill-button" onClick={() => navigate(`/runs/${detail.id}/paper`, { replace: location.key !== "default" })}>이어서 입력</button>
          )}
          {/* 답이 하나도 없으면 잘못 시작한 실시일 수 있다 — 지울 수 있게 (4-2-c) */}
          {seenCount === 0 && detail.gate?.status !== "answered" && (
            <button type="button" className="line-button" disabled={deleting} onClick={remove}>
              {deleting ? "지우는 중…" : "이 검사 삭제"}
            </button>
          )}
          {deleteError && <p className="form-error result-small">{deleteError}</p>}
        </div>
      )}

      {/* 요약 세 장(총점 · 위기 알림 · 권고)이 머리 바로 아래 — 상담사가 결과를 연 이유. 문항별 응답은 그 아래 전체 너비로 (4-4)
          실시 중이면 총점 카드는 없고(위의 '실시 중' 한 줄이 말한다), 알림이 있을 때만 띠를 그린다 */}
      {(finishedAt !== null || detail.alerts.length > 0) && (
      <div className="result-summary">
        {finishedAt !== null && (
        <div className="result-card">
          <h3 className="result-label">{categorical ? "위험 구분" : "총점"}</h3>
          {categorical ? (
            detail.band_label !== null
              ? <p className="result-total"><span className="result-category" data-crisis={detail.crisis_flag}>{detail.band_label}</span></p>
              : <p className="result-small">구분 없음, 무응답 {skippedCount}개</p>
          ) : detail.total_score !== null ? (
            <>
              <p className="result-total">
                <span className="result-total-number" data-crisis={detail.crisis_flag}>{detail.total_score}</span>
                <span>/ {detail.max_score}, {detail.band_label}</span>
                {detail.total_prorated && <span className="badge-soon">무응답 보정</span>}
              </p>
              {detail.total_prorated && (
                <p className="result-small">무응답 {skippedCount}개, 답한 문항으로 비례 계산한 총점</p>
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
                <li key={alert.id} id={`alert-${alert.id}`} tabIndex={-1} data-level={alert.level}>
                  <span className="result-clock">{clockText(alert.created_at)}</span>
                  <span>
                    {alert.detail}
                    <span className="result-alert-level">
                      {ALERT_LEVEL_LABEL[alert.level]}{alert.answer_changed && ", 답 바뀜"}
                    </span>
                    {/* 확인 처리(4-2): 누가 · 언제 확인했는지, 아직이면 확인하기 */}
                    <span className="result-alert-ack">
                      {alert.acknowledged_at !== null
                        ? `${alert.acknowledged_by_name ?? "상담사"} 확인, ${dateText(alert.acknowledged_at, detail.started_at)} ${clockText(alert.acknowledged_at)}`
                        : <>미확인 <button type="button" className="line-button ack-button" disabled={acking !== null} onClick={() => ack(alert.id)}>확인</button></>}
                    </span>
                    {/* 이어서 할 면담 (F23-c): 자해 생각 문항(PHQ-A와 PHQ-9의 9번)의 위기 응답이면 P4 Screener 면담으로 바로 간다. 학생과 검사가 골라진 검사 시작 화면이 열린다.
                        이미 면담을 했으면 그 결과로 가는 버튼과 위험 구분을 보인다. 알림 하나에 할 일 하나이고 알림 글 아래에 둔다(Carbon의 actionable notification) */}
                    {alert.next_interview && (
                      <span className="result-alert-next">
                        {alert.next_interview.run_id === null ? (
                          <Link className="line-button" to={`/assess?student=${detail.student.id}&assessment=${alert.next_interview.assessment_id}`}>{alert.next_interview.name} 검사 시작</Link>
                        ) : (
                          <>
                            <Link className="line-button" to={`/runs/${alert.next_interview.run_id}`}>{alert.next_interview.name} 검사 결과</Link>
                            <span>
                              {alert.next_interview.band_label ?? "구분 없음"}
                              {alert.next_interview.administered_on !== null && `, ${dateText(alert.next_interview.administered_on, detail.started_at)}`}
                            </span>
                          </>
                        )}
                      </span>
                    )}
                  </span>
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
        <div className="result-row result-row-head"><span>문항</span><span>응답</span><span>{categorical ? "위험 응답" : "점수"}</span></div>
        <ol className="result-items">
          {rows.map((item, index) => (
            // data-alert : 이 문항에 알림이 있으면 그 상태(crisis · check) — 위기면 줄 전체를 점토색으로
            // data-group-start / data-group-end : 묶음의 첫 줄과 끝 줄 — 이어진 두 묶음(9~12, 13~14)이 한 덩어리로 보이지 않게 위아래 틈을 둔다
            <li key={item.no} className="result-item" data-alert={alertLevel[item.no]} data-group={item.group ?? undefined}
              data-group-start={(item.group && rows[index - 1]?.group !== item.group) || undefined}
              data-group-end={(item.group && rows[index + 1]?.group !== item.group) || undefined}>
              <div className="result-row">
                <span>
                  {item.no > 0 && `${item.no}. `}{item.text}
                  {item.crisis_item && <span className="badge-crisis">위기 문항</span>}
                </span>
                <span className="result-answer" data-status={item.status}>{answerText(item, detail.mode, detail.stopped)}</span>
                <span className="result-score" data-counted={item.score !== null && !item.counted ? "no" : undefined}>{categorical ? (item.risk ? "해당" : "") : scoreText(item)}</span>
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
                <p className="result-history">바꾼 기록: {item.history.map(pastText).join(" → ")} → 지금 답</p>
              )}
            </li>
          ))}
        </ol>
        {/* 묶음 진술이 있는 검사만: 괄호 점수가 무엇인지 표 바로 아래 한 줄 (F19-b) */}
        {groupNote && (
          <p className="result-small result-group-note">{groupNote}{GROUP_NOTE}</p>
        )}
      </div>

      <p className="result-foot">{FOOT_NOTE}</p>
    </section>
  )
}

export default RunResultPage
