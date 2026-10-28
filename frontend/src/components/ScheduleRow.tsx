import { useEffect, useRef, useState } from "react"
import { Link } from "react-router"

import { ApiError } from "../api"
import { clockText, scheduleRange, studentLabel, todayISO } from "../format"
import { SCHEDULE_KIND_LABEL } from "../labels"
import type { ScheduleItemOut, ScheduleStatus, StudentListItem } from "../types"
import { KindIcon } from "./Icon"

// 일정 한 줄 — 홈의 일정 블록(4-6 · 4-7)과 월간 일정 화면(4-11)이 같은 부품을 쓴다: 시각 · 학생(또는 제목) · 종류 · 메모,
// 예정이면 일지 쓰기 · 검사 시작 · 완료 · 취소, 완료면 되돌리기. 어디서 눌러도 결과가 같다. '시각 옮기기'(onMove)는 월간 화면만 준다

export type RowLinks = { code?: string; log?: string; assess?: string } // 학생 코드 · '일지 쓰기' · '검사 시작'이 갈 곳 (없으면 안 그린다)

// 줄에 붙는 링크 (4-7). 학생 코드 → 케이스(없으면 학생 화면) — 띠 · 표와 같은 규칙 (4-4).
// '일지 쓰기' → 시각이 지난 개인상담 · 보호자 상담 일정에만: 진행 중 케이스의 일지 칸을 그 일정의 시각으로 연다(케이스가 없거나 종결이면 학생 화면 = 접수 — ?schedule=&at=는 접수를 거쳐도 따라간다).
//   보호자 상담은 ?kind=guardian — 일지 구분이 '보호자 상담'으로 열려 회기로 세어지지 않는다 (4-10, 결정 18).
// '검사 시작' → 시각이 된 재검사 일정에만: 학생 · 검사를 고른 채로 검사 시작 화면
export function scheduleLinks(item: ScheduleItemOut, row: StudentListItem | undefined, now: string): RowLinks {
  if (!row) {
    return {}
  }
  const started = item.status === "planned" && item.starts_at.slice(0, 16) <= now
  const openCase = row.latest_case && row.latest_case.status !== "closed" ? row.latest_case : null
  const query = `?schedule=${item.id}&at=${item.starts_at.slice(0, 16)}${item.kind === "guardian" ? "&kind=guardian" : ""}`
  return {
    code: row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`,
    log: started && (item.kind === "counseling" || item.kind === "guardian") ? `${openCase ? `/cases/${openCase.id}` : `/students/${row.id}`}${query}` : undefined,
    assess: started && item.kind === "retest" && item.assessment_id ? `/assess?student=${row.id}&assessment=${item.assessment_id}` : undefined,
  }
}

// 줄의 굵은 앞부분: 학생이면 '2-1-07 강하루', 아니면 제목(없으면 종류). 월간 격자의 칸 줄도 같은 글자
export function scheduleHead(item: ScheduleItemOut): string {
  return item.student ? studentLabel(item.student) : (item.title ?? SCHEDULE_KIND_LABEL[item.kind] ?? item.kind)
}

// 시각순 목록을 날짜별로 묶는다 — [["2026-10-27", [그날 일정…]], …]
export function byDay(items: ScheduleItemOut[]): [string, ScheduleItemOut[]][] {
  const groups: [string, ScheduleItemOut[]][] = []
  for (const item of items) {
    const day = item.starts_at.slice(0, 10)
    const last = groups[groups.length - 1]
    if (last && last[0] === day) {
      last[1].push(item)
    } else {
      groups.push([day, [item]])
    }
  }
  return groups
}

function ScheduleRow({ item, links, onStatus, onMove }: {
  item: ScheduleItemOut
  links: RowLinks
  onStatus: (item: ScheduleItemOut, status: ScheduleStatus) => void
  onMove?: (item: ScheduleItemOut, startsAt: string) => Promise<void> // 시각 옮기기 (4-11) — 실패하면 던진다(서버 문구가 줄 아래에)
}) {
  const kind = SCHEDULE_KIND_LABEL[item.kind] ?? item.kind
  const head = scheduleHead(item)
  // 뒤에 붙는 설명: 종류(앞부분에 이미 들어 있으면 생략) · 검사 이름
  const what = [head === kind || item.title?.includes(kind) ? null : kind, item.assessment_name].filter(Boolean).join(" · ")
  const [moving, setMoving] = useState(false) // '시각 옮기기' 칸이 열려 있는가
  const [startsAt, setStartsAt] = useState(item.starts_at.slice(0, 16))
  const [moveError, setMoveError] = useState("")
  const [busy, setBusy] = useState(false)
  const focusAfter = useRef<ScheduleStatus | null>(null) // 완료 · 되돌리기를 누른 줄 — 상태가 바뀌어 단추가 바뀌면 바뀐 단추로 초점 (F1 검토: 초점이 빈 곳으로 떨어지지 않게)
  const doneButton = useRef<HTMLButtonElement>(null)
  const undoButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (focusAfter.current !== null && focusAfter.current === item.status) {
      focusAfter.current = null
      ;(item.status === "done" ? undoButton : doneButton).current?.focus()
    }
  }, [item.status])

  const moveRange = scheduleRange(todayISO()) // 옮길 수 있는 범위 — 지난 날짜도 된다 (결정 30: 미뤄진 상담을 실제 한 날로)

  function cancelMove() {
    setMoving(false)
    setStartsAt(item.starts_at.slice(0, 16))
    setMoveError("")
  }

  async function saveMove() {
    if (!onMove) {
      return
    }
    setMoveError("")
    setBusy(true)
    try {
      await onMove(item, startsAt)
      setMoving(false)
    } catch (err) {
      setMoveError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") // 1년 넘게 떨어진 날짜를 직접 쳤으면 서버의 "일정은 앞뒤 1년 안에서만 잡을 수 있습니다." 그대로 (달력에선 칸의 min · max가 먼저 막는다)
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className="schedule-item" data-status={item.status}>
      <span className="schedule-time">{clockText(item.starts_at)}</span>
      <span className="schedule-body">
        <span className="schedule-who"><KindIcon kind={item.kind} />{links.code ? <Link to={links.code}><b>{head}</b></Link> : <b>{head}</b>}{what && ` · ${what}`}</span>
        {item.note && <span className="schedule-note">{item.note}</span>}
        {item.status === "planned" && !moving && (
          // 옮기는 동안엔 숨긴다 — '취소'가 둘(일정 취소 · 옮기기 취소) 보이지 않게
          <span className="schedule-actions">
            {links.log && <Link to={links.log}>일지 쓰기</Link>}
            {links.assess && <Link to={links.assess}>검사 시작</Link>}
            <button type="button" className="line-button" ref={doneButton} onClick={() => { focusAfter.current = "done"; onStatus(item, "done") }}>완료</button>
            <button type="button" className="line-button" onClick={() => onStatus(item, "cancelled")}>취소</button>
            {onMove && !moving && <button type="button" className="line-button" onClick={() => setMoving(true)}>시각 옮기기</button>}
          </span>
        )}
        {item.status === "done" && (
          // 흐린 글자만으로 알리지 않는다 — '완료' 글자를 같이 (F1, 피드백 ⑨ · ⑪)
          <span className="schedule-actions">
            <span className="schedule-state">완료</span>
            <button type="button" className="line-button" ref={undoButton} onClick={() => { focusAfter.current = "planned"; onStatus(item, "planned") }}>되돌리기</button>
          </span>
        )}
        {moving && (
          <span className="schedule-move">
            <input type="datetime-local" value={startsAt} min={moveRange.min} max={moveRange.max} aria-label="옮길 일시" onChange={(e) => setStartsAt(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancelMove() } }} />  {/* Esc는 옮기기만 접는다 — 날짜 창까지 닫지 않게 */}
            <button type="button" className="line-button" disabled={busy || startsAt.length < 16} onClick={saveMove}>저장</button>
            <button type="button" className="line-button" disabled={busy} onClick={cancelMove}>취소</button>
          </span>
        )}
        {moveError && <span className="form-error">{moveError}</span>}
      </span>
    </li>
  )
}

export default ScheduleRow
