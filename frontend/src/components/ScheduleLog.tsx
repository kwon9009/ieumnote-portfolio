import { useEffect, useState } from "react"

import { getCase } from "../api"
import type { NoteOut, ScheduleItemOut } from "../types"
import LogForm from "./LogForm"

// 예정 일정에 상담일지를 그 화면에서 쓴다 (F25-e, 결정 145). 홈의 오늘 일정과 일정 화면(날짜 창, 지난 일정)의 '상담일지 작성'이 이 부품을 연다.
// 전에는 그 버튼이 케이스 화면으로 옮겨 가서 그 화면의 양식을 열었다(피드백 5번: 화면이 너무 왔다 갔다 한다).
// 양식은 케이스 화면과 같은 LogForm이고 저장도 같은 주소다(POST /api/schedule/{id}/log: 일정은 완료가 되고, 학생과 한 첫 상담이면 상담이 시작된다).
// 진행 중 상담이 있으면 그 일지들을 받아 상담 시간과 상담구분의 기본값을 지난 일지에서 가져온다(케이스 화면에서 열 때와 같다. 열람 기록도 전처럼 한 번 남는다).
// 못 받으면 기본값만 다르고 쓰는 데는 지장이 없다
function ScheduleLog({ item, caseId, titleId, onSaved, onCancel }: {
  item: ScheduleItemOut // 학생 일정(내담자별)이어야 한다. 줄에 '상담일지 작성'이 보이는 일정이 그렇다
  caseId: number | null // 그 학생의 진행 중 상담. 없으면(처음이거나 종결) 기본값만 쓴다
  titleId: string // 창 제목의 id
  onSaved: (note: NoteOut | null) => void
  onCancel: () => void
}) {
  const [history, setHistory] = useState<NoteOut[] | null>(caseId === null ? [] : null) // null = 받는 중
  useEffect(() => {
    if (caseId === null) {
      return
    }
    let stale = false
    getCase(String(caseId))
      .then((detail) => { if (!stale) setHistory(detail.notes) })
      .catch(() => { if (!stale) setHistory([]) })
    return () => { stale = true }
  }, [caseId])

  if (item.student === null) {
    return null
  }
  if (history === null) {
    return <p className="muted" id={titleId}>불러오는 중…</p>
  }
  return (
    <LogForm
      titleId={titleId}
      fixedStudent={item.student}
      history={history}
      schedule={{ id: item.id, starts_at: item.starts_at, relation: item.relation }}
      onSaved={({ note }) => onSaved(note)}
      onCancel={onCancel}
    />
  )
}

export default ScheduleLog
