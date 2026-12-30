import { STUDENT_STATUS_LABEL } from "../labels"
import type { StudentStatus } from "../types"

// "강하루 2-1-07". 학번은 줄 끝에서 갈라지지 않게 묶고, 재학이 아니면 뒤에 학적을 붙인다
// 글자만 필요하면 format.ts의 studentLabel을 쓴다
function StudentLabel({
  student,
}: {
  student: { display_code: string; name: string; status?: StudentStatus }
}) {
  const status = student.status
  return (
    <>
      {student.name} <span className="keep-word">{student.display_code}</span>
      {status !== undefined && status !== "enrolled" && (
        <>
          {" "}
          <span className="muted">{STUDENT_STATUS_LABEL[status]}</span>
        </>
      )}
    </>
  )
}

export default StudentLabel
