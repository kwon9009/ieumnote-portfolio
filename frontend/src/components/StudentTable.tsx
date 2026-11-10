import { Link } from "react-router"

import { dateText, dayText, timeText } from "../format"
import { CONCERN_CHOICE_LABEL, concernChoice } from "../labels"
import type { StudentListItem } from "../types"
import NoteGap from "./NoteGap"

const GENDER_LABEL = { M: "남", F: "여" }

// 학생 목록 표 (4-4 → F18-g, 결정 93, 다른 상담 도구의 내담자 목록처럼): 이름 · 학년도 · 학반번호 · 성별 · 정서행동특성검사 · 자살위험 · 마지막 상담일 · 다음 일정.
// 줄 순서(위험도순)는 서버가 정한다. 이름은 케이스로, 케이스가 없으면 학생 화면으로 — 상담 없이 검사만 하는 학생도 있으므로.
// 우선관리군 · 자살위험은 점토색 글자(글자가 달라 색만으로 알리지 않는다). 종결한 학생은 이름 뒤에 '종결'(전체 탭에서 진행 중과 가르게).
// onRecord를 주면 진행 중 케이스가 없는 줄의 '마지막 상담일' 칸에 '빠른 상담일지'(F9-a2-①b) — 케이스가 있는 학생은 일지를 케이스에 쓴다(이름을 누르면 케이스로)
function StudentTable({ rows, today, onRecord }: { rows: StudentListItem[]; today: string; onRecord?: (row: StudentListItem) => void }) {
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

function StudentRow({ row, today, onRecord }: { row: StudentListItem; today: string; onRecord?: (row: StudentListItem) => void }) {
  const next = row.next_schedule_at
  const closed = row.latest_case !== null && row.latest_case.status === "closed"
  const noActiveCase = row.latest_case === null || closed // 케이스가 없거나 종결 — 빠른 상담일지를 적는 학생
  const flagged = concernChoice(row) !== "none" // 관심군 · 자살위험 — 상담이 없으면 NoteGap이 '상담 없음'을 말하니 '-'를 겹치지 않는다
  return (
    <tr data-closed={closed}>
      <td className="student-name">
        <Link to={row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`}>{row.name}</Link>
        {closed && <span className="muted"> 종결</span>}
      </td>
      <td>{row.school_year}</td>
      <td className="code">{row.display_code}</td>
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
    <button type="button" className="link-button record-button" aria-label={`${student.display_code} ${student.name} 빠른 상담일지`} onClick={onClick}>빠른 상담일지</button>
  )
}

export default StudentTable
