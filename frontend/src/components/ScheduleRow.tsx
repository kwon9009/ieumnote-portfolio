import { useEffect, useRef, useState, type KeyboardEvent } from "react"
import { Link } from "react-router"

import { ApiError, getNeisTypes } from "../api"
import { clockText, scheduleRange, studentLabel, todayISO } from "../format"
import { NEIS_SCHEDULE_KINDS, SCHEDULE_KIND_LABEL, scheduleKindLabel } from "../labels"
import type {
  NeisTypes,
  ScheduleItemOut,
  ScheduleNeisFields,
  ScheduleStatus,
  StudentListItem,
} from "../types"
import Clamp from "./Clamp"
import { KindIcon } from "./Icon"
import KeepWords from "./KeepWords"

export type RowLinks = { code?: string; log?: string; assess?: string } // 값이 없으면 링크를 그리지 않는다

// log: 시각이 지난 학생, 보호자 상담에만 있다. 케이스가 없으면 학생 화면으로 간다
// assess: 시각이 된 재검사 일정에만 있다. 학생과 검사를 고른 채로 검사 시작 화면을 연다
export function scheduleLinks(
  item: ScheduleItemOut,
  row: StudentListItem | undefined,
  now: string,
): RowLinks {
  if (!row) {
    return {}
  }
  const started = item.status === "planned" && item.starts_at.slice(0, 16) <= now
  const openCase = row.latest_case && row.latest_case.status !== "closed" ? row.latest_case : null
  const query = `?schedule=${item.id}&at=${item.starts_at.slice(0, 16)}${item.relation && item.relation !== "student" ? `&kind=${item.relation}` : ""}`
  return {
    code: row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`,
    log:
      started && item.kind === "student"
        ? `${openCase ? `/cases/${openCase.id}` : `/students/${row.id}`}${query}`
        : undefined,
    assess:
      started && item.kind === "student" && item.assessment_id
        ? `/assess?student=${row.id}&assessment=${item.assessment_id}`
        : undefined,
  }
}

// 학생 일정은 "강하루 2-1-07", 아니면 제목(없으면 종류)
export function scheduleHead(item: ScheduleItemOut): string {
  return item.student
    ? studentLabel(item.student)
    : (item.title ?? SCHEDULE_KIND_LABEL[item.kind] ?? item.kind)
}

// [["2026-10-27", [그날의 일정]], ...]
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

// 예: "나이스, 심리검사, 집단 심리검사, 45분, 28명"
export function scheduleNeisSummary(item: ScheduleItemOut): string {
  if (
    item.neis_group === null &&
    item.neis_type === null &&
    item.minutes === null &&
    item.headcount === null &&
    !item.neis_line
  ) {
    return "나이스 칸 비어 있음"
  }
  const parts = [
    [item.neis_group, item.neis_type ?? "상담구분 없음"].filter(Boolean).join(" "),
    item.minutes === null ? "시간 안 적음" : `${item.minutes}분`,
  ]
  if (item.headcount !== null) {
    parts.push(`${item.headcount}명`)
  }
  if (item.neis_line) {
    parts.push(item.neis_line)
  }
  return `나이스 ${parts.filter(Boolean).join(", ")}`
}

// 끝 시각이 있으면 그 길이, 없으면 45분
function defaultMinutes(item: ScheduleItemOut): string {
  if (item.minutes !== null) {
    return String(item.minutes)
  }
  if (item.ends_at) {
    const minutes = Math.round((Date.parse(item.ends_at) - Date.parse(item.starts_at)) / 60_000)
    if (minutes >= 1 && minutes <= 600) {
      return String(minutes)
    }
  }
  return "45"
}

// 일정 한 줄. 홈과 일정 화면에서 함께 쓴다
// 학생이 없는 일정은 완료할 때 나이스에 올릴 내용을 줄 안에서 적는다
function ScheduleRow({
  item,
  links,
  onStatus,
  onMove,
  onDone,
  onLog,
}: {
  item: ScheduleItemOut
  links: RowLinks
  onStatus: (item: ScheduleItemOut, status: ScheduleStatus) => void
  // '상담일지 작성'을 이 화면에서 연다. 주지 않으면 케이스 화면으로 가는 링크가 된다
  onLog?: (item: ScheduleItemOut) => void
  onMove?: (item: ScheduleItemOut, startsAt: string) => Promise<void> // 실패하면 던진다
  // 학생이 없는 일정의 완료. 실패하면 던진다
  onDone?: (item: ScheduleItemOut, fields: ScheduleNeisFields) => Promise<void>
}) {
  const kind = scheduleKindLabel(item)
  const head = scheduleHead(item)
  const what = [head === kind || item.title?.includes(kind) ? null : kind, item.assessment_name]
    .filter(Boolean)
    .join(", ")
  // 완료할 때 나이스 칸을 펼치는 일정인지
  const withNeis = NEIS_SCHEDULE_KINDS.includes(item.kind) && onDone !== undefined
  const [moving, setMoving] = useState(false)
  const [startsAt, setStartsAt] = useState(item.starts_at.slice(0, 16))
  const [moveError, setMoveError] = useState("")
  const [busy, setBusy] = useState(false)
  const focusAfter = useRef<ScheduleStatus | null>(null) // 버튼이 바뀌면 새 버튼으로 초점을 옮긴다
  const doneButton = useRef<HTMLButtonElement>(null)
  const undoButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (focusAfter.current !== null && focusAfter.current === item.status) {
      focusAfter.current = null
      ;(item.status === "done" ? undoButton : doneButton).current?.focus()
    }
  }, [item.status])

  // 되돌린 일정이면 전에 적은 값을 그대로 쓴다
  const [finishing, setFinishing] = useState(false)
  const [neis, setNeis] = useState<NeisTypes | null>(null)
  const [neisError, setNeisError] = useState("")
  const [group, setGroup] = useState(item.neis_group ?? "")
  const [neisType, setNeisType] = useState(item.neis_type ?? "")
  const [minutes, setMinutes] = useState(defaultMinutes(item))
  const [headcount, setHeadcount] = useState(item.headcount === null ? "" : String(item.headcount))
  const [line, setLine] = useState(item.neis_line ?? "")
  const groups = neis?.schedule_kinds[item.kind]?.groups ?? []
  const types =
    neis && group
      ? (Object.values(neis.tree).find((category) => group in category)?.[group] ?? [])
      : []

  function openFinish() {
    setFinishing(true)
    setNeisError("")
    getNeisTypes()
      .then((data) => {
        setNeis(data)
        const kindGroups = data.schedule_kinds[item.kind]?.groups ?? []
        // 검사가 있는 학급 일정은 심리검사
        const programGroup =
          item.kind === "program" ? (item.assessment_id ? "심리검사" : "프로그램 운영") : ""
        setGroup((current) => current || (kindGroups.length === 1 ? kindGroups[0] : programGroup))
        setNeisType(
          (current) =>
            current ||
            (data.schedule_kinds[item.kind]?.default ??
              (programGroup === "심리검사" ? "집단 심리검사" : "")),
        )
      })
      .catch(() =>
        setNeisError("나이스 분류 목록을 불러오지 못했습니다. 잠시 뒤 다시 눌러 주세요."),
      )
  }

  function cancelFinish() {
    setFinishing(false)
    setNeisError("")
  }

  function changeGroup(next: string) {
    setGroup(next)
    const nextTypes = neis
      ? (Object.values(neis.tree).find((category) => next in category)?.[next] ?? [])
      : []
    // 새 중분류에 없는 상담구분은 비운다
    setNeisType((current) => (nextTypes.includes(current) ? current : ""))
  }

  async function saveFinish() {
    if (!onDone) {
      return
    }
    setNeisError("")
    setBusy(true)
    try {
      await onDone(item, {
        neis_group: group || undefined,
        neis_type: neisType,
        minutes: minutes === "" ? null : Number(minutes),
        headcount: headcount === "" ? null : Number(headcount),
        neis_line: line.trim(),
      })
      focusAfter.current = "done"
      setFinishing(false)
    } catch (err) {
      setNeisError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  // 미뤄진 상담을 실제로 한 날로 고칠 수 있게 지난 날짜도 허용한다
  const moveRange = scheduleRange(todayISO())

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
      setMoveError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
    } finally {
      setBusy(false)
    }
  }

  const escapeCloses = (close: () => void) => (e: KeyboardEvent) => {
    // 날짜 창까지 닫지 않고 이 칸만 닫는다
    if (e.key === "Escape") {
      e.preventDefault()
      e.stopPropagation()
      close()
    }
  }

  return (
    <li className="schedule-item" data-status={item.status}>
      <span className="schedule-time">{clockText(item.starts_at)}</span>
      <span className="schedule-body">
        <span className="schedule-who">
          <KindIcon kind={item.kind} relation={item.relation} test={item.assessment_id !== null} />
          {links.code ? (
            <Link to={links.code}>
              <b>
                <KeepWords text={head} />
              </b>
            </Link>
          ) : (
            <b>
              <KeepWords text={head} />
            </b>
          )}
          {what && (
            <>
              {" "}
              <KeepWords text={what} />
            </>
          )}
        </span>
        {item.note && (
          <Clamp lines={2} className="schedule-note">
            {item.note}
          </Clamp>
        )}
        {item.status === "planned" && !moving && !finishing && (
          <span className="schedule-actions">
            {(links.log || links.assess) && (
              <span className="schedule-action-set">
                {links.log &&
                  (onLog ? (
                    <button
                      type="button"
                      className="link-button"
                      aria-haspopup="dialog"
                      onClick={() => onLog(item)}
                    >
                      상담일지 작성
                    </button>
                  ) : (
                    <Link to={links.log}>상담일지 작성</Link>
                  ))}
                {links.assess && <Link to={links.assess}>검사 시작</Link>}
              </span>
            )}
            <span className="schedule-action-set">
              <button
                type="button"
                className="line-button"
                ref={doneButton}
                onClick={() => {
                  if (withNeis) {
                    openFinish()
                  } else {
                    focusAfter.current = "done"
                    onStatus(item, "done")
                  }
                }}
              >
                완료
              </button>
              <button
                type="button"
                className="line-button"
                onClick={() => onStatus(item, "cancelled")}
              >
                취소
              </button>
              {onMove && !moving && (
                <button type="button" className="line-button" onClick={() => setMoving(true)}>
                  시각 변경
                </button>
              )}
            </span>
          </span>
        )}
        {item.status === "done" && (
          <span className="schedule-actions">
            <span className="schedule-state">완료</span>
            <button
              type="button"
              className="line-button"
              ref={undoButton}
              onClick={() => {
                focusAfter.current = "planned"
                onStatus(item, "planned")
              }}
            >
              완료 취소
            </button>
          </span>
        )}
        {item.status === "done" && NEIS_SCHEDULE_KINDS.includes(item.kind) && (
          <span className="schedule-neis">{scheduleNeisSummary(item)}</span>
        )}
        {finishing && (
          <span className="schedule-done" onKeyDown={escapeCloses(cancelFinish)}>
            {groups.length > 1 ? (
              <select
                aria-label="나이스 중분류"
                value={group}
                onChange={(e) => changeGroup(e.target.value)}
              >
                <option value="">중분류</option>
                {groups.map((one) => (
                  <option key={one} value={one}>
                    {one}
                  </option>
                ))}
              </select>
            ) : (
              group && <span className="schedule-done-unit">{group}</span>
            )}
            <select
              aria-label="나이스 상담구분"
              value={neisType}
              onChange={(e) => setNeisType(e.target.value)}
              disabled={!group}
            >
              <option value="">상담구분</option>
              {types.map((one) => (
                <option key={one} value={one}>
                  {one}
                </option>
              ))}
            </select>
            <input
              type="number"
              min={1}
              max={600}
              value={minutes}
              aria-label="상담 시간(분)"
              onChange={(e) => setMinutes(e.target.value)}
            />
            <span className="schedule-done-unit">분</span>
            <input
              type="number"
              min={1}
              max={2000}
              value={headcount}
              placeholder="인원"
              aria-label="상담인원(명)"
              onChange={(e) => setHeadcount(e.target.value)}
            />
            <span className="schedule-done-unit">명</span>
            <input
              type="text"
              className="schedule-done-line"
              value={line}
              maxLength={200}
              placeholder="나이스 한 줄 (비우면 자동 입력)"
              aria-label="나이스용 간결 일지"
              onChange={(e) => setLine(e.target.value)}
            />
            <button
              type="button"
              className="line-button"
              disabled={busy || neis === null}
              onClick={saveFinish}
            >
              저장
            </button>
            <button type="button" className="line-button" disabled={busy} onClick={cancelFinish}>
              취소
            </button>
          </span>
        )}
        {neisError && <span className="form-error">{neisError}</span>}
        {moving && (
          <span className="schedule-move">
            <input
              type="datetime-local"
              value={startsAt}
              min={moveRange.min}
              max={moveRange.max}
              aria-label="옮길 일시"
              onChange={(e) => setStartsAt(e.target.value)}
              onKeyDown={escapeCloses(cancelMove)}
            />
            <button
              type="button"
              className="line-button"
              disabled={busy || startsAt.length < 16}
              onClick={saveMove}
            >
              저장
            </button>
            <button type="button" className="line-button" disabled={busy} onClick={cancelMove}>
              취소
            </button>
          </span>
        )}
        {moveError && <span className="form-error">{moveError}</span>}
      </span>
    </li>
  )
}

export default ScheduleRow
