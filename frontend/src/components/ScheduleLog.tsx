import { useEffect, useState } from "react"

import { getCase } from "../api"
import type { NoteOut, ScheduleItemOut } from "../types"
import LogForm from "./LogForm"

// 예정 일정에 상담일지를 쓰는 창. 저장하면 일정이 완료된다
// 진행 중인 케이스가 있으면 지난 일지를 받아 기본값으로 쓴다. 받지 못해도 일지는 쓸 수 있다
function ScheduleLog({
  item,
  caseId,
  titleId,
  onSaved,
  onCancel,
}: {
  item: ScheduleItemOut
  caseId: number | null // 진행 중인 케이스. 없으면 null
  titleId: string // 창 제목의 id
  onSaved: (note: NoteOut | null) => void
  onCancel: () => void
}) {
  // null이면 불러오는 중
  const [history, setHistory] = useState<NoteOut[] | null>(caseId === null ? [] : null)
  useEffect(() => {
    if (caseId === null) {
      return
    }
    let stale = false
    getCase(String(caseId))
      .then((detail) => {
        if (!stale) setHistory(detail.notes)
      })
      .catch(() => {
        if (!stale) setHistory([])
      })
    return () => {
      stale = true
    }
  }, [caseId])

  if (item.student === null) {
    return null
  }
  if (history === null) {
    return (
      <p className="muted" id={titleId}>
        불러오는 중…
      </p>
    )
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
