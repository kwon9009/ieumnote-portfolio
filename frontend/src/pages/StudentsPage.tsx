import { useEffect, useRef, useState } from "react"
import { Link, useSearchParams } from "react-router"

import { ApiError, getRoster, getStudents } from "../api"
import Pager from "../components/Pager"
import StudentTable from "../components/StudentTable"
import { seatOf, studentLabel, studentMatches, todayISO } from "../format"
import { pageCount, pageParam, pageSlice } from "../paging"
import type { RosterItem, StudentListItem } from "../types"

const MINE_PAGE = 20 // 담당 학생 표 한 쪽
const OTHERS_PAGE = 10 // 표 아래 목록(담당 없는 학생 · 찾은 다른 선생님 학생) 한 쪽

// 학생 목록 화면: 내 담당 학생을 위험도순으로(홈의 표와 같은 칸, 4-4) + 담당 없는 학생 + 전교생 찾기 + 학생 등록 (4-9-c)
// 담당 학생 = 내가 접수 · 검사 · 일정을 시작한 학생(결정 17). 담당 없는 학생(등록만 한 학생)은 표 아래에 늘 보인다 —
// 열어서 접수하거나 검사를 시작하면 내 학생이 된다. 다른 선생님의 학생은 찾을 때만, 이름만 보인다(열리지 않는다). (사용자 피드백 2026-10-26)
// 전교생 규모(F4-2, 사용자 피드백 2026-10-28): 학년 칩 · 반 고르기로 거르고, 표는 20명 · 아래 목록은 10명씩 쪽으로.
// 학년 · 반 · 쪽은 주소에(?grade=2&class=3&page=2) — 학생을 열었다가 '뒤로' 오면 보던 자리로. 찾기 글자는 주소에 두지 않는다(치는 동안 주소를 바꾸면 입력이 끊긴다).
// 그래서 찾는 동안의 쪽과 아래 목록의 쪽은 화면 안에만 둔다 — 돌아오면 찾기 칸이 비니 그 쪽도 뜻이 없다
function StudentsPage() {
  const [students, setStudents] = useState<StudentListItem[] | null>(null) // 내 담당. null = 아직 불러오는 중
  const [roster, setRoster] = useState<RosterItem[] | null>([]) // 올해 전교생 — 담당과 무관, 점수 없음. null = 못 불러옴(담당 표는 그대로 보인다)
  const [error, setError] = useState("") // 실패 이유 (없으면 빈 글자)
  const [query, setQuery] = useState("") // 이름 · 학년-반 찾기 칸
  const [searchParams, setSearchParams] = useSearchParams()
  const [localPages, setLocalPages] = useState({ key: "", mine: 0, others: 0 }) // 찾는 동안의 표 쪽 · 아래 목록의 쪽. key = 그때의 거르는 조건 — 조건이 바뀌면 첫 쪽으로 본다
  const tableTop = useRef<HTMLDivElement>(null)
  const othersTop = useRef<HTMLDivElement>(null)

  // 화면이 처음 그려진 뒤 한 번: 내 담당과 전교생 명단을 같이 묻는다
  useEffect(() => {
    async function load() {
      try {
        const [mine, everyone] = await Promise.all([getStudents(), getRoster().catch(() => null)]) // 전교생은 못 받아도 담당 표는 보인다
        setStudents(mine)
        setRoster(everyone)
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다.")
      }
    }
    load()
  }, [])

  if (error) {
    return <p className="form-error">{error}</p>
  }
  if (students === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const everyone = roster ?? []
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

  const wanted = query.trim()
  const filtering = wanted !== "" || seat !== ""
  const shown = (one: StudentListItem | RosterItem) => studentMatches(one, seat) && studentMatches(one, wanted)
  const matches = students.filter(shown)
  const mineIds = new Set(students.map((one) => one.id))
  // 표 아래 목록: 담당 없는 학생은 늘(등록한 학생이 바로 보이게), 다른 선생님의 학생은 찾을 때만
  const others = everyone.filter((one) => !mineIds.has(one.id) && shown(one) && (wanted !== "" || one.counselor_name === null))
  const filterKey = `${seat}|${wanted}`
  const local = localPages.key === filterKey ? localPages : { key: filterKey, mine: 0, others: 0 }
  const mineCount = pageCount(matches.length, MINE_PAGE)
  // 표의 쪽: 찾는 글자가 없으면 주소의 ?page=, 찾는 중이면 화면 안의 쪽. 쪽이 없어졌으면(줄이 줄어서 · 주소의 큰 수) 마지막 쪽
  const page = Math.min(wanted === "" ? pageParam(searchParams.get("page")) : local.mine, mineCount - 1)
  const othersCount = pageCount(others.length, OTHERS_PAGE)
  const othersNow = Math.min(local.others, othersCount - 1)
  const seatLabel = grade === null ? "" : classNo === null ? `${grade}학년` : `${grade}학년 ${classNo}반`

  // 학년 · 반 · 쪽을 주소에 (replace — 고를 때마다 '뒤로'가 멈추지 않게). 쪽을 주지 않으면 첫 쪽 — 학년 · 반을 바꾸면 두 목록 모두 첫 쪽부터(아래 목록은 조건이 바뀌어 저절로)
  function setView(nextGrade: number | null, nextClass: number | null, nextPage = 0) {
    const params: Record<string, string> = {}
    if (nextGrade !== null) {
      params.grade = String(nextGrade)
      if (nextClass !== null) {
        params.class = String(nextClass)
      }
    }
    if (nextPage > 0) {
      params.page = String(nextPage + 1)
    }
    setSearchParams(params, { replace: true })
  }

  return (
    <section className="students">
      <div className="students-head">
        <h2>학생 목록</h2>
        <span className="muted">담당 학생 {students.length}명 · 위험도순{roster !== null && ` · 전교생 ${roster.length}명`}</span>
        <Link className="students-register" to="/students/new">학생 등록</Link>
        {(students.length > 0 || everyone.length > 0) && (
          <input
            type="search"
            className="student-search"
            placeholder="이름 · 학년-반으로 찾기"
            aria-label="이름 · 학년-반으로 찾기"
            value={query}
            onChange={(e) => setQuery(e.target.value)} // 찾는 글자가 바뀌면 두 목록 모두 첫 쪽부터(조건이 바뀌어 저절로). 주소의 쪽은 그대로 — 찾기를 비우면 보던 쪽으로
          />
        )}
      </div>
      {grades.length > 0 && (
        // 학년 칩 + 반 고르기 (F4-2) — 반은 학년마다 스무 개 남짓이라 칩 대신 고르기 칸
        <div className="seat-filter" role="group" aria-label="학년 · 반">
          <button type="button" className="seat-chip" aria-pressed={grade === null} onClick={() => setView(null, null)}>전체</button>
          {grades.map((one) => (
            <button type="button" key={one} className="seat-chip" aria-pressed={grade === one} onClick={() => setView(one, null)}>{one}학년</button>
          ))}
          {grade !== null && (
            <select className="seat-class" aria-label="반" value={classNo ?? ""} onChange={(e) => setView(grade, e.target.value === "" ? null : Number(e.target.value))}>
              <option value="">전체 반</option>
              {classes.map((one) => <option key={one} value={one}>{one}반</option>)}
            </select>
          )}
          {filtering && <span className="muted seat-found">담당 {matches.length}명{others.length > 0 && ` · 그 밖에 ${others.length}명`}</span>}
        </div>
      )}
      {roster === null && <p className="form-error">전교생 명단을 불러오지 못했습니다.</p>}
      {students.length === 0 && !filtering && (
        <p className="muted">담당 학생이 없습니다. {others.length > 0 ? "아래 학생을 열어 접수하면 담당이 됩니다." : "학생 등록으로 명단을 넣어 주세요."}</p>
      )}
      {filtering && matches.length === 0 && others.length === 0 ? (
        // 학년 · 반을 고른 채 찾았으면 어디서 찾았는지 — 다른 학년 학생을 '없는 학생'으로 읽지 않게, 한 번에 전체에서 다시 찾는 길과 함께
        <p className="muted">
          {seat === "" ? "찾는 학생이 없습니다." : `${seatLabel}에서 찾는 학생이 없습니다.`}
          {seat !== "" && wanted !== "" && <> <button type="button" className="link-button" onClick={() => setView(null, null)}>전체 학년에서 찾기</button></>}
        </p>
      ) : (
        <>
          {matches.length > 0 && (
            // tabIndex -1 : 긴 표의 아래에서 쪽을 넘기면 표 머리로 올리면서 초점도 여기로(Pager의 top) — 초점이 화면 밖 쪽 번호에 남지 않게
            <div className="students-mine" ref={tableTop} tabIndex={-1}>
              <StudentTable rows={pageSlice(matches, page, MINE_PAGE)} today={todayISO()} />
              <Pager
                page={page}
                count={mineCount}
                onPage={(next) => (wanted === "" ? setView(grade, classNo, next) : setLocalPages({ ...local, mine: next }))}
                label="담당 학생 쪽"
                top={tableTop}
              />
            </div>
          )}
          {others.length > 0 && (
            <div className="roster" ref={othersTop} tabIndex={-1}>
              <ul className="roster-list">
                {pageSlice(others, othersNow, OTHERS_PAGE).map((one) => (
                  <li key={one.id}>
                    {one.counselor_name === null
                      ? <><Link to={`/students/${one.id}`}>{studentLabel(one)}</Link><span className="muted"> · 담당 없음</span></> // 열어서 접수 · 검사를 시작하면 내 학생
                      : <><span className="roster-other">{studentLabel(one)}</span><span className="muted"> · {one.counselor_name} 선생님</span></>}
                  </li>
                ))}
              </ul>
              <Pager page={othersNow} count={othersCount} onPage={(next) => setLocalPages({ ...local, others: next })} label={wanted === "" ? "담당 없는 학생 쪽" : "그 밖의 학생 쪽"} top={othersTop} />
            </div>
          )}
        </>
      )}
    </section>
  )
}

export default StudentsPage
