import { useEffect, useState } from "react"
import { Link } from "react-router"

import { ApiError, getStudentRuns } from "../api"
import { dateText, todayISO } from "../format"
import { MODE_SHORT_LABEL } from "../labels"
import type { RunSummary } from "../types"
import TrendChart from "./TrendChart"
import SoonTag from "./SoonTag"

// 점수 추이(4-3) + 검사 이력 표 (design/CaseDetail.dc.html) — 표의 한 줄 전체가 그 검사의 결과 화면(④)으로 가는 링크
// 칸은 넷: 실시일 · 검사 · 점수(수준과 한 칸) · 비고. 실시 방식은 결과 화면에서 (4-2-d 검토: 표는 훑어 읽는 것)
export function RunTable({ runs, soon = false }: { runs: RunSummary[]; soon?: boolean }) {  // soon: '외부 검사 결과 · 준비 중'을 그린다 — 케이스 화면에서만(제자리 표시 5개, 결정 27)
  return (
    <section className="history">
      <div className="history-title">
        <h3>검사 이력 · {runs.length}건</h3>
        {soon && <SoonTag name="external_results" />}  {/* 외부 검사 결과(⑨) — 이 목록 옆에 붙을 자리 (F1, 결정 27) */}
      </div>
      <TrendChart runs={runs} />
      {runs.length === 0 ? (
        <p className="muted">아직 실시한 검사가 없습니다.</p>
      ) : (
        <div>
          <div className="history-row history-head">
            <span>실시일</span><span>검사</span><span>점수</span><span>비고</span>
          </div>
          {runs.map((run) => (
            <Link key={run.id} to={`/runs/${run.id}`} className="history-row">
              <span>{dateText(run.started_at, todayISO())}</span>
              <span>{run.assessment.name}</span>
              <span><b className="history-score">{run.total_score ?? "—"}</b> · {bandText(run)}</span>
              <span className="history-note"><RunNote run={run} /></span>
            </Link>
          ))}
        </div>
      )}
    </section>
  )
}

// 점수 옆의 수준: 구간 이름. 없으면 왜 없는지 — 아직 실시 중이거나, 무응답이 많아 총점 없음
function bandText(run: RunSummary): string {
  if (run.band_label !== null) {
    return run.band_label
  }
  return run.finished_at === null ? "실시 중" : "총점 없음"
}

// '비고' 칸: 알림의 지금 상태(문항 번호와 함께) · 환산 · 제출 전이면 어디까지 했는지
function RunNote({ run }: { run: RunSummary }) {
  const items = run.alert_items.map((no) => `${no}번`).join(" · ") // 예: "9번"
  return (
    <>
      {run.alert_level === "crisis" && <span data-level="crisis">{items} 위기 응답</span>}
      {run.alert_level === "check" && <span data-level="check">{items} 확인 권장</span>}
      {run.total_prorated && <span>무응답 보정</span>}
      {run.finished_at === null && <span>{MODE_SHORT_LABEL[run.mode]} · {run.seen_count} / {run.item_count}문항</span>}
    </>
  )
}

// 케이스 화면용: 그 학생의 검사 이력을 불러와 표로 그린다 (학생 화면은 같은 주소를 직접 불러 RunTable만 쓴다)
// 케이스 화면이 일지를 저장해 다시 그려져도, studentId가 그대로면 다시 불러오지 않는다
function RunHistory({ studentId }: { studentId: number }) {
  const [runs, setRuns] = useState<RunSummary[] | null>(null) // null = 아직 불러오는 중
  const [error, setError] = useState("")

  useEffect(() => {
    async function load() {
      try {
        setRuns((await getStudentRuns(studentId)).runs)
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [studentId])

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (runs === null) {
    return <p className="muted">불러오는 중…</p>
  }
  return <RunTable runs={runs} soon />
}

export default RunHistory
