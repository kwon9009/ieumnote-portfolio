import { Link } from "react-router"

import { dateText, dayText, timeText } from "../format"
import { CONCERN_CHOICE_LABEL, STUDENT_STATUS_LABEL, concernChoice, isPast } from "../labels"
import type { StudentListItem, StudentStatus } from "../types"
import NoteGap from "./NoteGap"

const GENDER_LABEL = { M: "남", F: "여" }

// 학년도를 골라 보면 display_code와 year_status는 그해의 값이고, status는 지금의 학적이다
export type StudentTableRow = StudentListItem & { year_status?: StudentStatus }

// 학생 목록 표. 정렬(위험도순)은 서버가 한다
// onRecord를 주면 진행 중인 케이스가 없는 줄에 '빠른 상담일지' 버튼이 생긴다
function StudentTable({
  rows,
  today,
  onRecord,
}: {
  rows: StudentTableRow[]
  today: string
  onRecord?: (row: StudentTableRow) => void
}) {
  return (
    <table className="student-table">
      <thead>
        <tr>
          <th scope="col">이름</th>
          <th scope="col">학년도</th>
          <th scope="col">학반번호</th>
          <th scope="col">성별</th>
          <th scope="col">정서행동특성검사</th>
          <th scope="col">자살위험</th>
          <th scope="col">마지막 상담일</th>
          <th scope="col">다음 일정</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <StudentRow key={row.id} row={row} today={today} onRecord={onRecord} />
        ))}
      </tbody>
    </table>
  )
}

function StudentRow({
  row,
  today,
  onRecord,
}: {
  row: StudentTableRow
  today: string
  onRecord?: (row: StudentTableRow) => void
}) {
  const next = row.next_schedule_at
  const closed = row.latest_case !== null && row.latest_case.status === "closed"
  const noActiveCase = row.latest_case === null || closed
  const seatStatus = row.year_status ?? row.status
  // 관심군은 NoteGap이 '상담 없음'을 보여 주므로 '-'를 넣지 않는다
  const flagged = concernChoice(row) !== "none" && !isPast(row)
  return (
    <tr data-closed={closed}>
      <td className="student-name">
        <Link to={row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`}>
          {row.name}
        </Link>
        {closed && <span className="muted"> 종결</span>}
      </td>
      <td>{row.school_year}</td>
      <td className="code">
        {row.display_code}
        {seatStatus !== "enrolled" && (
          <span className="muted"> {STUDENT_STATUS_LABEL[seatStatus]}</span>
        )}
      </td>
      <td>{row.gender ? GENDER_LABEL[row.gender] : <span className="muted">-</span>}</td>
      <td>
        {row.concern_group ? (
          <span className="flag" data-flag={row.concern_group}>
            {CONCERN_CHOICE_LABEL[row.concern_group]}
          </span>
        ) : (
          <span className="muted">-</span>
        )}
      </td>
      <td>
        {row.suicide_risk ? (
          <span className="flag" data-flag="suicide">
            자살위험
          </span>
        ) : (
          <span className="muted">-</span>
        )}
      </td>
      <td>
        {row.last_note_at
          ? dateText(row.last_note_at, today)
          : !flagged && <span className="muted">-</span>}
        <NoteGap student={row} lastNoteAt={row.last_note_at} today={today} />
        {onRecord && noActiveCase && <RecordButton student={row} onClick={() => onRecord(row)} />}
      </td>
      <td>
        {next ? (
          // "오늘 오후 2시", "내일", "10월 31일"
          `${dayText(next, today)}${next.slice(0, 10) === today ? ` ${timeText(next)}` : ""}`
        ) : (
          <span className="muted">-</span>
        )}
      </td>
    </tr>
  )
}

export function RecordButton({
  student,
  onClick,
}: {
  student: { display_code: string; name: string }
  onClick: () => void
}) {
  return (
    <button
      type="button"
      className="link-button record-button"
      aria-label={`${student.name} ${student.display_code} 빠른 상담일지`}
      onClick={onClick}
    >
      빠른 상담일지
    </button>
  )
}

export default StudentTable
