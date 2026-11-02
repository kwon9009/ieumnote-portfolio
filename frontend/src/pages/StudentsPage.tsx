import { type ReactNode, useEffect, useRef, useState } from "react"
import { Link, useSearchParams } from "react-router"

import { ApiError, getRoster, getStudents, getUnassigned, getUnassignedCounts } from "../api"
import ConcernBadge from "../components/ConcernBadge"
import Modal from "../components/Modal"
import Pager from "../components/Pager"
import QuickNoteForm from "../components/QuickNoteForm"
import StudentTable, { RecordButton } from "../components/StudentTable"
import { seatOf, studentLabel, studentMatches, todayISO } from "../format"
import { pageCount, pageParam, pageSlice } from "../paging"
import type { RosterItem, StudentListItem, UnassignedCounts, UnassignedItem } from "../types"

const MINE_PAGE = 20 // 담당 학생 표 한 쪽
const FREE_PAGE = 20 // '담당 없음' 목록 한 쪽 — 표 대신 보이는 목록이라 표와 같은 수
const FOUND_PAGE = 10 // 찾을 때 표 아래 목록(담당 없는 학생 · 다른 선생님 학생) 한 쪽

type RecordTarget = { id: number; name: string; display_code: string; mine: boolean } // '기록' 창을 연 학생 — mine: 이미 내 담당인가(저장 뒤 문구)

// 학생 목록 화면: 내 담당 학생을 위험도순으로(홈의 표와 같은 칸, 4-4) + 전교생 찾기 + 학생 등록 (4-9-c)
// 담당 학생 = 내가 접수 · 검사 · 일정을 시작한 학생(결정 17). 기본은 내 학생만 — 담당 아닌 학생은 찾기로 닿고, 늘 펼쳐 두지 않는다
// (F4-2-b · 결정 34, 사용자 피드백 2026-10-28 '표 밑에 또 떠서 스크롤': 학교 상담은 신청 · 의뢰가 오면 그 학생을 찾아 접수하는 흐름 — 조사 기록).
// 담당 없는 학생(등록만 한 학생)은 '담당 없음' 칩을 누르면 표 대신 보인다 — 정서행동특성검사 관심군이 앞에, 뱃지와 함께(아무도 맡지 않았어도 학교가 계속 살피는 학생).
// 칩엔 수만(기록 없는 주소), 관심군이 실린 목록은 칩을 처음 열 때 받는다(서버가 열람 기록 — 기록 한 줄 = 실제로 연 것).
// 열어서 접수하거나 검사를 시작하면 내 학생이 된다. 찾기는 늘 전교생 명단에서 — 내 학생은 표, 그 밖(담당 없음 · 다른 선생님 학생은 이름만, 열리지 않는다)은 표 아래.
// 학년 · 반 · '담당 없음' · 쪽은 주소에(?grade=2&class=3&unassigned=1&page=2) — 학생을 열었다가 '뒤로' 오면 보던 자리로. 찾기 글자는 주소에 두지 않는다
// (치는 동안 주소를 바꾸면 입력이 끊긴다). 그래서 찾는 동안의 두 목록의 쪽은 화면 안에만 둔다 — 돌아오면 찾기 칸이 비니 그 쪽도 뜻이 없다
// 기록 한 줄 (F9-a2-①b, 결정 53): 케이스 없는 학생 줄(담당 표 · 찾기의 담당 없음 · '담당 없음' 목록)의 '기록' → 작은 창 — 케이스를 열지 않고 적는다.
// 저장하면 목록을 다시 받는다(담당 없던 학생은 내 담당 표로 옮겨 온다) · 알림 한 줄
function StudentsPage() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // 내 담당. null = 아직 불러오는 중
  const [roster, setRoster] = useState<RosterItem[] | null>([]) // 올해 전교생 — 담당과 무관, 점수 · 관심군 없음(학년 칩 · 찾기). null = 못 불러옴(담당 표는 그대로 보인다)
  const [counts, setCounts] = useState<UnassignedCounts | null>(null) // 담당 없는 학생 수('담당 없음' 칩). 불러온 뒤의 null = 못 불러옴
  const [free, setFree] = useState<UnassignedItem[] | "failed" | null>(null) // 담당 없는 학생(관심군과 함께) — '담당 없음'을 처음 열 때 받는다. null = 아직 안 받음
  const [error, setError] = useState("") // 실패 이유 (없으면 빈 글자)
  const [query, setQuery] = useState("") // 이름 · 학년-반 찾기 칸
  const [searchParams, setSearchParams] = useSearchParams()
  const [localPages, setLocalPages] = useState({ key: "", mine: 0, others: 0 }) // 찾는 동안의 표 쪽 · 아래 목록의 쪽. key = 그때의 거르는 조건 — 조건이 바뀌면 첫 쪽으로 본다
  const tableTop = useRef<HTMLDivElement>(null)
  const othersTop = useRef<HTMLDivElement>(null)
  const searchBox = useRef<HTMLInputElement>(null)
  const wantFree = searchParams.get("unassigned") === "1" // 주소가 '담당 없음' 보기를 가리키나
  const [recording, setRecording] = useState<RecordTarget | null>(null) // '기록' 창을 연 학생 (F9-a2-①b)
  const [saved, setSaved] = useState("") // 방금 저장한 기록 한 줄의 알림 문구
  const [reloadCount, setReloadCount] = useState(0) // 기록을 저장할 때마다 1씩 — 담당 표 · 명단 · 수를 다시 받는다
  const savedLine = useRef<HTMLParagraphElement>(null)

  // 화면이 처음 그려진 뒤 한 번(그리고 기록을 저장할 때마다): 내 담당 · 전교생 명단 · 담당 없는 학생 수를 같이 묻는다
  useEffect(() => {
    async function load() {
      try {
        const [mine, everyone, freeCounts] = await Promise.all([getStudents(), getRoster().catch(() => null), getUnassignedCounts().catch(() => null)]) // 명단 · 수는 못 받아도 담당 표는 보인다
        setStudents(mine)
        setRoster(everyone)
        setCounts(freeCounts)
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [reloadCount])

  // 기록 한 줄을 저장한 뒤 (F9-a2-①b): 창을 닫고 목록을 다시 받는다 — 담당 없던 학생은 내 담당 표로 옮겨 온다. 초점은 알림 문구로(연 자리의 버튼이 사라질 수 있다)
  function recordSaved(target: RecordTarget) {
    setRecording(null)
    setSaved(`${studentLabel(target)} · 기록 한 줄 저장${target.mine ? "" : " · 담당 학생이 되었습니다"}`)
    setFree(null) // '담당 없음' 목록은 열려 있으면 바로, 아니면 다음에 열 때 다시 받는다
    setReloadCount((count) => count + 1)
  }
  useEffect(() => {
    if (saved) {
      savedLine.current?.focus()
    }
  }, [saved])

  // '담당 없음'을 처음 열 때(주소로 바로 와도) 한 번 받는다 — 관심군이 실려 서버가 열람 기록을 남기므로, 칩의 수만 볼 땐 받지 않는다
  useEffect(() => {
    if (!wantFree || counts === null || free !== null) {
      return
    }
    let stale = false
    getUnassigned().then((rows) => { if (!stale) setFree(rows) }, () => { if (!stale) setFree("failed") })
    return () => {
      stale = true
    }
  }, [wantFree, counts, free])

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const everyone = roster ?? []
  const mineIds = new Set(students.map((one) => one.id))
  // 학년 칩 · 반 고르기에 놓을 자리: 내 담당과 전교생 명단에 있는 학년 · 반만
  const classesOf = new Map<number, Set<number>>()
  for (const one of [...students, ...everyone]) {
    const [grade, classNo] = seatOf(one.display_code)
    classesOf.set(grade, (classesOf.get(grade) ?? new Set<number>()).add(classNo))
  }
  const grades = [...classesOf.keys()].sort((a, b) => a - b)
  const grade = classesOf.has(Number(searchParams.get("grade"))) ? Number(searchParams.get("grade")) : null // 없는 학년이면 전체
  const classes = grade === null ? [] : [...(classesOf.get(grade) ?? [])].sort((a, b) => a - b)
  const classNo = classes.includes(Number(searchParams.get("class"))) ? Number(searchParams.get("class")) : null
  const seat = grade === null ? "" : classNo === null ? String(grade) : `${grade}-${classNo}` // 찾기 칸과 같은 규칙('2' · '2-3')으로 거른다
  const seatLabel = grade === null ? "" : classNo === null ? `${grade}학년` : `${grade}학년 ${classNo}반`

  const onlyFree = wantFree && counts !== null // '담당 없음' 보기 — 수를 못 받았으면(칩이 없으니 끌 수도 없다) 표로
  const wanted = query.trim()
  const searching = wanted !== ""
  const filtering = searching || seat !== ""
  const shown = (one: { display_code: string; name: string }) => studentMatches(one, seat) && studentMatches(one, wanted)
  const matches = students.filter(shown)
  const showTable = searching || !onlyFree
  // 찾을 때 표 아래: 내 학생이 아닌 전교생(담당 없음 · 다른 선생님 학생) — 명단에서, 관심군 없이(찾아서 여는 자리 — 관심군은 학생 화면 머리에)
  const found = searching ? everyone.filter((one) => !mineIds.has(one.id) && shown(one)) : []
  // '담당 없음' 보기의 목록: 관심군이 앞(서버 순서). 받은 뒤에 내가 맡은 학생은 표에만
  const freeRows = onlyFree && Array.isArray(free) ? free.filter((one) => !mineIds.has(one.id) && shown(one)) : []
  const listed = searching ? found.length : freeRows.length // 표 아래(또는 표 대신) 목록의 줄 수
  const filterKey = `${seat}|${wanted}`
  const local = localPages.key === filterKey ? localPages : { key: filterKey, mine: 0, others: 0 }
  const urlPage = pageParam(searchParams.get("page"))
  const mineCount = pageCount(matches.length, MINE_PAGE)
  // 쪽: 찾는 중이면 화면 안의 쪽, 아니면 주소의 ?page=(표든 '담당 없음' 목록이든 보이는 하나). 쪽이 없어졌으면(줄이 줄어서 · 주소의 큰 수) 마지막 쪽
  const page = Math.min(searching ? local.mine : urlPage, mineCount - 1)
  const listSize = searching ? FOUND_PAGE : FREE_PAGE
  const listCount = pageCount(listed, listSize)
  const listNow = Math.min(searching ? local.others : urlPage, listCount - 1)

  // 학년 · 반 · '담당 없음' · 쪽을 주소에 (replace — 고를 때마다 '뒤로'가 멈추지 않게). 쪽을 주지 않으면 첫 쪽 — 조건을 바꾸면 목록은 첫 쪽부터
  function setView(nextGrade: number | null, nextClass: number | null, nextPage = 0, nextFree = onlyFree) {
    const params: Record<string, string> = {}
    if (nextGrade !== null) {
      params.grade = String(nextGrade)
      if (nextClass !== null) {
        params.class = String(nextClass)
      }
    }
    if (nextFree) {
      params.unassigned = "1"
    }
    if (nextPage > 0) {
      params.page = String(nextPage + 1)
    }
    setSearchParams(params, { replace: true })
  }

  // 비었을 때 한 줄 — 무엇이 어디에 없는지. 학년 · 반을 고른 채 찾았으면 한 번에 전체에서 다시 찾는 길과 함께(다른 학년 학생을 '없는 학생'으로 읽지 않게)
  let empty: ReactNode = null
  if (searching) {
    if (matches.length === 0 && found.length === 0) {
      empty = seat === ""
        ? "찾는 학생이 없습니다."
        : <>
            {seatLabel}에서 찾는 학생이 없습니다.{" "}
            {/* 누르면 이 단추가 사라지므로 초점은 찾기 칸으로 — 이어서 고쳐 칠 수 있게 */}
            <button type="button" className="link-button" onClick={() => { setView(null, null); searchBox.current?.focus() }}>전체 학년에서 찾기</button>
          </>
    }
  } else if (onlyFree) {
    if (free === null) {
      empty = "불러오는 중…"
    } else if (Array.isArray(free) && freeRows.length === 0) {
      empty = seat === "" ? "담당 없는 학생이 없습니다." : `${seatLabel}에 담당 없는 학생이 없습니다.`
    }
  } else if (students.length === 0) {
    empty = counts !== null && counts.total > 0
      ? "담당 학생이 없습니다. '담당 없음'에서 학생을 열어 접수하면 담당이 됩니다."
      : everyone.length > 0 ? "담당 학생이 없습니다." : "담당 학생이 없습니다. 학생 등록으로 명단을 넣어 주세요."
  } else if (matches.length === 0) {
    empty = `${seatLabel}에 담당 학생이 없습니다.`
  }

  return (
    <section className="students">
      <div className="students-head">
        <h2>학생 목록</h2>
        {/* 보이는 목록을 말한다 — '담당 없음' 보기에선 표가 숨으니 그 목록의 수와 순서 */}
        <span className="muted">
          {onlyFree && counts !== null ? `담당 없음 ${counts.total}명 · 관심군 먼저` : `담당 학생 ${students.length}명 · 위험도순`}
          {roster !== null && ` · 전교생 ${everyone.length}명`}
        </span>
        <Link className="fill-button students-register" to="/students/new">학생 등록</Link>
        {(students.length > 0 || everyone.length > 0) && (
          <input
            ref={searchBox}
            type="search"
            className="student-search"
            placeholder="이름 · 학년-반으로 찾기"
            aria-label="이름 · 학년-반으로 찾기"
            value={query}
            onChange={(e) => setQuery(e.target.value)} // 찾는 글자가 바뀌면 두 목록 모두 첫 쪽부터(조건이 바뀌어 저절로). 주소의 쪽은 그대로 — 찾기를 비우면 보던 쪽으로
          />
        )}
      </div>
      {saved && <p className="students-saved" role="status" tabIndex={-1} ref={savedLine}>{saved}</p>}
      {!onlyFree && !searching && <RiskLine students={students} />}
      {grades.length > 0 && (
        <div className="seat-filter">
          {/* 학년 칩 + 반 고르기 (F4-2) — 반은 학년마다 스무 개 남짓이라 칩 대신 고르기 칸 */}
          <div className="seat-group" role="group" aria-label="학년 · 반">
            <button type="button" className="chip seat-chip" aria-pressed={grade === null} onClick={() => setView(null, null)}>전체</button>
            {grades.map((one) => (
              <button type="button" key={one} className="chip seat-chip" aria-pressed={grade === one} onClick={() => setView(one, null)}>{one}학년</button>
            ))}
            {grade !== null && (
              <select className="seat-class" aria-label="반" value={classNo ?? ""} onChange={(e) => setView(grade, e.target.value === "" ? null : Number(e.target.value))}>
                <option value="">전체 반</option>
                {classes.map((one) => <option key={one} value={one}>{one}반</option>)}
              </select>
            )}
          </div>
          {/* '담당 없음' (F4-2-b): 누르면 표 대신 담당 없는 학생 — 켤 때는 학년 · 반을 풀어 칩이 알린 관심군이 바로 보이게(켠 뒤엔 같이 걸린다).
              수를 받았으면 0명이어도 늘 그린다(누른 칩이 사라지며 초점을 잃지 않게). 찾는 동안은 찾기가 전교생을 보므로 숨긴다 */}
          {counts !== null && !searching && (
            <button
              type="button"
              className="chip seat-chip free-chip"
              aria-pressed={onlyFree}
              onClick={() => (onlyFree ? setView(grade, classNo, 0, false) : setView(null, null, 0, true))}
            >
              담당 없음 {counts.total}
              {counts.concern > 0 && ` · 관심군 ${counts.concern}`}
              {counts.suicide > 0 && <span className="free-urgent"> · 자살위험 {counts.suicide}</span>}
            </button>
          )}
          {filtering && !(onlyFree && !searching && !Array.isArray(free)) && (
            <span className="muted seat-found">
              {searching ? `담당 ${matches.length}명${found.length > 0 ? ` · 그 밖에 ${found.length}명` : ""}` : onlyFree ? `${freeRows.length}명` : `담당 ${matches.length}명`}
            </span>
          )}
        </div>
      )}
      {roster === null && <p className="form-error">전교생 명단을 불러오지 못했습니다.</p>}
      {(counts === null || (onlyFree && free === "failed")) && <p className="form-error">담당 없는 학생을 불러오지 못했습니다.</p>}
      {empty !== null && <p className="muted">{empty}</p>}
      {showTable && matches.length > 0 && (
        // tabIndex -1 : 긴 표의 아래에서 쪽을 넘기면 표 머리로 올리면서 초점도 여기로(Pager의 top) — 초점이 화면 밖 쪽 번호에 남지 않게
        <div className="students-mine" ref={tableTop} tabIndex={-1}>
          <StudentTable rows={pageSlice(matches, page, MINE_PAGE)} today={todayISO()} onRecord={(row) => setRecording({ id: row.id, name: row.name, display_code: row.display_code, mine: true })} />
          <Pager
            page={page}
            count={mineCount}
            onPage={(next) => (searching ? setLocalPages({ ...local, mine: next }) : setView(grade, classNo, next))}
            label="담당 학생 쪽"
            top={tableTop}
          />
        </div>
      )}
      {listed > 0 && (
        <div className="roster" ref={othersTop} tabIndex={-1}>
          <ul className="roster-list">
            {searching
              ? pageSlice(found, listNow, listSize).map((one) => (
                  <li key={one.id}>
                    {one.counselor_name === null
                      ? <>
                          <Link to={`/students/${one.id}`}>{studentLabel(one)}</Link><span className="muted"> · 담당 없음</span>
                          {/* 열어서 접수 · 검사를 시작하거나 기록 한 줄을 적으면 내 학생 */}
                          <RecordButton student={one} onClick={() => setRecording({ id: one.id, name: one.name, display_code: one.display_code, mine: false })} />
                        </>
                      : <><span className="roster-other">{studentLabel(one)}</span><span className="muted"> · {one.counselor_name} 선생님</span></>}
                  </li>
                ))
              // '담당 없음' 보기: 다 담당 없음이라 꼬리 없이 관심군 뱃지만
              : pageSlice(freeRows, listNow, listSize).map((one) => (
                  <li key={one.id}>
                    <Link to={`/students/${one.id}`}>{studentLabel(one)}</Link>
                    <ConcernBadge student={one} />
                    <RecordButton student={one} onClick={() => setRecording({ id: one.id, name: one.name, display_code: one.display_code, mine: false })} />
                  </li>
                ))}
          </ul>
          <Pager
            page={listNow}
            count={listCount}
            onPage={(next) => (searching ? setLocalPages({ ...local, others: next }) : setView(grade, classNo, next))}
            label={searching ? "그 밖의 학생 쪽" : "담당 없는 학생 쪽"}
            top={othersTop}
          />
        </div>
      )}
      {recording && (
        <Modal labelledBy="quick-note-title" onClose={() => setRecording(null)} className="quick-note-modal">
          <QuickNoteForm
            studentId={recording.id}
            studentName={recording.name}
            studentLabel={studentLabel(recording)}
            titleId="quick-note-title"
            onSaved={() => recordSaved(recording)}
            onCancel={() => setRecording(null)}
          />
        </Modal>
      )}
    </section>
  )
}

// 표 위 관심군 한 줄 (홈에서 옮겨 옴 — 결정 60, 전엔 F4-3 홈의 risk-counts): 표 첫 페이지에서 안 보이는 관심군만 — 진행 중 케이스가 없어 위험도순 표의 뒤로 밀린
// 자살위험 · 우선관리군 학생 수(담당 전체, 페이지와 상관없이). 글자만(누르지 않는다) — 숫자는 놓칠 학생을 막는 것만. 0인 이름은 빼고, 둘 다 0이면 줄도 없다.
// 담당 없는 관심군은 '담당 없음' 버튼이 이미 센다. 찾는 중 · '담당 없음' 보기에선 표가 달라지니 숨긴다
function RiskLine({ students }: { students: StudentListItem[] }) {
  const outside = students.filter((one) => one.latest_case === null || one.latest_case.status === "closed") // 진행 중(open · monitoring) 케이스가 없는 학생
  const suicide = outside.filter((one) => one.suicide_risk).length
  const priority = outside.filter((one) => !one.suicide_risk && one.concern_group === "priority").length // 자살위험이면 그쪽에만 센다(한 학생을 두 번 세지 않게)
  if (suicide === 0 && priority === 0) {
    return null
  }
  return (
    <p className="risk-counts">
      <span>
        진행 중 케이스 없는{" "}
        {suicide > 0 && <>자살위험 <b data-count="outside-suicide">{suicide}</b></>}
        {suicide > 0 && priority > 0 && " · "}
        {priority > 0 && <>우선관리군 <b data-count="outside-priority">{priority}</b></>}
      </span>
    </p>
  )
}

export default StudentsPage
