import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react"
import { Link } from "react-router"

import { ApiError, getStudentRuns } from "../api"
import { KIND_LABEL, drawingSummary } from "../drawing"
import { dateText, inSpan, scorePreview, todayISO } from "../format"
import { ALERT_LEVEL_LABEL, MODE_SHORT_LABEL } from "../labels"
import { pageCount, pageSlice } from "../paging"
import type { DrawingRecord, ExternalResult, PrintSpan, RunSummary, StudentRuns } from "../types"
import DocSigns, { DocEndRow } from "./DocSigns"
import DrawingRecordForm from "./DrawingRecordForm"
import ExternalResultForm from "./ExternalResultForm"
import KeepWords from "./KeepWords"
import Modal from "./Modal"
import Pager from "./Pager"
import TrendChart from "./TrendChart"

type Row = {
  key: string
  date: string
  run?: RunSummary
  external?: ExternalResult
  drawing?: DrawingRecord
}
const ROWS_PAGE = 10 // 한 페이지의 줄 수

export function RunTable({
  runs,
  external = [],
  drawings = [],
  studentId,
  onChanged,
  span,
}: {
  runs: RunSummary[]
  external?: ExternalResult[]
  drawings?: DrawingRecord[]
  studentId: number
  onChanged?: () => void // 외부 검사나 그림검사 기록이 바뀌었을 때
  span?: PrintSpan // 인쇄할 기간
}) {
  const [adding, setAdding] = useState<"external" | "drawing" | null>(null)
  const [editing, setEditing] = useState<ExternalResult | null>(null)
  const [editingDrawing, setEditingDrawing] = useState<DrawingRecord | null>(null)
  const [page, setPage] = useState(0) // 0부터
  const listTop = useRef<HTMLDivElement>(null)
  const rows = useMemo<Row[]>(
    () =>
      [
        ...runs.map((run) => ({ key: `run-${run.id}`, date: run.started_at.slice(0, 10), run })),
        ...external.map((one) => ({
          key: `ext-${one.id}`,
          date: one.administered_on,
          external: one,
        })),
        ...drawings.map((one) => ({ key: `drw-${one.id}`, date: one.tested_on, drawing: one })),
      ].sort((a, b) => b.date.localeCompare(a.date)),
    [runs, external, drawings],
  )
  const printed = rows.filter((row) => inSpan(row.date, span)).reverse() // 인쇄할 줄(시간순)
  const count = pageCount(rows.length, ROWS_PAGE)
  const now = Math.min(page, count - 1) // 지워서 페이지가 없어졌으면 마지막 페이지로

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
        <button type="button" className="line-button" onClick={() => setAdding("external")}>
          외부 검사 결과 기록
        </button>
      </div>
      <TrendChart runs={runs} />
      {rows.length === 0 ? (
        <p className="muted">아직 실시한 검사가 없습니다.</p>
      ) : (
        <div className="history-rows" ref={listTop} tabIndex={-1}>
          <div className="history-row history-head">
            <span>실시일</span>
            <span>검사</span>
            <span>점수</span>
            <span>비고</span>
          </div>
          {pageSlice(rows, now, ROWS_PAGE).map((row) =>
            row.run ? (
              <Link key={row.key} to={`/runs/${row.run.id}`} className="history-row">
                <span>{dateText(row.run.started_at, todayISO())}</span>
                <span>
                  <span className="history-name" title={row.run.assessment.name}>
                    <KeepWords text={row.run.assessment.name} />
                  </span>
                </span>
                <span>
                  <ScoreText run={row.run} />
                </span>
                <span className="history-note">
                  <RunNote run={row.run} />
                </span>
              </Link>
            ) : row.external ? (
              // 외부 검사는 결과 화면이 없어 누르면 고치는 창을 연다
              <div
                key={row.key}
                role="button"
                tabIndex={0}
                className="history-row history-external"
                onClick={() => setEditing(row.external ?? null)}
                onKeyDown={(event) => openOnKey(event, () => setEditing(row.external ?? null))}
              >
                <span>{dateText(row.external.administered_on, todayISO())}</span>
                <span>
                  <span className="history-name" title={row.external.test_name}>
                    <KeepWords text={row.external.test_name} />
                  </span>{" "}
                  <span className="history-tag">외부</span>
                </span>
                <span>{scorePreview(row.external)}</span>
                <span className="history-note">
                  {row.external.agency && <span>{row.external.agency}</span>}
                </span>
              </div>
            ) : row.drawing ? (
              <div
                key={row.key}
                role="button"
                tabIndex={0}
                className="history-row history-external"
                onClick={() => setEditingDrawing(row.drawing ?? null)}
                onKeyDown={(event) =>
                  openOnKey(event, () => setEditingDrawing(row.drawing ?? null))
                }
              >
                <span>{dateText(row.drawing.tested_on, todayISO())}</span>
                <span>
                  {KIND_LABEL[row.drawing.kind]} <span className="history-tag">그림</span>
                </span>
                <span>{drawingSummary(row.drawing)}</span>
                <span className="history-note">
                  {row.drawing.minutes !== null && <span>{row.drawing.minutes}분</span>}
                </span>
              </div>
            ) : null,
          )}
          <Pager page={now} count={count} onPage={setPage} label="검사 이력 쪽" top={listTop} />
        </div>
      )}
      {/* 인쇄용 표. 화면의 표는 페이지로 나뉘므로 전체를 따로 그린다 */}
      {rows.length > 0 && printed.length === 0 && (
        <p className="history-sheet case-sheet-empty">이 기간에 실시한 검사가 없습니다.</p>
      )}
      {printed.length > 0 && (
        <table className="form-table case-sheet-table history-sheet">
          <thead>
            <tr>
              <th>실시일</th>
              <th>검사</th>
              <th>점수</th>
              <th>비고</th>
            </tr>
          </thead>
          <tbody>
            {printed.map((row) => (
              <tr key={row.key}>
                <td className="nowrap">{row.date}</td>
                {row.run && (
                  <>
                    <td>{row.run.assessment.name}</td>
                    <td>
                      <ScoreText run={row.run} />
                    </td>
                    <td>
                      <span className="history-note">
                        <RunNote run={row.run} />
                      </span>
                    </td>
                  </>
                )}
                {row.external && (
                  <>
                    <td>
                      {row.external.test_name} <span className="history-tag">외부</span>
                    </td>
                    <td>{scorePreview(row.external)}</td>
                    <td>{row.external.agency ?? ""}</td>
                  </>
                )}
                {row.drawing && (
                  <>
                    <td>
                      {KIND_LABEL[row.drawing.kind]} <span className="history-tag">그림</span>
                    </td>
                    <td>{drawingSummary(row.drawing)}</td>
                    <td>{row.drawing.minutes !== null ? `${row.drawing.minutes}분` : ""}</td>
                  </>
                )}
              </tr>
            ))}
            <DocEndRow span={4} />
          </tbody>
        </table>
      )}
      {/* 표가 없으면 맺음 부분을 따로 둔다 */}
      {printed.length === 0 && <DocSigns />}
      {(adding === "drawing" || editingDrawing !== null) && (
        <Modal
          labelledBy="drawing-record-title"
          onClose={close}
          className="form-modal drawing-modal"
        >
          <DrawingRecordForm
            titleId="drawing-record-title"
            studentId={studentId}
            initial={editingDrawing ?? undefined}
            onSaved={() => {
              close()
              onChanged?.()
            }}
            onDeleted={() => {
              close()
              onChanged?.()
            }}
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
            onSaved={() => {
              close()
              onChanged?.()
            }}
            onDeleted={() => {
              close()
              onChanged?.()
            }}
            onCancel={close}
          />
        </Modal>
      )}
    </section>
  )
}

// 점수 옆에 적는 수준. 없으면 이유(실시 중, 무응답이 많음)를 적는다
function bandText(run: RunSummary): string {
  if (run.band_label !== null) {
    return run.band_label
  }
  if (run.finished_at === null) {
    return "실시 중"
  }
  return run.assessment.scoring === "category" ? "구분 없음" : "총점 없음"
}

// 위험 구분으로 채점하는 검사는 총점이 없어 구분 이름만 적는다
function ScoreText({ run }: { run: RunSummary }) {
  const nameOnly = run.assessment.scoring === "category" && run.band_label !== null
  return (
    <>
      {!nameOnly && <b className="history-score">{run.total_score ?? "-"}</b>} {bandText(run)}
    </>
  )
}

function RunNote({ run }: { run: RunSummary }) {
  const items = run.alert_items.map((no) => `${no}번`).join(", ") // 예: "9번"
  return (
    <>
      {run.alert_level !== null && (
        <span data-level={run.alert_level}>
          {items} {ALERT_LEVEL_LABEL[run.alert_level]}
        </span>
      )}
      {run.total_prorated && <span>무응답 보정</span>}
      {run.finished_at === null && (
        <span>
          {MODE_SHORT_LABEL[run.mode]}, {run.seen_count} / {run.item_count}문항
        </span>
      )}
    </>
  )
}

// 점수 추이와 검사 이력. 이음노트에서 실시한 검사, 외부 검사 결과, 그림검사 기록을 함께 보여 준다
// 케이스 화면에서 쓴다. 학생 화면은 이력을 직접 받아 RunTable만 쓴다
function RunHistory({ studentId, span }: { studentId: number; span?: PrintSpan }) {
  const [data, setData] = useState<StudentRuns | null>(null) // null이면 불러오는 중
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
  return (
    <RunTable
      runs={data.runs}
      external={data.external_results}
      drawings={data.drawing_records}
      studentId={studentId}
      onChanged={() => setVersion((count) => count + 1)}
      span={span}
    />
  )
}

export default RunHistory
