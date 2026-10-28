import { Link } from "react-router"

import { dateText, dayText, studentLabel, timeText } from "../format"
import { RISK_LABEL, STATUS_LABEL } from "../labels"
import type { StudentListItem } from "../types"
import ConcernBadge from "./ConcernBadge"
import { RiskGauge } from "./Icon"

// 담당 학생 표 — 홈(4-1)과 학생 목록(4-4)이 같은 표를 쓴다: 학생 · 위험도 · 최근 검사 · 최근 상담 · 다음 일정 (위험도순은 서버가 정한다)
// 줄의 학생 코드는 케이스로, 케이스가 없으면 학생 화면으로 — 상담 없이 검사만 하는 학생도 있으므로
function StudentTable({ rows, today }: { rows: StudentListItem[]; today: string }) {
  return (
    <table className="student-table dash-table">
      <thead>
        <tr>
          <th scope="col">학생</th><th scope="col">위험도</th><th scope="col">최근 검사</th>
          <th scope="col">최근 상담</th><th scope="col">다음 일정</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => <StudentRow key={row.id} row={row} today={today} />)}
      </tbody>
    </table>
  )
}

function StudentRow({ row, today }: { row: StudentListItem; today: string }) {
  const run = row.latest_run
  const next = row.next_schedule_at
  return (
    <tr>
      <td className="code">
        <Link to={row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`}>{studentLabel(row)}</Link>
        {/* 정서행동특성검사 관심군 뱃지 (4-9-d) — 열을 늘리지 않고 학생 칸 안에 */}
        <ConcernBadge student={row} />
      </td>
      <td>
        {row.latest_case
          ? <>
              {/* 진행 중이면 위험도 게이지(F4-4, 피드백 ⑨ — 색만으로 알리지 않게). 종결한 케이스는 게이지 없이 흐린 글로 — 지금 위기로 읽히지 않게
                  (2026-10-12 결정: 목록은 종결도 보여 준다) */}
              <span className="risk" data-risk={row.latest_case.risk_level} data-closed={row.latest_case.status === "closed"}>
                {row.latest_case.status !== "closed" && <RiskGauge level={row.latest_case.risk_level} />}{RISK_LABEL[row.latest_case.risk_level]}
              </span>
              {row.latest_case.status === "closed" && <span className="muted"> · {STATUS_LABEL.closed}</span>}
            </>
          : <span className="muted">—</span>}
      </td>
      <td>
        {run ? (
          <Link to={`/runs/${run.id}`} className="dash-run">
            {run.assessment_name}{" "}
            {run.total_score !== null
              ? <><b>{run.total_score}</b>점 · {run.band_label}</>
              // 총점이 없는 이유는 둘: 아직 실시 중 / 무응답이 많아 총점 없음 (검사 이력 표와 같은 규칙)
              : <span className="muted">{run.finished_at === null ? "실시 중" : "총점 없음"}</span>}
          </Link>
        ) : <span className="muted">—</span>}
      </td>
      <td>{row.last_note_at ? dateText(row.last_note_at, today) : <span className="muted">—</span>}</td>
      <td>
        {next
          ? `${dayText(next, today)}${next.slice(0, 10) === today ? ` ${timeText(next)}` : ""}` // 오늘 오후 2시 · 내일 · 10월 31일
          : <span className="muted">—</span>}
      </td>
    </tr>
  )
}

export default StudentTable
