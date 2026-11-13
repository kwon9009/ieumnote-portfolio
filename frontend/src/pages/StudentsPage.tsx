import { type ReactNode, useEffect, useRef, useState } from "react"
import { Link, useSearchParams } from "react-router"

import { ApiError, getStudents } from "../api"
import Modal from "../components/Modal"
import Pager from "../components/Pager"
import LogForm from "../components/LogForm"
import StudentTable from "../components/StudentTable"
import { seatOf, studentLabel, studentMatches, todayISO } from "../format"
import { pageCount, pageParam, pageSlice } from "../paging"
import type { StudentListItem } from "../types"

const PAGE = 20 // 표 한 쪽

// 진행 상태 탭 (F18-g, 다른 상담 도구처럼): 진행중 = 종결하지 않은 학생 전부(진행 중 케이스, 아직 케이스가 없는 학생), 종결 = 가장 최근 케이스를 종결한 학생, 전체
type Tab = "open" | "closed" | "all"
const TABS: Tab[] = ["open", "closed", "all"]
const TAB_LABEL: Record<Tab, string> = { open: "진행중", closed: "종결", all: "전체" }

function tabOf(value: string | null): Tab {
  return value === "closed" || value === "all" ? value : "open"
}

function isClosed(one: StudentListItem): boolean {
  return one.latest_case !== null && one.latest_case.status === "closed"
}

type RecordTarget = { id: number; name: string; display_code: string } // '빠른 상담일지' 창을 연 학생

// 학생 목록 화면 (4-4 → F18-g, 결정 93): 내가 등록했거나 일을 시작한 학생만, 다른 상담 도구의 내담자 목록처럼 — 진행 상태 탭(진행중 · 종결 · 전체), 한 표(이름 · 학년도 · 학반번호 · 성별 ·
// 정서행동특성검사 · 자살위험 · 마지막 상담일 · 다음 일정, 위험도순은 서버가 정한다), 학생 등록. 담당 없는 학생(명단에만 있는 학생)은 여기에 없다 — 등록해야 보인다.
// 탭 · 학년 · 반 · 쪽은 주소에(?tab=closed&grade=2&class=3&page=2) — 학생을 열었다가 돌아오면 보던 자리로. 찾기 글자는 주소에 두지 않는다(치는 동안 주소를 바꾸면 입력이 끊긴다) — 찾는 동안의 쪽은 화면 안에만.
// 빠른 상담일지 (F9-a2-①b, 결정 53): 진행 중 케이스가 없는 줄의 '빠른 상담일지' → 작은 창 — 케이스를 열지 않고 적는다. 저장하면 목록을 다시 받는다 · 알림 한 줄
function StudentsPage() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // 내 학생 전부. null = 아직 불러오는 중
  const [error, setError] = useState("") // 실패 이유 (없으면 빈 글자)
  const [query, setQuery] = useState("") // 이름 · 학년-반 찾기 칸
  const [searchParams, setSearchParams] = useSearchParams()
  const [localPage, setLocalPage] = useState({ key: "", page: 0 }) // 찾는 동안의 쪽. key = 그때의 거르는 조건 — 조건이 바뀌면 첫 쪽으로 본다
  const tableTop = useRef<HTMLDivElement>(null)
  const searchBox = useRef<HTMLInputElement>(null)
  const [recording, setRecording] = useState<RecordTarget | null>(null) // '빠른 상담일지' 창을 연 학생
  const [saved, setSaved] = useState("") // 방금 저장한 빠른 상담일지의 알림 문구
  const [reloadCount, setReloadCount] = useState(0) // 저장할 때마다 1씩 — 목록을 다시 받는다
  const savedLine = useRef<HTMLParagraphElement>(null)

  useEffect(() => {
    let stale = false
    getStudents()
      .then((rows) => { if (!stale) setStudents(rows) })
      .catch((err) => { if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.") })
    return () => {
      stale = true
    }
  }, [reloadCount])

  // 빠른 상담일지를 저장한 뒤: 창을 닫고 목록을 다시 받는다. 초점은 알림 문구로(연 자리의 버튼이 사라질 수 있다)
  function recordSaved(target: RecordTarget) {
    setRecording(null)
    setSaved(`${studentLabel(target)} 빠른 상담일지 저장`)
    setReloadCount((count) => count + 1)
  }
  useEffect(() => {
    if (saved) {
      savedLine.current?.focus()
    }
  }, [saved])

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const tab = tabOf(searchParams.get("tab"))
  const tabCounts: Record<Tab, number> = { open: students.filter((one) => !isClosed(one)).length, closed: students.filter(isClosed).length, all: students.length }
  const inTab = (one: StudentListItem) => tab === "all" || (tab === "closed") === isClosed(one)

  // 학년 칩 · 반 고르기에 놓을 자리: 내 학생에 있는 학년 · 반만
  const classesOf = new Map<number, Set<number>>()
  for (const one of students) {
    const [grade, classNo] = seatOf(one.display_code)
    classesOf.set(grade, (classesOf.get(grade) ?? new Set<number>()).add(classNo))
  }
  const grades = [...classesOf.keys()].sort((a, b) => a - b)
  const grade = classesOf.has(Number(searchParams.get("grade"))) ? Number(searchParams.get("grade")) : null // 없는 학년이면 전체
  const classes = grade === null ? [] : [...(classesOf.get(grade) ?? [])].sort((a, b) => a - b)
  const classNo = classes.includes(Number(searchParams.get("class"))) ? Number(searchParams.get("class")) : null
  const seat = grade === null ? "" : classNo === null ? String(grade) : `${grade}-${classNo}` // 찾기 칸과 같은 규칙('2' · '2-3')으로 거른다
  const seatLabel = grade === null ? "" : classNo === null ? `${grade}학년` : `${grade}학년 ${classNo}반`

  const wanted = query.trim()
  const searching = wanted !== ""
  const matches = students.filter((one) => inTab(one) && studentMatches(one, seat) && studentMatches(one, wanted))
  const filterKey = `${tab}|${seat}|${wanted}`
  const local = localPage.key === filterKey ? localPage : { key: filterKey, page: 0 }
  const count = pageCount(matches.length, PAGE)
  // 쪽: 찾는 중이면 화면 안의 쪽, 아니면 주소의 ?page=. 쪽이 없어졌으면(줄이 줄어서 · 주소의 큰 수) 마지막 쪽
  const page = Math.min(searching ? local.page : pageParam(searchParams.get("page")), count - 1)

  // 탭 · 학년 · 반 · 쪽을 주소에 (replace — 고를 때마다 '뒤로'가 멈추지 않게). 쪽을 주지 않으면 첫 쪽 — 조건을 바꾸면 목록은 첫 쪽부터
  function setView(next: { tab?: Tab; grade?: number | null; classNo?: number | null; page?: number }) {
    const params: Record<string, string> = {}
    const nextTab = next.tab ?? tab
    const nextGrade = next.grade === undefined ? grade : next.grade
    const nextClass = next.grade === undefined ? (next.classNo === undefined ? classNo : next.classNo) : (next.classNo ?? null)
    if (nextTab !== "open") {
      params.tab = nextTab
    }
    if (nextGrade !== null) {
      params.grade = String(nextGrade)
      if (nextClass !== null) {
        params.class = String(nextClass)
      }
    }
    if ((next.page ?? 0) > 0) {
      params.page = String((next.page ?? 0) + 1)
    }
    setSearchParams(params, { replace: true })
  }

  // 비었을 때 한 줄 — 무엇이 어디에 없는지. 학년 · 반을 고른 채 찾았으면 전체에서 다시 찾는 길과 함께(다른 학년 학생을 '없는 학생'으로 읽지 않게)
  let empty: ReactNode = null
  if (students.length === 0) {
    empty = "등록한 학생이 없습니다. '학생 등록'으로 시작하세요."
  } else if (matches.length === 0) {
    if (searching) {
      empty = seat === ""
        ? "찾는 학생이 없습니다."
        : <>
            {seatLabel}에서 찾는 학생이 없습니다.{" "}
            {/* 누르면 이 단추가 사라지므로 초점은 찾기 칸으로 — 이어서 고쳐 칠 수 있게 */}
            <button type="button" className="link-button" onClick={() => { setView({ grade: null }); searchBox.current?.focus() }}>전체 학년에서 검색</button>
          </>
    } else if (tab === "closed") {
      empty = seat === "" ? "종결한 학생이 없습니다." : `${seatLabel}에 종결한 학생이 없습니다.`
    } else {
      empty = `${seatLabel}에 학생이 없습니다.`
    }
  }

  return (
    <section className="students">
      <div className="students-head">
        <h2>학생 목록</h2>
        <input
          ref={searchBox}
          type="search"
          className="student-search"
          placeholder="이름 또는 학년-반 검색"
          aria-label="이름 또는 학년-반 검색"
          value={query}
          onChange={(e) => setQuery(e.target.value)} // 찾는 글자가 바뀌면 첫 쪽부터(조건이 바뀌어 저절로). 주소의 쪽은 그대로 — 찾기를 비우면 보던 쪽으로
        />
        {/* 주된 버튼은 제목 줄의 오른쪽 끝 (F22-e): 제목은 왼쪽, 그 화면의 동작은 오른쪽에 둔다 */}
        <Link className="fill-button students-register" to="/students/new">학생 등록</Link>
      </div>
      {saved && <p className="students-saved" role="status" tabIndex={-1} ref={savedLine}>{saved}</p>}
      {/* 진행 상태 탭 — 수와 함께. 고른 탭은 눌린 칩 */}
      <div className="students-tabs" role="group" aria-label="진행 상태">
        {TABS.map((one) => (
          <button type="button" key={one} className="chip tab-chip" aria-pressed={tab === one} onClick={() => setView({ tab: one })}>
            {TAB_LABEL[one]} ({tabCounts[one]}명)
          </button>
        ))}
      </div>
      {!searching && <RiskLine students={students} />}
      {grades.length > 0 && (
        <div className="seat-filter">
          {/* 학년 칩 + 반 고르기 (F4-2) — 반은 학년마다 스무 개 남짓이라 칩 대신 고르기 칸 */}
          <div className="seat-group" role="group" aria-label="학년과 반">
            <button type="button" className="chip seat-chip" aria-pressed={grade === null} onClick={() => setView({ grade: null })}>전체</button>
            {grades.map((one) => (
              <button type="button" key={one} className="chip seat-chip" aria-pressed={grade === one} onClick={() => setView({ grade: one })}>{one}학년</button>
            ))}
            {grade !== null && (
              <select className="seat-class" aria-label="반" value={classNo ?? ""} onChange={(e) => setView({ grade, classNo: e.target.value === "" ? null : Number(e.target.value) })}>
                <option value="">전체 반</option>
                {classes.map((one) => <option key={one} value={one}>{one}반</option>)}
              </select>
            )}
          </div>
          {(searching || seat !== "") && <span className="muted seat-found">{matches.length}명</span>}
        </div>
      )}
      {empty !== null && <p className="muted">{empty}</p>}
      {matches.length > 0 && (
        // tabIndex -1 : 긴 표의 아래에서 쪽을 넘기면 표 머리로 올리면서 초점도 여기로(Pager의 top) — 초점이 화면 밖 쪽 번호에 남지 않게
        <div className="students-mine" ref={tableTop} tabIndex={-1}>
          <StudentTable rows={pageSlice(matches, page, PAGE)} today={todayISO()} onRecord={(row) => setRecording({ id: row.id, name: row.name, display_code: row.display_code })} />
          <Pager
            page={page}
            count={count}
            onPage={(next) => (searching ? setLocalPage({ key: filterKey, page: next }) : setView({ page: next }))}
            label="학생 쪽"
            top={tableTop}
          />
        </div>
      )}
      {recording && (
        <Modal labelledBy="quick-note-title" onClose={() => setRecording(null)} className="quick-note-modal">
          <LogForm
            fixedStudent={recording}
            quick
            titleId="quick-note-title"
            onSaved={() => recordSaved(recording)}
            onCancel={() => setRecording(null)}
          />
        </Modal>
      )}
    </section>
  )
}

// 표 위 관심군 한 줄 (결정 60, 전엔 F4-3 홈의 risk-counts): 진행 중 케이스가 없어 위험도순 표의 뒤로 밀린 자살위험 · 우선관리군 학생 수(내 학생 전체, 탭 · 쪽과 상관없이).
// 글자만(누르지 않는다) — 숫자는 놓칠 학생을 막는 것만. 0인 이름은 빼고, 둘 다 0이면 줄도 없다. 찾는 중엔 표가 달라지니 숨긴다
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
        상담 진행 중이 아닌{" "}
        {suicide > 0 && <>자살위험 <b data-count="outside-suicide">{suicide}</b></>}
        {suicide > 0 && priority > 0 && ", "}
        {priority > 0 && <>우선관리군 <b data-count="outside-priority">{priority}</b></>}
      </span>
    </p>
  )
}

export default StudentsPage
