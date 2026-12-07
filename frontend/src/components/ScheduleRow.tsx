import { Fragment, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react"
import { Link } from "react-router"

import { ApiError, getNeisTypes } from "../api"
import { clockText, scheduleRange, studentLabel, todayISO } from "../format"
import { NEIS_SCHEDULE_KINDS, SCHEDULE_KIND_LABEL, scheduleKindLabel } from "../labels"
import type { NeisTypes, ScheduleItemOut, ScheduleNeisFields, ScheduleStatus, StudentListItem } from "../types"
import Clamp from "./Clamp"
import { KindIcon } from "./Icon"

// 일정 한 줄 — 홈의 일정 블록(4-6 · 4-7)과 월간 일정 화면(4-11)이 같은 부품을 쓴다: 시각 · 학생(또는 제목) · 종류 · 메모,
// 예정이면 일지 쓰기 · 검사 시작 · 완료 · 취소, 완료면 되돌리기. 어디서 눌러도 결과가 같다. '시각 옮기기'(onMove)는 월간 화면만 준다.
// 학생 없는 일정(학급 검사 · 연계 회의 · 행정 업무)의 '완료'는 줄 안에 작은 칸을 펼쳐 나이스 한 줄(중분류 · 상담구분 · 걸린 시간 · 인원 · 한 줄)을 적고 저장한다 —
// 한 일정 = 나이스 줄 하나 (F9-a2-①a, 결정 40). 학생 일정의 나이스 칸은 상담일지에, '기타'는 나이스에 안 올리니 바로 완료

export type RowLinks = { code?: string; log?: string; assess?: string } // 학생 코드 · '일지 쓰기' · '검사 시작'이 갈 곳 (없으면 안 그린다)

// 줄에 붙는 링크 (4-7). 학생 코드 → 케이스(없으면 학생 화면) — 띠 · 표와 같은 규칙 (4-4).
// '일지 쓰기' → 시각이 지난 개인상담 · 보호자 상담 일정에만: 진행 중 케이스의 일지 칸을 그 일정의 시각으로 연다(케이스가 없거나 종결이면 학생 화면 = 접수 — ?schedule=&at=는 접수를 거쳐도 따라간다).
//   보호자 상담은 ?kind=guardian — 일지 구분이 '보호자 상담'으로 열려 회기로 세어지지 않는다 (4-10, 결정 18).
//   F25-e(결정 145)부터 홈과 일정 화면은 이 링크로 옮겨 가지 않고 그 화면의 창에서 쓴다(ScheduleRow의 onLog, components/ScheduleLog).
//   링크의 주소는 '쓸 수 있는 일정인가'의 표시로 남고, onLog를 주지 않은 곳에서는 전처럼 링크로 그린다
// '검사 시작' → 시각이 된 재검사 일정에만: 학생 · 검사를 고른 채로 검사 시작 화면
export function scheduleLinks(item: ScheduleItemOut, row: StudentListItem | undefined, now: string): RowLinks {
  if (!row) {
    return {}
  }
  const started = item.status === "planned" && item.starts_at.slice(0, 16) <= now
  const openCase = row.latest_case && row.latest_case.status !== "closed" ? row.latest_case : null
  const query = `?schedule=${item.id}&at=${item.starts_at.slice(0, 16)}${item.relation && item.relation !== "student" ? `&kind=${item.relation}` : ""}`
  return {
    code: row.latest_case ? `/cases/${row.latest_case.id}` : `/students/${row.id}`,
    log: started && item.kind === "student" ? `${openCase ? `/cases/${openCase.id}` : `/students/${row.id}`}${query}` : undefined,
    assess: started && item.kind === "student" && item.assessment_id ? `/assess?student=${row.id}&assessment=${item.assessment_id}` : undefined,
  }
}

// 줄의 굵은 앞부분: 학생이면 '2-1-07 강하루', 아니면 제목(없으면 종류). 월간 격자의 칸 줄도 같은 글자
export function scheduleHead(item: ScheduleItemOut): string {
  return item.student ? studentLabel(item.student) : (item.title ?? SCHEDULE_KIND_LABEL[item.kind] ?? item.kind)
}

// 붙임표가 든 낱말(GAD-7, 2-1-07)은 낱말째 묶어 붙임표에서 줄이 갈리지 않게 한다 (F22-d). 전엔 좁은 열에서 'GAD-'와 '7'로 갈렸다.
// 낱말 사이에서는 평소처럼 줄이 바뀌므로 이름이 긴 검사도 옆으로 넘치지 않는다. 글자는 그대로다(복사하거나 글로 찾을 때 달라지지 않는다)
function keepWords(text: string): ReactNode {
  return text.split(" ").map((word, index) => (
    <Fragment key={index}>{index > 0 && " "}{word.includes("-") ? <span className="keep-word">{word}</span> : word}</Fragment>
  ))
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

// 완료한 학생 없는 일정의 나이스 한 줄 요약 — "나이스 · 심리검사 · 집단 심리검사 · 45분 · 28명 · …". 아무것도 안 적었으면 '아직 안 채움'(내보내기의 '채울 줄')
export function scheduleNeisSummary(item: ScheduleItemOut): string {
  if (item.neis_group === null && item.neis_type === null && item.minutes === null && item.headcount === null && !item.neis_line) {
    return "나이스 칸 비어 있음"
  }
  const parts = [[item.neis_group, item.neis_type ?? "상담구분 없음"].filter(Boolean).join(" "), item.minutes === null ? "시간 안 적음" : `${item.minutes}분`]
  if (item.headcount !== null) {
    parts.push(`${item.headcount}명`)
  }
  if (item.neis_line) {
    parts.push(item.neis_line)
  }
  return `나이스 ${parts.filter(Boolean).join(", ")}`
}

// 걸린 시간 기본값: 끝 시각이 있으면 그 길이, 없으면 45분(수업 한 시간 — 일지와 같은 기본값)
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

function ScheduleRow({ item, links, onStatus, onMove, onDone, onLog }: {
  item: ScheduleItemOut
  links: RowLinks
  onStatus: (item: ScheduleItemOut, status: ScheduleStatus) => void
  onLog?: (item: ScheduleItemOut) => void // '상담일지 작성'을 이 화면에서 연다 (F25-e, 결정 145). 주지 않으면 전처럼 케이스 화면으로 가는 링크다
  onMove?: (item: ScheduleItemOut, startsAt: string) => Promise<void> // 시각 옮기기 (4-11) — 실패하면 던진다(서버 문구가 줄 아래에)
  onDone?: (item: ScheduleItemOut, fields: ScheduleNeisFields) => Promise<void> // 학생 없는 일정의 완료 — 나이스 한 줄과 함께 (F9-a2-①a). 실패하면 던진다
}) {
  const kind = scheduleKindLabel(item)
  const head = scheduleHead(item)
  // 뒤에 붙는 설명: 종류(앞부분에 이미 들어 있으면 생략) · 검사 이름
  const what = [head === kind || item.title?.includes(kind) ? null : kind, item.assessment_name].filter(Boolean).join(", ")
  const withNeis = NEIS_SCHEDULE_KINDS.includes(item.kind) && onDone !== undefined // 이 줄의 '완료'가 나이스 칸을 펼치는가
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

  // 완료 칸 (나이스 한 줄): 열 때 분류 목록을 받고(모듈이 한 번 받아 기억한다) 종류의 기본값을 채운다 — 전에 적은 값(되돌린 일정)이 있으면 그대로
  const [finishing, setFinishing] = useState(false)
  const [neis, setNeis] = useState<NeisTypes | null>(null)
  const [neisError, setNeisError] = useState("")
  const [group, setGroup] = useState(item.neis_group ?? "")
  const [neisType, setNeisType] = useState(item.neis_type ?? "")
  const [minutes, setMinutes] = useState(defaultMinutes(item))
  const [headcount, setHeadcount] = useState(item.headcount === null ? "" : String(item.headcount))
  const [line, setLine] = useState(item.neis_line ?? "")
  const groups = neis?.schedule_kinds[item.kind]?.groups ?? []
  const types = neis && group ? (Object.values(neis.tree).find((category) => group in category)?.[group] ?? []) : []

  function openFinish() {
    setFinishing(true)
    setNeisError("")
    getNeisTypes()
      .then((data) => {
        setNeis(data)
        const kindGroups = data.schedule_kinds[item.kind]?.groups ?? []
        const programGroup = item.kind === "program" ? (item.assessment_id ? "심리검사" : "프로그램 운영") : ""   // 프로그램별 기본 중분류 (결정 64): 검사가 붙은 학급 검사면 심리검사
        setGroup((current) => current || (kindGroups.length === 1 ? kindGroups[0] : programGroup))
        setNeisType((current) => current || (data.schedule_kinds[item.kind]?.default ?? (programGroup === "심리검사" ? "집단 심리검사" : "")))
      })
      .catch(() => setNeisError("나이스 분류 목록을 받지 못했습니다. 잠시 뒤 다시 눌러 주세요."))
  }

  function cancelFinish() {
    setFinishing(false)
    setNeisError("")
  }

  function changeGroup(next: string) {
    setGroup(next)
    const nextTypes = neis ? (Object.values(neis.tree).find((category) => next in category)?.[next] ?? []) : []
    setNeisType((current) => (nextTypes.includes(current) ? current : "")) // 중분류를 바꾸면 그 목록에 없는 상담구분은 비운다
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

  const escapeCloses = (close: () => void) => (e: KeyboardEvent) => { // Esc는 이 칸만 접는다 — 날짜 창까지 닫지 않게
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
        <span className="schedule-who"><KindIcon kind={item.kind} relation={item.relation} test={item.assessment_id !== null} />{links.code ? <Link to={links.code}><b>{keepWords(head)}</b></Link> : <b>{keepWords(head)}</b>}{what && <>{" "}{keepWords(what)}</>}</span>
        {item.note && <Clamp lines={2} className="schedule-note">{item.note}</Clamp>}  {/* 긴 메모는 두 줄만 보이고 '더 보기'로 (F22-f) */}
        {item.status === "planned" && !moving && !finishing && (
          // 옮기는 · 완료 칸을 적는 동안엔 숨긴다 — '취소'가 둘 보이지 않게
          <span className="schedule-actions">
            {/* 링크는 링크끼리, 버튼은 버튼끼리 붙여 둔다 (F22-d). 열이 좁으면 링크 줄과 버튼 줄로 나뉜다.
                전엔 넷이 한 줄에 눌려 '상담일지 작성'과 '검사 시작'의 글자가 두 줄로 꺾였다(지난 일정 목록에서 검사가 붙은 일정) */}
            {(links.log || links.assess) && (
              <span className="schedule-action-set">
                {/* 상담일지 작성 (F25-e): 화면을 옮기지 않고 창으로 연다. 창을 여는 것이라 링크가 아니라 버튼이다(모양은 옆의 링크와 같다) */}
                {links.log && (onLog
                  ? <button type="button" className="link-button" aria-haspopup="dialog" onClick={() => onLog(item)}>상담일지 작성</button>
                  : <Link to={links.log}>상담일지 작성</Link>)}
                {links.assess && <Link to={links.assess}>검사 시작</Link>}
              </span>
            )}
            <span className="schedule-action-set">
              <button type="button" className="line-button" ref={doneButton} onClick={() => { if (withNeis) { openFinish() } else { focusAfter.current = "done"; onStatus(item, "done") } }}>완료</button>
              <button type="button" className="line-button" onClick={() => onStatus(item, "cancelled")}>취소</button>
              {onMove && !moving && <button type="button" className="line-button" onClick={() => setMoving(true)}>시각 변경</button>}
            </span>
          </span>
        )}
        {item.status === "done" && (
          // 흐린 글자만으로 알리지 않는다 — '완료' 글자를 같이 (F1, 피드백 ⑨ · ⑪)
          <span className="schedule-actions">
            <span className="schedule-state">완료</span>
            <button type="button" className="line-button" ref={undoButton} onClick={() => { focusAfter.current = "planned"; onStatus(item, "planned") }}>완료 취소</button>
          </span>
        )}
        {item.status === "done" && NEIS_SCHEDULE_KINDS.includes(item.kind) && (
          <span className="schedule-neis">{scheduleNeisSummary(item)}</span>  /* 완료한 학생 없는 일정 — 나이스 줄 하나가 어떻게 나갈지 (아무것도 안 적었으면 '아직 안 채움') */
        )}
        {finishing && (
          // 학생 없는 일정의 완료 칸: 중분류(행정 업무만 고름) · 상담구분 · 걸린 시간 · 인원 · 나이스 한 줄 → 저장이 곧 완료
          <span className="schedule-done" onKeyDown={escapeCloses(cancelFinish)}>
            {groups.length > 1
              ? (
                <select aria-label="나이스 중분류" value={group} onChange={(e) => changeGroup(e.target.value)}>
                  <option value="">중분류</option>
                  {groups.map((one) => <option key={one} value={one}>{one}</option>)}
                </select>
              )
              : group && <span className="schedule-done-unit">{group}</span>}
            <select aria-label="나이스 상담구분" value={neisType} onChange={(e) => setNeisType(e.target.value)} disabled={!group}>
              <option value="">상담구분</option>
              {types.map((one) => <option key={one} value={one}>{one}</option>)}
            </select>
            <input type="number" min={1} max={600} value={minutes} aria-label="상담 시간(분)" onChange={(e) => setMinutes(e.target.value)} />
            <span className="schedule-done-unit">분</span>
            <input type="number" min={1} max={2000} value={headcount} placeholder="인원" aria-label="상담인원(명)" onChange={(e) => setHeadcount(e.target.value)} />
            <span className="schedule-done-unit">명</span>
            <input type="text" className="schedule-done-line" value={line} maxLength={200} placeholder="나이스 한 줄 (비우면 자동 입력)" aria-label="나이스용 간결 일지" onChange={(e) => setLine(e.target.value)} />
            <button type="button" className="line-button" disabled={busy || neis === null} onClick={saveFinish}>저장</button>
            <button type="button" className="line-button" disabled={busy} onClick={cancelFinish}>취소</button>
          </span>
        )}
        {neisError && <span className="form-error">{neisError}</span>}
        {moving && (
          <span className="schedule-move">
            <input type="datetime-local" value={startsAt} min={moveRange.min} max={moveRange.max} aria-label="옮길 일시" onChange={(e) => setStartsAt(e.target.value)}
              onKeyDown={escapeCloses(cancelMove)} />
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
