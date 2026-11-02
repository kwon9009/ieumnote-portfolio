import { Link } from "react-router"

import { dateText, dayText, studentLabel, timeText } from "../format"
import { RISK_LABEL, STATUS_LABEL } from "../labels"
import type { StudentListItem } from "../types"
import ConcernBadge from "./ConcernBadge"
import { RiskGauge } from "./Icon"
import NoteGap from "./NoteGap"

// 담당 학생 표 (학생 목록 4-4; 홈의 표는 F9-a2-⓪에서 여기로 옮겨 왔다): 학생 · 위험도 · 최근 검사 · 최근 상담 · 다음 일정 (위험도순은 서버가 정한다)
// 줄의 학생 코드는 케이스로, 케이스가 없으면 학생 화면으로 — 상담 없이 검사만 하는 학생도 있으므로
// onRecord를 주면 진행 중 케이스가 없는 줄의 '최근 상담' 칸에 '기록'(기록 한 줄, F9-a2-①b) — 케이스가 있는 학생은 일지를 케이스에 쓴다(코드를 누르면 케이스로)
function StudentTable({ rows, today, onRecord }: { rows: StudentListItem[]; today: string; onRecord?: (row: StudentListItem) => void }) {
  return (
    <table className="student-table dash-table">
      <thead>
        <tr>
          <th scope="col">학생</th><th scope="col">위험도</th><th scope="col">최근 검사</th>
          <th scope="col">최근 상담</th><th scope="col">다음 일정</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => <StudentRow key={row.id} row={row} today={today} onRecord={onRecord} />)}
      </tbody>
    </table>
  )
}

function StudentRow({ row, today, onRecord }: { row: StudentListItem; today: string; onRecord?: (row: StudentListItem) => void }) {
  const run = row.latest_run
  const next = row.next_schedule_at
  const noActiveCase = row.latest_case === null || row.latest_case.status === "closed" // 케이스가 없거나 종결 — 기록 한 줄을 적는 학생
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
              {row.latest_case.status === "closed" && <span className="muted">, {STATUS_LABEL.closed}</span>}
            </>
          : <span className="muted">—</span>}
      </td>
      <td>
        {run ? (
          <Link to={`/runs/${run.id}`} className="dash-run">
            {run.assessment_name}{" "}
            {run.total_score !== null
              ? <><b>{run.total_score}</b>점, {run.band_label}</>
              // 총점이 없는 이유는 둘: 아직 실시 중 / 무응답이 많아 총점 없음 (검사 이력 표와 같은 규칙)
              : <span className="muted">{run.finished_at === null ? "실시 중" : "총점 없음"}</span>}
          </Link>
        ) : <span className="muted">—</span>}
      </td>
      <td>
        {row.last_note_at ? dateText(row.last_note_at, today) : <span className="muted">—</span>}
        {/* 관심군 · 자살위험 학생만 '마지막 상담 N일 전' 한 토막 (F9-a2-②, 결정 58) — 한 달이 넘으면 눈에 띄게 */}
        <NoteGap student={row} lastNoteAt={row.last_note_at} today={today} />
        {onRecord && noActiveCase && <RecordButton student={row} onClick={() => onRecord(row)} />}
      </td>
      <td>
        {next
          ? `${dayText(next, today)}${next.slice(0, 10) === today ? ` ${timeText(next)}` : ""}` // 오늘 오후 2시 · 내일 · 10월 31일
          : <span className="muted">—</span>}
      </td>
    </tr>
  )
}

// '기록' (F9-a2-①b, 결정 53): 케이스 없는 학생 줄의 작은 버튼 — 누르면 기록 한 줄 창. 어느 학생인지 읽어 주어 여러 줄의 같은 글자가 구분되게(스크린 리더)
export function RecordButton({ student, onClick }: { student: { display_code: string; name: string }; onClick: () => void }) {
  return (
    <button type="button" className="link-button record-button" aria-label={`${studentLabel(student)} 빠른 상담일지`} onClick={onClick}>빠른 상담일지</button>
  )
}

export default StudentTable
