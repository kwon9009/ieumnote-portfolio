import { type ReactNode, useEffect, useRef, useState } from "react"
import { Link, useSearchParams } from "react-router"

import { ApiError, getStudents } from "../api"
import Modal from "../components/Modal"
import Pager from "../components/Pager"
import LogForm from "../components/LogForm"
import StudentTable, { type StudentTableRow } from "../components/StudentTable"
import { seatOf, studentLabel, studentMatches, todayISO } from "../format"
import { isPast } from "../labels"
import { pageCount, pageParam, pageSlice } from "../paging"
import { useToast } from "../toast"
import type { StudentListItem } from "../types"

const PAGE = 20 // 한 페이지의 줄 수

// open: 종결하지 않은 학생(케이스가 없는 학생 포함), closed: 최근 케이스를 종결한 학생, past: 재학이 아닌 학생
type Tab = "open" | "closed" | "all" | "past"
const TABS: Tab[] = ["open", "closed", "all", "past"]
const TAB_LABEL: Record<Tab, string> = {
  open: "진행중",
  closed: "종결",
  all: "전체",
  past: "지난 학생",
}

function tabOf(value: string | null): Tab {
  return value === "closed" || value === "all" || value === "past" ? value : "open"
}

function isClosed(one: StudentListItem): boolean {
  return one.latest_case !== null && one.latest_case.status === "closed"
}

// 전출했어도 종결하지 않은 케이스가 있으면 '진행중'에 남긴다
function isCurrent(one: StudentListItem): boolean {
  return !isPast(one) || (one.latest_case !== null && one.latest_case.status !== "closed")
}

// "2-1-07"을 20107로 바꿔 정렬한다
function seatRank(code: string): number {
  const [grade, classNo, number] = seatOf(code)
  return grade * 10000 + classNo * 100 + number
}

type RecordTarget = { id: number; name: string; display_code: string }

// 내 담당 학생의 목록. 탭, 학년, 반, 페이지는 주소에 남아 돌아왔을 때 보던 자리가 유지된다
// 검색어는 주소에 넣으면 한글 입력이 끊기므로 화면에만 둔다
function StudentsPage() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // null이면 불러오는 중
  const [error, setError] = useState("")
  const [query, setQuery] = useState("")
  const [searchParams, setSearchParams] = useSearchParams()
  // 찾는 동안의 페이지. key는 그때의 조건이고, 조건이 바뀌면 첫 페이지로 본다
  const [localPage, setLocalPage] = useState({ key: "", page: 0 })
  const tableTop = useRef<HTMLDivElement>(null)
  const searchBox = useRef<HTMLInputElement>(null)
  const [recording, setRecording] = useState<RecordTarget | null>(null)
  const toast = useToast() // 저장해도 이 목록에는 줄이 생기지 않으므로 알림으로 알린다
  const [reloadCount, setReloadCount] = useState(0) // 저장할 때마다 1씩 늘려 다시 받는다

  useEffect(() => {
    let stale = false
    getStudents()
      .then((rows) => {
        if (!stale) setStudents(rows)
      })
      .catch((err) => {
        if (!stale) setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      })
    return () => {
      stale = true
    }
  }, [reloadCount])

  function recordSaved(target: RecordTarget) {
    setRecording(null)
    toast(`${studentLabel(target)} 빠른 상담일지를 저장했습니다.`)
    setReloadCount((count) => count + 1)
  }

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const tab = tabOf(searchParams.get("tab"))
  const current = students.filter(isCurrent)
  const past = students.filter(isPast)
  const tabCounts: Record<Tab, number> = {
    open: current.filter((one) => !isClosed(one)).length,
    closed: current.filter(isClosed).length,
    all: current.length,
    past: past.length,
  }
  // 재학이 아닌 학생이 없으면 그 탭을 숨긴다
  const shownTabs = TABS.filter((one) => one !== "past" || past.length > 0 || tab === "past")
  // 고른 학년도에 다닌 학생만 남기고 학번도 그해의 것으로 바꾼다
  const years = [
    ...new Set(students.flatMap((one) => one.enrollments.map((line) => line.school_year))),
  ].sort((a, b) => b - a)
  // 없는 학년도면 고르지 않은 것으로 본다
  const year =
    years.length > 1 && years.includes(Number(searchParams.get("year")))
      ? Number(searchParams.get("year"))
      : null
  const inYear: StudentTableRow[] =
    year === null
      ? []
      : students
          .flatMap((one) => {
            const line = one.enrollments.find((each) => each.school_year === year)
            return line === undefined
              ? []
              : [
                  {
                    ...one,
                    school_year: line.school_year,
                    display_code: line.display_code,
                    year_status: line.status,
                  },
                ]
          })
          .sort((a, b) => seatRank(a.display_code) - seatRank(b.display_code))
  const scope: StudentTableRow[] = year !== null ? inYear : tab === "past" ? past : current
  const inTab = (one: StudentListItem) =>
    year !== null || tab === "past" || tab === "all" || (tab === "closed") === isClosed(one)

  // 고른 탭에 있는 학년과 반만 고를 수 있다
  const classesOf = new Map<number, Set<number>>()
  for (const one of scope) {
    const [grade, classNo] = seatOf(one.display_code)
    classesOf.set(grade, (classesOf.get(grade) ?? new Set<number>()).add(classNo))
  }
  const grades = [...classesOf.keys()].sort((a, b) => a - b)
  // 없는 학년이면 전체
  const grade = classesOf.has(Number(searchParams.get("grade")))
    ? Number(searchParams.get("grade"))
    : null
  const classes = grade === null ? [] : [...(classesOf.get(grade) ?? [])].sort((a, b) => a - b)
  const classNo = classes.includes(Number(searchParams.get("class")))
    ? Number(searchParams.get("class"))
    : null
  const seat = grade === null ? "" : classNo === null ? String(grade) : `${grade}-${classNo}`
  const seatLabel =
    grade === null ? "" : classNo === null ? `${grade}학년` : `${grade}학년 ${classNo}반`

  const wanted = query.trim()
  const searching = wanted !== ""
  const matches = scope.filter(
    (one) => inTab(one) && studentMatches(one, seat) && studentMatches(one, wanted),
  )
  // 찾는 학생이 '지난 학생' 탭에만 있는지
  const foundInPast =
    searching &&
    year === null &&
    tab !== "past" &&
    past.some((one) => !isCurrent(one) && studentMatches(one, wanted))
  // 찾는 학생이 고른 학년도에만 없는지
  const foundElsewhere =
    searching &&
    year !== null &&
    matches.length === 0 &&
    students.some((one) => studentMatches(one, wanted))
  const filterKey = `${year ?? ""}|${tab}|${seat}|${wanted}`
  const local = localPage.key === filterKey ? localPage : { key: filterKey, page: 0 }
  const count = pageCount(matches.length, PAGE)
  // 줄이 줄어 페이지가 없어졌으면 마지막 페이지로
  const page = Math.min(searching ? local.page : pageParam(searchParams.get("page")), count - 1)

  // 고를 때마다 방문 기록이 쌓이지 않도록 replace로 바꾼다. 조건이 바뀌면 첫 페이지로
  function setView(next: {
    tab?: Tab
    year?: number | null
    grade?: number | null
    classNo?: number | null
    page?: number
  }) {
    const params: Record<string, string> = {}
    const nextYear = next.year === undefined ? year : next.year
    if (nextYear !== null) {
      params.year = String(nextYear)
    }
    const nextTab = next.tab ?? tab
    const nextGrade = next.grade === undefined ? grade : next.grade
    const nextClass =
      next.grade === undefined
        ? next.classNo === undefined
          ? classNo
          : next.classNo
        : (next.classNo ?? null)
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

  // 목록이 비었을 때의 문구. 다른 조건에서 찾을 수 있으면 그 버튼도 보여 준다
  let empty: ReactNode = null
  if (students.length === 0) {
    empty = "등록한 학생이 없습니다. '학생 등록'으로 시작하세요."
  } else if (matches.length === 0) {
    if (searching) {
      empty =
        seat === "" && !foundInPast && !foundElsewhere ? (
          "찾는 학생이 없습니다."
        ) : (
          <>
            {seat === "" ? "찾는 학생이 없습니다." : `${seatLabel}에서 찾는 학생이 없습니다.`}{" "}
            {/* 버튼이 사라지므로 초점을 찾기 칸으로 옮긴다 */}
            {seat !== "" && (
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setView({ grade: null })
                  searchBox.current?.focus()
                }}
              >
                전체 학년에서 검색
              </button>
            )}
            {seat !== "" && (foundInPast || foundElsewhere) && " "}
            {foundInPast && (
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setView({ tab: "past", grade: null })
                  searchBox.current?.focus()
                }}
              >
                지난 학생에서 검색
              </button>
            )}
            {/* '종결' 탭이면 찾던 학생이 또 보이지 않을 수 있어 '전체' 탭으로 옮긴다 */}
            {foundElsewhere && (
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setView({ year: null, grade: null, tab: "all" })
                  searchBox.current?.focus()
                }}
              >
                전체 학년도에서 검색
              </button>
            )}
          </>
        )
    } else if (year !== null) {
      empty =
        seat === "" ? `${year}학년도에 다닌 학생이 없습니다.` : `${seatLabel}에 학생이 없습니다.`
    } else if (tab === "closed") {
      empty = seat === "" ? "종결한 학생이 없습니다." : `${seatLabel}에 종결한 학생이 없습니다.`
    } else if (tab === "past") {
      empty = seat === "" ? "지난 학생이 없습니다." : `${seatLabel}에 지난 학생이 없습니다.`
    } else if (seat === "") {
      empty = tab === "open" ? "진행중인 학생이 없습니다." : "재학 중인 학생이 없습니다."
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
          onChange={(e) => setQuery(e.target.value)}
        />
        {years.length > 1 && (
          <select
            className="student-year"
            aria-label="학년도"
            value={year ?? ""}
            onChange={(e) =>
              setView({ year: e.target.value === "" ? null : Number(e.target.value), grade: null })
            }
          >
            <option value="">전체 학년도</option>
            {years.map((one) => (
              <option key={one} value={one}>
                {one}학년도
              </option>
            ))}
          </select>
        )}
        <Link className="fill-button students-register" to="/students/new">
          학생 등록
        </Link>
      </div>
      {year === null && (
        <div className="students-tabs" role="group" aria-label="진행 상태">
          {shownTabs.map((one) => (
            <button
              type="button"
              key={one}
              className="chip tab-chip"
              aria-pressed={tab === one}
              onClick={() => setView({ tab: one })}
            >
              {TAB_LABEL[one]} ({tabCounts[one]}명)
            </button>
          ))}
        </div>
      )}
      {!searching && year === null && tab !== "past" && (
        <RiskLine students={students.filter((one) => !isPast(one))} />
      )}
      {grades.length > 0 && (
        <div className="seat-filter">
          <div className="seat-group" role="group" aria-label="학년과 반">
            <button
              type="button"
              className="chip seat-chip"
              aria-pressed={grade === null}
              onClick={() => setView({ grade: null })}
            >
              전체
            </button>
            {grades.map((one) => (
              <button
                type="button"
                key={one}
                className="chip seat-chip"
                aria-pressed={grade === one}
                onClick={() => setView({ grade: one })}
              >
                {one}학년
              </button>
            ))}
            {grade !== null && (
              <select
                className="seat-class"
                aria-label="반"
                value={classNo ?? ""}
                onChange={(e) =>
                  setView({ grade, classNo: e.target.value === "" ? null : Number(e.target.value) })
                }
              >
                <option value="">전체 반</option>
                {classes.map((one) => (
                  <option key={one} value={one}>
                    {one}반
                  </option>
                ))}
              </select>
            )}
          </div>
          {(searching || seat !== "" || year !== null) && (
            <span className="muted seat-found">{matches.length}명</span>
          )}
        </div>
      )}
      {empty !== null && <p className="muted">{empty}</p>}
      {matches.length > 0 && (
        <div className="students-mine" ref={tableTop} tabIndex={-1}>
          {/* 이름표에는 고른 학년도가 아니라 지금의 학번을 쓴다 */}
          <StudentTable
            rows={pageSlice(matches, page, PAGE)}
            today={todayISO()}
            onRecord={(row) => {
              const one = students.find((each) => each.id === row.id) ?? row
              setRecording({ id: one.id, name: one.name, display_code: one.display_code })
            }}
          />
          <Pager
            page={page}
            count={count}
            onPage={(next) =>
              searching ? setLocalPage({ key: filterKey, page: next }) : setView({ page: next })
            }
            label="학생 쪽"
            top={tableTop}
          />
        </div>
      )}
      {recording && (
        <Modal
          labelledBy="quick-note-title"
          onClose={() => setRecording(null)}
          className="quick-note-modal"
        >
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

// 진행 중인 케이스가 없어 표의 뒤로 밀린 관심군 학생의 수. 둘 다 0이면 보이지 않는다
function RiskLine({ students }: { students: StudentListItem[] }) {
  // 진행 중인 케이스가 없는 학생
  const outside = students.filter(
    (one) => one.latest_case === null || one.latest_case.status === "closed",
  )
  const suicide = outside.filter((one) => one.suicide_risk).length
  // 자살위험 학생은 우선관리군에서 다시 세지 않는다
  const priority = outside.filter(
    (one) => !one.suicide_risk && one.concern_group === "priority",
  ).length
  if (suicide === 0 && priority === 0) {
    return null
  }
  return (
    <p className="risk-counts">
      <span>
        상담 진행 중이 아닌{" "}
        {suicide > 0 && (
          <>
            자살위험 <b data-count="outside-suicide">{suicide}</b>
          </>
        )}
        {suicide > 0 && priority > 0 && ", "}
        {priority > 0 && (
          <>
            우선관리군 <b data-count="outside-priority">{priority}</b>
          </>
        )}
      </span>
    </p>
  )
}

export default StudentsPage
