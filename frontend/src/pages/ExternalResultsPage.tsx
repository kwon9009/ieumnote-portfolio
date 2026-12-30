import { useEffect, useState } from "react"
import { Link } from "react-router"

import { ApiError, getRoster } from "../api"
import ExternalResultForm from "../components/ExternalResultForm"
import KeepWords from "../components/KeepWords"
import Modal from "../components/Modal"
import StudentLabel from "../components/StudentLabel"
import StudentSearch from "../components/StudentSearch"
import { dateText, scorePreview, studentLabel, todayISO } from "../format"
import { useToast } from "../toast"
import type { ExternalPreset, ExternalResult, StudentStatus } from "../types"

type Brief = { id: number; name: string; display_code: string; status?: StudentStatus }
type Saved = { student: Brief; result: ExternalResult }

// 외부 검사 결과를 여러 학생에게 이어서 적는 화면. 저장하면 검사 이름과 실시일, 기관을 다음 학생에게 이어 준다
// 내 담당 학생과 담당이 없는 학생을 고를 수 있다. 전학 뒤에 온 결과도 적을 수 있도록 재학이 아닌 학생도 나온다
function ExternalResultsPage() {
  const toast = useToast()
  const [students, setStudents] = useState<Brief[] | null>(null) // null이면 불러오는 중
  const [loadError, setLoadError] = useState("")
  const [studentId, setStudentId] = useState("")
  const [preset, setPreset] = useState<ExternalPreset | null>(null) // 앞에서 적은 검사 이름, 실시일, 기관
  const [saved, setSaved] = useState<Saved[]>([]) // 이번에 적은 결과(최신순)
  const [editing, setEditing] = useState<Saved | null>(null)
  const [entered, setEntered] = useState(0) // 이번에 저장한 횟수

  useEffect(() => {
    let stale = false
    getRoster({ past: true })
      .then((rows) => {
        if (!stale) setStudents(rows)
      })
      .catch((err) => {
        if (!stale)
          setLoadError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
    return () => {
      stale = true
    }
  }, [])

  if (loadError) {
    return <p className="form-error">{loadError}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }
  const student = students.find((one) => String(one.id) === studentId) ?? null

  function keep(who: Brief, result: ExternalResult) {
    setSaved((rows) => [{ student: who, result }, ...rows])
    setPreset({
      test_name: result.test_name,
      administered_on: result.administered_on,
      agency: result.agency,
    })
    setStudentId("")
    setEntered((count) => count + 1)
    toast(`${studentLabel(who)} 외부 검사 결과를 저장했습니다.`)
  }

  return (
    <section className="external-page">
      <div className="exports-head">
        <h2>외부 검사 결과</h2>
      </div>
      <div className="external-columns">
        <div className="external-entry">
          {/* 저장할 때마다 key를 바꿔 찾기 칸을 비운다 */}
          <StudentSearch
            key={entered}
            students={students}
            value={studentId}
            onChange={setStudentId}
            focus
          />
          {student !== null && (
            <ExternalResultForm
              key={student.id}
              titleId="external-entry-title"
              studentId={student.id}
              preset={preset}
              inline
              onSaved={(result) => keep(student, result)}
              onCancel={() => setStudentId("")}
            />
          )}
        </div>
        <div className="external-saved">
          <h3>이번에 기록한 결과</h3>
          {saved.length === 0 ? (
            <p className="muted">아직 없습니다.</p>
          ) : (
            <div className="history-rows">
              <div className="history-row history-head">
                <span>학생</span>
                <span>검사</span>
                <span>점수</span>
                <span>실시일, 기관</span>
                <span />
              </div>
              {saved.map((row) => (
                <div key={row.result.id} className="history-row">
                  <span>
                    <Link to={`/students/${row.student.id}`}>
                      <StudentLabel student={row.student} />
                    </Link>
                  </span>
                  <span>
                    <span className="history-name" title={row.result.test_name}>
                      <KeepWords text={row.result.test_name} />
                    </span>
                  </span>
                  <span>{scorePreview(row.result)}</span>
                  <span className="history-note">
                    {[dateText(row.result.administered_on, todayISO()), row.result.agency]
                      .filter(Boolean)
                      .join(", ")}
                  </span>
                  <span>
                    <button type="button" className="line-button" onClick={() => setEditing(row)}>
                      수정
                    </button>
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      {editing !== null && (
        <Modal
          labelledBy="external-result-title"
          onClose={() => setEditing(null)}
          className="form-modal"
        >
          <ExternalResultForm
            titleId="external-result-title"
            studentId={editing.student.id}
            initial={editing.result}
            onSaved={(result) => {
              setSaved((rows) =>
                rows.map((row) => (row.result.id === result.id ? { ...row, result } : row)),
              )
              setEditing(null)
            }}
            onDeleted={() => {
              setSaved((rows) => rows.filter((row) => row.result.id !== editing.result.id))
              setEditing(null)
            }}
            onCancel={() => setEditing(null)}
          />
        </Modal>
      )}
    </section>
  )
}

export default ExternalResultsPage
