import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react"
import { Link } from "react-router"

import { ApiError, getStudentRuns } from "../api"
import { KIND_LABEL, drawingSummary } from "../drawing"
import { dateText, inSpan, todayISO } from "../format"
import { ALERT_LEVEL_LABEL, MODE_SHORT_LABEL } from "../labels"
import { pageCount, pageSlice } from "../paging"
import type { DrawingRecord, ExternalResult, PrintSpan, RunSummary, StudentRuns } from "../types"
import DocSigns, { DocEndRow } from "./DocSigns"
import DrawingRecordForm from "./DrawingRecordForm"
import ExternalResultForm from "./ExternalResultForm"
import Modal from "./Modal"
import Pager from "./Pager"
import TrendChart from "./TrendChart"

// 점수 추이(4-3) + 검사 이력 표 (design/CaseDetail.dc.html) — 이음노트에서 실시한 검사, 밖에서 실시한 검사(외부 검사 결과, F10), 그림검사 기록(HTP · KFD, F18-d)을 실시일 순 한 표로.
// 실시한 검사의 줄은 그 결과 화면(④)으로 가는 링크, 외부 검사 · 그림검사의 줄은 누르면 고치기 창. 칸은 넷: 실시일 · 검사 · 점수(수준) · 비고
// 새 그림검사 기록은 검사 시작 화면에서 연다(F18-f, 결정 92) — 여기엔 고치기만
type Row = { key: string; date: string; run?: RunSummary; external?: ExternalResult; drawing?: DrawingRecord }
const ROWS_PAGE = 10 // 이력은 열 줄씩 쪽으로 (F18-g) — 추이 그래프는 전체를 그린다

export function RunTable({ runs, external = [], drawings = [], studentId, onChanged, span }: {
  runs: RunSummary[]
  external?: ExternalResult[]
  drawings?: DrawingRecord[]
  studentId: number
  onChanged?: () => void // 외부 검사 결과 · 그림검사 기록을 적거나 고치거나 지운 뒤 — 부모가 이력을 다시 받는다
  span?: PrintSpan // 인쇄 창에서 고른 기간 (F22-j). 종이의 표에만 적용된다
}) {
  const [adding, setAdding] = useState<"external" | "drawing" | null>(null)
  const [editing, setEditing] = useState<ExternalResult | null>(null)
  const [editingDrawing, setEditingDrawing] = useState<DrawingRecord | null>(null)
  const [page, setPage] = useState(0) // 이력 쪽 (0부터)
  const listTop = useRef<HTMLDivElement>(null)
  const rows = useMemo<Row[]>(() => [
    ...runs.map((run) => ({ key: `run-${run.id}`, date: run.started_at.slice(0, 10), run })),
    ...external.map((one) => ({ key: `ext-${one.id}`, date: one.administered_on, external: one })),
    ...drawings.map((one) => ({ key: `drw-${one.id}`, date: one.tested_on, drawing: one })),
  ].sort((a, b) => b.date.localeCompare(a.date)), [runs, external, drawings])
  const printed = rows.filter((row) => inSpan(row.date, span)).reverse() // 종이에 실을 줄: 시간순(화면의 목록은 최근 것부터다)
  const count = pageCount(rows.length, ROWS_PAGE)
  const now = Math.min(page, count - 1) // 줄이 줄어 쪽이 없어졌으면 마지막 쪽

  function close() {
    setAdding(null)
    setEditing(null)
    setEditingDrawing(null)
  }

  function openOnKey(event: KeyboardEvent<HTMLDivElement>, open: () => void) {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault()
      open()
    }
  }

  return (
    <section className="history" data-span={span ? "true" : undefined}>
      <div className="history-title">
        <h3>검사 이력</h3>
        <button type="button" className="line-button" onClick={() => setAdding("external")}>외부 검사 결과 기록</button>
      </div>
      <TrendChart runs={runs} />
      {rows.length === 0 ? (
        <p className="muted">아직 실시한 검사가 없습니다.</p>
      ) : (
        // tabIndex -1 : 쪽을 넘기면 표 머리로 올리면서 초점도 여기로 (Pager의 top)
        <div className="history-rows" ref={listTop} tabIndex={-1}>
          <div className="history-row history-head">
            <span>실시일</span><span>검사</span><span>점수</span><span>비고</span>
          </div>
          {pageSlice(rows, now, ROWS_PAGE).map((row) => row.run ? (
            <Link key={row.key} to={`/runs/${row.run.id}`} className="history-row">
              <span>{dateText(row.run.started_at, todayISO())}</span>
              {/* 긴 검사 이름은 두 줄까지만 보이고 전체는 마우스를 올리면 뜬다. 칸의 폭은 줄마다 같다 (F22-f) */}
              <span><span className="history-name" title={row.run.assessment.name}>{row.run.assessment.name}</span></span>
              <span><ScoreText run={row.run} /></span>
              <span className="history-note"><RunNote run={row.run} /></span>
            </Link>
          ) : row.external ? (
            // 외부 검사의 줄: 링크가 아니라 고치기 창을 여는 줄 — 인쇄엔 글만 남는다
            <div key={row.key} role="button" tabIndex={0} className="history-row history-external" onClick={() => setEditing(row.external ?? null)} onKeyDown={(event) => openOnKey(event, () => setEditing(row.external ?? null))}>
              <span>{dateText(row.external.administered_on, todayISO())}</span>
              <span><span className="history-name" title={row.external.test_name}>{row.external.test_name}</span> <span className="history-tag">외부</span></span>
              <span>{scorePreview(row.external)}</span>
              <span className="history-note">{row.external.agency && <span>{row.external.agency}</span>}</span>
            </div>
          ) : row.drawing ? (
            // 그림검사 기록의 줄 (F18-d): 누르면 고치기 창 — 그림 · 사후질문 · 소견
            <div key={row.key} role="button" tabIndex={0} className="history-row history-external" onClick={() => setEditingDrawing(row.drawing ?? null)} onKeyDown={(event) => openOnKey(event, () => setEditingDrawing(row.drawing ?? null))}>
              <span>{dateText(row.drawing.tested_on, todayISO())}</span>
              <span>{KIND_LABEL[row.drawing.kind]} <span className="history-tag">그림</span></span>
              <span>{drawingSummary(row.drawing)}</span>
              <span className="history-note">{row.drawing.minutes !== null && <span>{row.drawing.minutes}분</span>}</span>
            </div>
          ) : null)}
          <Pager page={now} count={count} onPage={setPage} label="검사 이력 쪽" top={listTop} />
        </div>
      )}
      {/* 인쇄할 때만 나오는 표 (F22-h): 화면의 줄은 열 줄씩 페이지로 나뉘지만 종이에는 이력을 전부 싣고, 실시일은 연도까지 적는다.
          케이스와 학생 화면의 인쇄용 서류(CaseSheet)와 같은 모양이다. 화면에는 보이지 않는다. 인쇄 창에서 기간을 고르면 그 기간의 줄만 싣는다 (F22-j) */}
      {rows.length > 0 && printed.length === 0 && <p className="history-sheet case-sheet-empty">이 기간에 실시한 검사가 없습니다.</p>}
      {printed.length > 0 && (
        <table className="form-table case-sheet-table history-sheet">
          <thead>
            <tr><th>실시일</th><th>검사</th><th>점수</th><th>비고</th></tr>
          </thead>
          <tbody>
            {printed.map((row) => (
              <tr key={row.key}>
                <td className="nowrap">{row.date}</td>
                {row.run && (
                  <>
                    <td>{row.run.assessment.name}</td>
                    <td><ScoreText run={row.run} /></td>
                    <td><span className="history-note"><RunNote run={row.run} /></span></td>
                  </>
                )}
                {row.external && (
                  <>
                    <td>{row.external.test_name} <span className="history-tag">외부</span></td>
                    <td>{scorePreview(row.external)}</td>
                    <td>{row.external.agency ?? ""}</td>
                  </>
                )}
                {row.drawing && (
                  <>
                    <td>{KIND_LABEL[row.drawing.kind]} <span className="history-tag">그림</span></td>
                    <td>{drawingSummary(row.drawing)}</td>
                    <td>{row.drawing.minutes !== null ? `${row.drawing.minutes}분` : ""}</td>
                  </>
                )}
              </tr>
            ))}
            {/* 서류의 맨 아래: 날짜와 상담사, 학교장의 서명 줄 (F22-j). 표의 마지막 줄로 둔다(표가 페이지 끝에서 끝나도 맺음 부분만 다음 장에 홀로 남지 않는다) */}
            <DocEndRow span={4} />
          </tbody>
        </table>
      )}
      {/* 표가 없으면(검사 이력이 없거나 고른 기간에 없으면) 맺음 부분을 따로 둔다. 화면에는 보이지 않는다 */}
      {printed.length === 0 && <DocSigns />}
      {(adding === "drawing" || editingDrawing !== null) && (
        <Modal labelledBy="drawing-record-title" onClose={close} className="form-modal drawing-modal">
          <DrawingRecordForm
            titleId="drawing-record-title"
            studentId={studentId}
            initial={editingDrawing ?? undefined}
            onSaved={() => { close(); onChanged?.() }}
            onDeleted={() => { close(); onChanged?.() }}
            onCancel={close}
          />
        </Modal>
      )}
      {(adding === "external" || editing !== null) && (
        <Modal labelledBy="external-result-title" onClose={close} className="form-modal">
          <ExternalResultForm
            titleId="external-result-title"
            studentId={studentId}
            initial={editing ?? undefined}
            onSaved={() => { close(); onChanged?.() }}
            onDeleted={() => { close(); onChanged?.() }}
            onCancel={close}
          />
        </Modal>
      )}
    </section>
  )
}

// 외부 검사의 점수 칸: 척도 셋까지 "D(우울) 71, Pt(강박) 68", 더 있으면 "외 N"
function scorePreview(one: ExternalResult): string {
  if (one.scores.length === 0) {
    return "-"
  }
  const shown = one.scores.slice(0, 3).map((score) => `${score.scale} ${score.value}`.trim()).join(", ")
  return one.scores.length > 3 ? `${shown} 외 ${one.scores.length - 3}` : shown
}

// 점수 옆의 수준: 구간 이름. 없으면 왜 없는지 — 아직 실시 중이거나, 무응답이 많아 총점 없음
function bandText(run: RunSummary): string {
  if (run.band_label !== null) {
    return run.band_label
  }
  if (run.finished_at === null) {
    return "실시 중"
  }
  return run.assessment.scoring === "category" ? "구분 없음" : "총점 없음"
}

// '점수' 칸: 총점과 구간 이름. 위험 구분 채점(F23-a, P4 Screener)은 총점이 없어 구분 이름만 적는다
function ScoreText({ run }: { run: RunSummary }) {
  const nameOnly = run.assessment.scoring === "category" && run.band_label !== null
  return <>{!nameOnly && <b className="history-score">{run.total_score ?? "-"}</b>} {bandText(run)}</>
}

// '비고' 칸: 알림의 지금 상태(문항 번호와 함께) · 환산 · 제출 전이면 어디까지 했는지
function RunNote({ run }: { run: RunSummary }) {
  const items = run.alert_items.map((no) => `${no}번`).join(", ") // 예: "9번"
  return (
    <>
      {run.alert_level !== null && <span data-level={run.alert_level}>{items} {ALERT_LEVEL_LABEL[run.alert_level]}</span>}
      {run.total_prorated && <span>무응답 보정</span>}
      {run.finished_at === null && <span>{MODE_SHORT_LABEL[run.mode]}, {run.seen_count} / {run.item_count}문항</span>}
    </>
  )
}

// 케이스 화면용: 그 학생의 검사 이력(실시한 검사 + 외부 검사 결과)을 불러와 표로 그린다 (학생 화면은 같은 주소를 직접 불러 RunTable만 쓴다)
// 케이스 화면이 일지를 저장해 다시 그려져도, studentId가 그대로면 다시 불러오지 않는다. 외부 검사 결과를 적으면 다시 받는다
function RunHistory({ studentId, span }: { studentId: number; span?: PrintSpan }) {
  const [data, setData] = useState<StudentRuns | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("")
  const [version, setVersion] = useState(0)

  useEffect(() => {
    async function load() {
      try {
        setData(await getStudentRuns(studentId))
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId, version])

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (data === null) {
    return <p className="muted">불러오는 중…</p>
  }
  return <RunTable runs={data.runs} external={data.external_results} drawings={data.drawing_records} studentId={studentId} onChanged={() => setVersion((count) => count + 1)} span={span} />
}

export default RunHistory
