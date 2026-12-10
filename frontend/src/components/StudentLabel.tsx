import { STUDENT_STATUS_LABEL } from "../labels"
import type { StudentStatus } from "../types"

// 학생을 부르는 한 줄을 화면에 그린다: '강하루 2-1-07' (F25-b, 결정 143). 이름이 앞, 자리(학년-반-번호)가 뒤다.
// 자리는 한 낱말로 묶어 붙임표에서 줄이 갈리지 않게 한다. 이름이 앞에 오면서 자리가 줄 끝에 놓이는 일이 늘었다(좁은 표에서 '2-'와 '1-07'로 갈렸다).
// 글자는 format.studentLabel과 같다. 버튼의 이름(aria-label)이나 잠깐 뜨는 알림처럼 글자만 필요한 곳은 그 함수를 쓴다.
// 지난 학생(전출, 졸업처럼 재학이 아닌 학생)은 자리 뒤에 학적이 흐린 글자로 붙는다: '채은결 2-2-25 전출' (F25-m, 결정 153). 학적을 함께 받은 곳에서만 붙고, 재학이면 붙지 않는다
function StudentLabel({ student }: { student: { display_code: string; name: string; status?: StudentStatus } }) {
  const status = student.status
  return (
    <>
      {student.name} <span className="keep-word">{student.display_code}</span>
      {status !== undefined && status !== "enrolled" && <> <span className="muted">{STUDENT_STATUS_LABEL[status]}</span></>}
    </>
  )
}

export default StudentLabel
