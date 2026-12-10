import { Link } from "react-router"

import { dateText, dayText, timeText } from "../format"
import { CONCERN_CHOICE_LABEL, STUDENT_STATUS_LABEL, concernChoice, isPast } from "../labels"
import type { StudentListItem, StudentStatus } from "../types"
import NoteGap from "./NoteGap"

const GENDER_LABEL = { M: "남", F: "여" }

// 학생 목록 표 (4-4 → F18-g, 결정 93, 다른 상담 도구의 내담자 목록처럼): 이름 · 학년도 · 학반번호 · 성별 · 정서행동특성검사 · 자살위험 · 마지막 상담일 · 다음 일정.
// 줄 순서(위험도순)는 서버가 정한다. 이름은 케이스로, 케이스가 없으면 학생 화면으로 — 상담 없이 검사만 하는 학생도 있으므로.
// 우선관리군 · 자살위험은 점토색 글자(글자가 달라 색만으로 알리지 않는다). 종결한 학생은 이름 뒤에 '종결'(전체 탭에서 진행 중과 가르게).
// 지난 학생은 학반번호 뒤에 학적('2-2-25 전출', F25-m 결정 153): 이름 뒤의 '종결'은 케이스의 일이고 학적은 자리의 일이라 칸을 나눈다.
// 학년도를 골라 보는 줄 (F25-o, 결정 155): school_year와 display_code에 그해의 자리가 들어 있고 year_status가 그해의 학적이다. 학반번호 뒤의 글자는 그 학적을 쓴다.
// status는 지금의 학적 그대로다('마지막 상담 N일 전' 같은 지금의 일은 지금의 학적으로 정한다)
export type StudentTableRow = StudentListItem & { year_status?: StudentStatus }

// onRecord를 주면 진행 중 케이스가 없는 줄의 '마지막 상담일' 칸에 '빠른 상담일지'(F9-a2-①b) — 케이스가 있는 학생은 일지를 케이스에 쓴다(이름을 누르면 케이스로)
function StudentTable({ rows, today, onRecord }: { rows: StudentTableRow[]; today: string; onRecord?: (row: StudentTableRow) => void }) {
  return (
    <table className="student-table">
      <thead>
        <tr>
          <th scope="col">이름</th><th scope="col">학년도</th><th scope="col">학반번호</th><th scope="col">성별</th>
          <th scope="col">정서행동특성검사</th><th scope="col">자살위험</th><th scope="col">마지막 상담일</th><th scope="col">다음 일정</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => <StudentRow key={row.id} row={row} today={today} onRecord={onRecord} />)}
      </tbody>
    </table>
  )
}

function StudentRow({ row, today, onRecord }: { row: StudentTableRow; today: string; onRecord?: (row: StudentTableRow) => void }) {
  const next = row.next_schedule_at
  const closed = row.latest_case !== null && row.latest_case.status === "closed"
  const noActiveCase = row.latest_case === null || closed // 케이스가 없거나 종결 — 빠른 상담일지를 적는 학생
  const seatStatus = row.year_status ?? row.status // 학반번호 뒤에 붙는 학적: 학년도를 골라 보는 줄이면 그해의 학적
  const flagged = concernChoice(row) !== "none" && !isPast(row) // 관심군 · 자살위험 — 상담이 없으면 NoteGap이 '상담 없음'을 말하니 '-'를 겹치지 않는다. 지난 학생에게는 NoteGap이 없다
  return (
    <tr data-closed={closed}>
      <td className="student-name">
        <Link to={row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`}>{row.name}</Link>
        {closed && <span className="muted"> 종결</span>}
      </td>
      <td>{row.school_year}</td>
      <td className="code">{row.display_code}{seatStatus !== "enrolled" && <span className="muted"> {STUDENT_STATUS_LABEL[seatStatus]}</span>}</td>
      <td>{row.gender ? GENDER_LABEL[row.gender] : <span className="muted">-</span>}</td>
      <td>{row.concern_group ? <span className="flag" data-flag={row.concern_group}>{CONCERN_CHOICE_LABEL[row.concern_group]}</span> : <span className="muted">-</span>}</td>
      <td>{row.suicide_risk ? <span className="flag" data-flag="suicide">자살위험</span> : <span className="muted">-</span>}</td>
      <td>
        {row.last_note_at ? dateText(row.last_note_at, today) : !flagged && <span className="muted">-</span>}
        {/* 관심군 · 자살위험 학생만 '마지막 상담 N일 전' 한 토막 (F9-a2-②, 결정 58) — 한 달이 넘으면 눈에 띄게 */}
        <NoteGap student={row} lastNoteAt={row.last_note_at} today={today} />
        {onRecord && noActiveCase && <RecordButton student={row} onClick={() => onRecord(row)} />}
      </td>
      <td>
        {next
          ? `${dayText(next, today)}${next.slice(0, 10) === today ? ` ${timeText(next)}` : ""}` // 오늘 오후 2시 · 내일 · 10월 31일
          : <span className="muted">-</span>}
      </td>
    </tr>
  )
}

// '빠른 상담일지' (F9-a2-①b, 결정 53): 케이스 없는 학생 줄의 작은 버튼 — 누르면 빠른 상담일지 창. 어느 학생인지 읽어 주어 여러 줄의 같은 글자가 구분되게(스크린 리더)
export function RecordButton({ student, onClick }: { student: { display_code: string; name: string }; onClick: () => void }) {
  return (
    <button type="button" className="link-button record-button" aria-label={`${student.name} ${student.display_code} 빠른 상담일지`} onClick={onClick}>빠른 상담일지</button>
  )
}

export default StudentTable
