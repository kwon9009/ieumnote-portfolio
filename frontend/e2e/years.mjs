// 학년도 고르기와 학적 이력 (F25-o, 결정 155): 학생 목록에서 학년도를 골라 그해의 자리로 찾는 것과, 학생 정보 창의 학년도 칸과 학적 이력 표를 본다. 기준에 못 미치면 종료 코드 1.
// 피드백(2026-12-04) 7번(학생 연도별 검색)과 13번(학생 승급 및 이관 관리).
//  1. 학생 목록의 학년도 고르기: 고를 것이 서버의 학적 줄에 있는 학년도이고, 제목 줄에서 찾기 칸과 '학생 등록' 사이에 같은 높이로 한 줄에 있다(PC 1280, 태블릿 820 손가락)
//  2. 학년도를 고르면 그해에 다닌 내 학생이 그해의 자리로 자리순으로 나오고(재학이 아니면 학적이 붙는다), 탭과 관심군 수의 줄이 없고, 학년 버튼이 그해의 자리로 돈다.
//     그해에 다니지 않은 학생을 찾으면 '전체 학년도에서 검색'이 나오고, 누르면 학년도가 풀리며 '전체' 탭에서 그 줄이 보인다. 고른 학년도는 주소에 남는다
//  3. 학생 정보 창: 학적 이력이 두 줄인 학생은 표(학년도, 학반번호, 학적, 관리)가 늦은 학년도부터 보이고 앞 학년도는 고를 수 없다. 한 줄인 학생은 표가 없고 지난해도 고를 수 있다.
//     칸이 구역 밖으로 나가거나 겹치지 않고, 손가락 기기에서 '삭제'가 40px 이상이다
//  4. 학년도를 다음 해로 고르면 자리를 고치라는 안내가 나오고, 새 자리로 저장하면 헤더의 자리가 바뀌며 앞 학년도의 자리가 학적 이력에 남는다. 목록은 학년도마다 그해의 자리로 보여 준다
//  5. 지금 학년도의 줄을 지우면(확인을 한 번 묻는다) 창은 그대로이고 학생이 앞 학년도의 자리로 돌아간다. 앞 학년도의 줄을 지우면 그 줄만 없어진다
// seed의 학생 하나(백다온 2-2-05)를 다음 학년도로 올렸다가 끝에 제자리로 되돌린다(도중에 멈춰도 되돌리려 해 본다). 남기는 것이 없다. 이 PC의 개발 서버에서만 돌린다.
import { spawn } from "node:child_process"
import { mkdirSync, rmSync, writeFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9384, BASE = process.env.BASE || "http://localhost:5173"
const OUT = resolve(process.env.OUT || "e2e/out")
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/years") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const MOVER = { name: "백다온", from: [2, 2, 5], to: [3, 6, 1] } // 올렸다가 되돌리는 학생: 학적 이력이 한 줄이고 진행 중 케이스가 있다
const TWO_LINES = { name: "윤새봄", now: "3-1-15", before: "2-2-14" } // seed가 지난해의 자리를 넣어 둔 학생(읽기만 한다)
const ONLY_THIS_YEAR = "정우주" // 올해의 줄만 있는 학생: 지난해를 골라 찾으면 없다
const STATUS = { enrolled: "재학", transferred: "전출", on_leave: "휴학", exempted: "면제", deferred: "유예", removed: "제적", withdrawn: "자퇴", expelled: "퇴학", graduated: "졸업" }
const PAGE = 20 // 표 한 페이지의 줄
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") { console.log("이 PC의 개발 서버에서만 돌립니다(학생의 학년도와 자리를 바꿉니다). BASE:", BASE); process.exit(1) } // heavy.mjs와 같은 규칙
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
mkdirSync(OUT, { recursive: true })
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0; const pending = new Map()
let home = null // 되돌릴 자리와 학적: { id, school_year, grade, class_no, number, status }
const asked = [] // 화면이 띄운 확인 창의 글(모두 '확인'으로 답한다)
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)})
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`) }
async function choose(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)})
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('change', { bubbles: true })) })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
async function shot(name) { await sleep(300); const s = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(`${OUT}/${name}`, Buffer.from(s.result.data, "base64")) }
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`) }
const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
const api = (method, path, body) => evaluate(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }${body ? `, body: ${JSON.stringify(JSON.stringify(body))}` : ""} }).then(async (r) => ({ status: r.status, body: await r.json().catch(() => null) }))`)
const two = (n) => String(n).padStart(2, "0")
const code = ([grade, classNo, number]) => `${grade}-${classNo}-${two(number)}`
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const rank = (seat) => { const [grade, classNo, number] = seat.split("-").map(Number); return grade * 10000 + classNo * 100 + number }
const wide = () => send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
const tablet = async (on) => { await send("Emulation.setTouchEmulationEnabled", on ? { enabled: true, maxTouchPoints: 5 } : { enabled: false })
  await send("Emulation.setDeviceMetricsOverride", on ? { width: 820, height: 1180, deviceScaleFactor: 1, mobile: false } : { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false }); await sleep(500) }

// 학생 목록 화면에서 읽는 것: 학년도 고르기의 고를 것과 고른 값, 탭의 글과 눌린 탭, 관심군 수의 줄, 학년 버튼, 찾은 수, 표의 줄(이름, 학년도, 학반번호 칸의 글), 빈 목록의 글과 버튼, 찾기 칸, 주소
const LIST = `(() => { const page = document.querySelector('.students'); if (!page) return null
  const text = (el) => el ? el.innerText.replace(/\\s+/g, ' ').trim() : null
  const pick = page.querySelector('.students-head select.student-year'), box = page.querySelector('.student-search'), tabs = [...page.querySelectorAll('.students-tabs .tab-chip')]
  return { years: pick ? [...pick.options].map((o) => o.text) : null, year: pick ? pick.value : null, tabs: tabs.length, pressed: text(tabs.find((el) => el.getAttribute('aria-pressed') === 'true')),
    risk: !!page.querySelector('.risk-counts'), grades: [...page.querySelectorAll('.seat-filter .seat-chip')].map(text), found: text(page.querySelector('.seat-found')),
    rows: [...page.querySelectorAll('.student-table tbody tr')].map((tr) => [text(tr.querySelector('.student-name a')), text(tr.children[1]), text(tr.querySelector('td.code'))]),
    empty: text(page.querySelector(':scope > p.muted')), buttons: [...page.querySelectorAll(':scope > p.muted button')].map(text),
    query: box ? box.value : null, focused: document.activeElement === box, search: location.search } })()`
// 제목 줄의 모양: 찾기 칸, 학년도 고르기, '학생 등록'이 이 순서로 한 줄에 같은 높이로 있고 줄 밖으로 나가지 않는다
const ROW = `(() => { const head = document.querySelector('.students-head'); if (!head) return null
  const search = head.querySelector('.student-search'), pick = head.querySelector('select.student-year'), add = head.querySelector('.students-register'); if (!search || !pick || !add) return null
  const frame = head.getBoundingClientRect(), [s, p, a] = [search, pick, add].map((el) => el.getBoundingClientRect())
  return { order: s.right <= p.left + 1 && p.right <= a.left + 1, heights: [s, p, a].map((r) => Math.round(r.height)), oneLine: Math.abs(s.top - p.top) <= 1 && Math.abs(p.top - a.top) <= 1,
    inside: s.left >= frame.left - 1 && a.right <= frame.right + 1, overflow: document.documentElement.scrollWidth > innerWidth + 1, coarse: matchMedia('(pointer: coarse)').matches } })()`
// 학생 정보 창에서 읽는 것: 학년도 칸의 고를 것과 값, 자리 칸의 값, 안내, 학적 이력 표의 제목 칸과 줄, '삭제'의 이름표와 가장 낮은 높이, 칸이 구역을 벗어나거나 겹치는지, 표가 구역 안에 있는지
const INFO = `(() => { const form = document.querySelector('.modal form.student-info'); if (!form) return null
  const text = (el) => el ? el.innerText.replace(/\\s+/g, ' ').trim() : null
  const value = (name) => { const el = form.querySelector('[name=' + name + ']'); return el ? el.value : null }
  const year = form.querySelector('select[name=school_year]'), section = year ? year.closest('fieldset') : null
  const boxes = [...(section ? section.querySelectorAll('.schedule-form-row > label') : [])].map((el) => el.getBoundingClientRect()), frame = section ? section.getBoundingClientRect() : null
  const outside = boxes.filter((b) => b.left < frame.left - 1 || b.right > frame.right + 1).length
  let overlap = 0; for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) { const a = boxes[i], b = boxes[j]
    if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1) overlap++ }
  const words = (el) => el ? [...el.childNodes].filter((node) => node.nodeType === 3).map((node) => node.textContent).join('').trim() : null // 이름표의 글자만(칸의 값은 빼고)
  const history = form.querySelector('.enrollment-history'), table = history ? history.querySelector('table') : null, buttons = [...(table ? table.querySelectorAll('tbody button') : [])]
  const hb = history ? history.getBoundingClientRect() : null, tb = table ? table.getBoundingClientRect() : null
  return { years: [...(year ? year.options : [])].map((o) => o.text), year: value('school_year'), yearLabel: words(year ? year.closest('label') : null), seat: [value('grade'), value('class_no'), value('number')],
    status: value('status'), note: text(form.querySelector('.seat-note')), error: text(form.querySelector('.form-error')),
    legend: text(history ? history.querySelector('legend') : null), head: [...(table ? table.querySelectorAll('thead th') : [])].map(text), lines: [...(table ? table.querySelectorAll('tbody tr') : [])].map((tr) => [...tr.children].map(text)),
    deletes: buttons.map((el) => el.getAttribute('aria-label')), lowest: buttons.length ? Math.min(...buttons.map((el) => Math.round(el.getBoundingClientRect().height))) : null,
    tableInside: table ? tb.left >= hb.left - 1 && tb.right <= hb.right + 1 : null, fields: boxes.length, outside, overlap, wide: form.scrollWidth > form.clientWidth + 1,
    coarse: matchMedia('(pointer: coarse)').matches } })()`
const HEAD = `(() => { const head = document.querySelector('.case-head'); return head ? head.querySelector('.student-seat')?.innerText.trim() ?? null : null })()`
const list = async () => { await sleep(350); return evaluate(LIST) }
const openList = async (query = "") => { await go("/students" + query); await waitFor("!!document.querySelector('.students .students-head')"); return list() }
const pickYear = async (year) => { await choose(".students-head select.student-year", year === null ? "" : String(year)); return list() }
const search = async (text) => { await fill(".students .student-search", text); return list() }
const openStudent = async (studentId) => { await go(`/students/${studentId}`); if (!(await waitFor("!!document.querySelector('.case-head .student-info-button')"))) throw new Error("학생의 화면이 안 열림") }
const openInfo = async () => { await press("document.querySelector('.case-head .student-info-button')", "학생 정보"); if (!(await waitFor("!!document.querySelector('.modal form.student-info select[name=school_year]')"))) throw new Error("학생 정보 창에 학년도 칸이 없음"); await sleep(300); return evaluate(INFO) }
const info = async () => { await sleep(300); return evaluate(INFO) }
const closeInfo = async () => { await press("[...document.querySelectorAll('.modal form.student-info .note-form-buttons .line-button')].find((el) => el.innerText.trim() === '취소')", "취소"); return waitFor("!document.querySelector('.modal')") }
const removeLine = async (year) => { await press(`document.querySelector('.modal .enrollment-history button[aria-label="${year}학년도 학적 삭제"]')`, `${year}학년도 학적 삭제`); return waitFor("!document.querySelector('.modal .enrollment-history')") }
const showHistory = () => evaluate("document.querySelector('.modal .enrollment-history')?.scrollIntoView({ block: 'center' })")
const showTop = () => evaluate("document.querySelector('.modal form.student-info h3')?.scrollIntoView({ block: 'start' })")

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") { asked.push(m.params.message); send("Page.handleJavaScriptDialog", { accept: true }) }
  })
  await send("Page.enable"); await send("Runtime.enable")
  await wide()
  await go("/login"); await waitFor("!!document.querySelector('input[type=email]')")
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await press("document.querySelector('button[type=submit]')", "로그인")
  if (!(await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')"))) throw new Error("로그인 뒤 홈이 안 열림")

  // 0. seed의 학생들. 앞 실행이 도중에 멈춰 다음 학년도에 남아 있으면 제자리로 되돌리고 시작한다
  const mine = async () => (await api("GET", "/api/students")).body
  const named = async (name) => { const one = (await mine()).find((row) => row.name === name); if (!one) throw new Error(`seed의 학생이 없음: ${name}`); return one }
  const linesOf = (one) => one.enrollments.map((line) => [line.school_year, line.display_code, line.status])
  const anchor = await named("강하루") // 이 검사가 옮기지 않는 seed의 학생: 올해 학년도의 기준
  const YEAR = anchor.school_year, LAST = YEAR - 1, NEXT = YEAR + 1
  let mover = await named(MOVER.name)
  home = { id: mover.id, school_year: YEAR, grade: MOVER.from[0], class_no: MOVER.from[1], number: MOVER.from[2], status: "enrolled" }
  const back = async () => { const { id: studentId, ...body } = home; const res = await api("PATCH", `/api/students/${studentId}`, body); if (res.status !== 200) throw new Error(`제자리로 되돌리지 못함: ${res.status} ${JSON.stringify(res.body)}`) }
  const atHome = (one) => same(linesOf(one), [[YEAR, code(MOVER.from), "enrolled"]]) && one.school_year === YEAR && one.display_code === code(MOVER.from)
  if (!atHome(mover)) { await back(); mover = await named(MOVER.name) }
  if (!atHome(mover) || mover.latest_case === null) throw new Error("seed가 달라짐: 백다온은 올해의 2-2-05에 학적 이력 한 줄로 있고 케이스가 있어야 한다(python -m app.seed를 다시 돌린다)")
  const twoLines = await named(TWO_LINES.name)
  if (!same(linesOf(twoLines), [[YEAR, TWO_LINES.now, "enrolled"], [LAST, TWO_LINES.before, "enrolled"]])) throw new Error("seed가 달라짐: 윤새봄에게 지난해의 자리(2-2-14)가 있어야 한다(python -m app.seed를 다시 돌린다)")
  const rows = await mine()
  const years = [...new Set(rows.flatMap((one) => one.enrollments.map((line) => line.school_year)))].sort((a, b) => b - a)
  const options = (ys) => ["전체 학년도", ...ys.map((year) => `${year}학년도`)]
  // 서버의 줄로 센 그해의 목록: 그해의 학적 줄이 있는 학생을 그해의 자리순으로. 화면과 같은 규칙을 여기서 따로 센다
  const inYear = (all, year) => all.flatMap((one) => { const line = one.enrollments.find((each) => each.school_year === year)
    return line ? [[one.name, String(year), line.display_code + (line.status === "enrolled" ? "" : ` ${STATUS[line.status]}`)]] : [] }).sort((a, b) => rank(a[2].split(" ")[0]) - rank(b[2].split(" ")[0]))
  const gradesOf = (lines) => ["전체", ...[...new Set(lines.map((row) => Number(row[2].split("-")[0])))].sort((a, b) => a - b).map((grade) => `${grade}학년`)]
  const last = inYear(rows, LAST)

  // 1. 학생 목록의 학년도 고르기
  const first = await openList()
  const rowWide = await evaluate(ROW)
  check("학생 목록: 학년도 고르기의 고를 것은 '전체 학년도'와 서버의 학적 줄에 있는 학년도(늦은 해부터)이고, 처음에는 고르지 않은 채 탭이 보인다",
    same(first.years, options(years)) && years.length >= 2 && years.includes(LAST) && first.year === "" && first.tabs >= 3 && first.search === "", { years: first.years, expect: options(years), year: first.year, tabs: first.tabs })
  check("제목 줄에서 찾기 칸, 학년도 고르기, '학생 등록'이 이 순서로 한 줄에 같은 높이로 있다(PC 1280)",
    rowWide !== null && rowWide.order && rowWide.oneLine && rowWide.inside && !rowWide.overflow && new Set(rowWide.heights).size === 1, rowWide)

  // 2. 지난해를 고른다
  const chosen = await pickYear(LAST)
  check("지난해를 고르면 그해에 다닌 내 학생이 그해의 자리로 자리순으로 나오고(졸업한 학생은 '졸업'이 붙는다), 탭과 관심군 수의 줄이 없으며, 고른 학년도가 주소에 남는다",
    same(chosen.rows, last.slice(0, PAGE)) && last.some((row) => same(row, ["강하루", String(LAST), "1-1-05"])) && last.some((row) => same(row, ["남지안", String(LAST), "3-1-12 졸업"]))
      && chosen.tabs === 0 && !chosen.risk && chosen.found === `${last.length}명` && same(chosen.grades, gradesOf(last)) && chosen.search === `?year=${LAST}` && chosen.year === String(LAST), { chosen, expect: last.slice(0, PAGE) })
  await shot("years-list-1280.png")
  await press("[...document.querySelectorAll('.seat-filter .seat-chip')].find((el) => el.innerText.trim() === '1학년')", "1학년")
  const firstGrade = await list()
  const lastFirst = last.filter((row) => row[2].startsWith("1-"))
  check("학년 버튼은 그해의 자리로 돈다: 지난해의 1학년을 고르면 지난해에 1학년이던 학생만 남는다",
    lastFirst.length >= 1 && same(firstGrade.rows, lastFirst.slice(0, PAGE)) && firstGrade.found === `${lastFirst.length}명` && firstGrade.year === String(LAST), { rows: firstGrade.rows, expect: lastFirst })
  const missing = await search(ONLY_THIS_YEAR)
  check("그해에 다니지 않은 학생을 찾으면 줄이 없고 '전체 학년에서 검색'과 '전체 학년도에서 검색'이 나온다",
    missing.rows.length === 0 && (missing.empty ?? "").startsWith("1학년에서 찾는 학생이 없습니다.") && same(missing.buttons, ["전체 학년에서 검색", "전체 학년도에서 검색"]), missing)
  await press("[...document.querySelectorAll('.students > p.muted button')].find((el) => el.innerText.trim() === '전체 학년도에서 검색')", "전체 학년도에서 검색")
  const everywhere = await list()
  const thisYearOnly = rows.find((one) => one.name === ONLY_THIS_YEAR)
  check("'전체 학년도에서 검색'을 누르면 학년도와 학년이 풀리고 '전체' 탭에서 그 학생이 지금의 자리로 보이며, 찾던 글과 초점이 찾기 칸에 남는다",
    everywhere.year === "" && (everywhere.pressed ?? "").startsWith("전체 (") && everywhere.query === ONLY_THIS_YEAR && everywhere.focused
      && same(everywhere.rows, [[ONLY_THIS_YEAR, String(thisYearOnly.school_year), thisYearOnly.display_code]]) && !everywhere.search.includes("year="), everywhere)
  const direct = await openList(`?year=${LAST}`)
  const unknown = await openList("?year=1999")
  check("주소의 학년도로 바로 열면 그 학년도가 골라져 있고, 학적 줄에 없는 학년도는 고르지 않은 것으로 본다",
    direct.year === String(LAST) && same(direct.rows, last.slice(0, PAGE)) && direct.tabs === 0 && unknown.year === "" && unknown.tabs >= 3, { direct: [direct.year, direct.rows.length, direct.tabs], unknown: [unknown.year, unknown.tabs] })
  await tablet(true)
  await openList()
  const rowNarrow = await evaluate(ROW)
  await shot("years-list-820.png")
  await tablet(false)
  check("태블릿(820, 손가락)에서도 제목 줄이 한 줄이고 세 칸의 높이가 같으며 44px 이상이다",
    rowNarrow !== null && rowNarrow.coarse && rowNarrow.order && rowNarrow.oneLine && rowNarrow.inside && !rowNarrow.overflow && new Set(rowNarrow.heights).size === 1 && rowNarrow.heights[1] >= 44, rowNarrow)

  // 3. 학생 정보 창: 학적 이력이 두 줄인 학생(읽기만 한다)
  await openStudent(twoLines.id)
  const both = await openInfo()
  const table = [[String(YEAR), TWO_LINES.now, "재학", "삭제"], [String(LAST), TWO_LINES.before, "재학", "삭제"]]
  check("학적 이력이 두 줄인 학생: 학년도 칸은 지금 학년도와 다음 해만 고를 수 있고(앞 학년도는 없다), 학적 이력 표가 늦은 학년도부터 보이며 줄마다 '삭제'가 있다",
    both.yearLabel === "학년도" && same(both.years, [String(YEAR), String(NEXT)]) && both.year === String(YEAR) && both.legend === "학적 이력" && same(both.head, ["학년도", "학반번호", "학적", "관리"])
      && same(both.lines, table) && same(both.deletes, [`${YEAR}학년도 학적 삭제`, `${LAST}학년도 학적 삭제`]) && both.note === null, both)
  check("학년도 칸이 더해져도 기본 정보의 칸이 구역을 벗어나거나 겹치지 않고, 학적 이력 표가 구역 안에 있다(PC 1280)",
    both.fields === 8 && both.outside === 0 && both.overlap === 0 && !both.wide && both.tableInside === true, both)
  await shot("years-info-top-1280.png"); await showHistory(); await shot("years-info-1280.png")
  await tablet(true)
  const bothNarrow = await info()
  await showTop(); await shot("years-info-top-820.png"); await showHistory(); await shot("years-info-820.png")
  await tablet(false)
  check("태블릿(820, 손가락)에서도 칸이 구역을 벗어나거나 겹치지 않고, 표가 구역 안에 있으며, '삭제'가 40px 이상이다",
    bothNarrow.coarse && bothNarrow.fields === 8 && bothNarrow.outside === 0 && bothNarrow.overlap === 0 && !bothNarrow.wide && bothNarrow.tableInside === true && bothNarrow.lowest >= 40 && same(bothNarrow.lines, table), bothNarrow)
  const closedUntouched = await closeInfo()
  const untouched = (await api("GET", `/api/students/${twoLines.id}`)).body
  check("아무것도 고치지 않고 '취소'로 닫으면 창이 닫히고 학적 이력은 그대로다", closedUntouched && same(linesOf(untouched), linesOf(twoLines)) && !asked.some((text) => text.includes("삭제")), { closedUntouched, lines: linesOf(untouched), asked })

  // 4. 학년도를 다음 해로 고쳐 새 자리로 저장한다(학적 이력이 한 줄인 학생)
  await openStudent(mover.id)
  const seatBefore = await evaluate(HEAD)
  const single = await openInfo()
  check("학적 이력이 한 줄인 학생: 표가 없고, 학년도 칸은 지난해, 올해, 다음 해를 고를 수 있다",
    same(single.years, [String(LAST), String(YEAR), String(NEXT)]) && single.year === String(YEAR) && single.legend === null && single.lines.length === 0 && same(single.seat, MOVER.from.map(String)) && seatBefore === code(MOVER.from), { single, seatBefore })
  await choose(".modal form.student-info select[name=school_year]", String(NEXT))
  const up = await info()
  await choose(".modal form.student-info select[name=school_year]", String(YEAR))
  const down = await info()
  check("다음 해를 고르면 자리를 새 학년도의 자리로 고치라는 안내가 나오고, 올해로 되돌리면 안내가 사라진다",
    up.note === `학년, 반, 번호를 ${NEXT}학년도의 자리로 수정해 주세요. ${YEAR}학년도의 자리는 학적 이력에 남습니다.` && up.outside === 0 && up.overlap === 0 && !up.wide && down.note === null, { up: up.note, down: down.note, outside: up.outside, overlap: up.overlap })
  await choose(".modal form.student-info select[name=school_year]", String(NEXT))
  await fill(".modal form.student-info input[name=grade]", String(MOVER.to[0])); await fill(".modal form.student-info input[name=class_no]", String(MOVER.to[1])); await fill(".modal form.student-info input[name=number]", String(MOVER.to[2]))
  await sleep(200)
  await press("document.querySelector('.modal form.student-info button[type=submit]')", "저장")
  const savedClosed = await waitFor("!document.querySelector('.modal')"); await sleep(400)
  const seatUp = await evaluate(HEAD)
  const moved = await named(MOVER.name)
  const movedLines = [[NEXT, code(MOVER.to), "enrolled"], [YEAR, code(MOVER.from), "enrolled"]]
  check("새 자리로 저장하면 창이 닫히고 헤더의 자리가 새 자리이며, 같은 학생(같은 번호, 같은 케이스)에게 앞 학년도의 자리가 학적 이력으로 남는다",
    savedClosed && seatUp === code(MOVER.to) && moved.id === mover.id && moved.school_year === NEXT && moved.display_code === code(MOVER.to) && same(linesOf(moved), movedLines) && moved.latest_case?.id === mover.latest_case.id,
    { savedClosed, seatUp, lines: linesOf(moved), case: [mover.latest_case.id, moved.latest_case?.id ?? null] })

  // 목록은 학년도마다 그해의 자리와 그해의 학적으로 보여 준다. 지금 학년도(다음 해)의 학적만 전출로 적어 둔다: 올해의 줄은 재학 그대로다
  const marked = await api("PATCH", `/api/students/${mover.id}`, { status: "transferred" })
  if (marked.status !== 200) throw new Error(`학적을 적지 못함: ${marked.status} ${JSON.stringify(marked.body)}`)
  const withNext = await openList()
  await pickYear(YEAR)
  const asThisYear = await search(MOVER.name)
  const asNextYear = await pickYear(NEXT)
  const asNow = await pickYear(null)
  const unmarked = await api("PATCH", `/api/students/${mover.id}`, { status: "enrolled" })
  if (unmarked.status !== 200) throw new Error(`학적을 재학으로 되돌리지 못함: ${unmarked.status} ${JSON.stringify(unmarked.body)}`)
  const gone = `${code(MOVER.to)} 전출`
  check("학생 목록: 고를 것에 다음 학년도가 더해지고, 올해를 고르면 그 학생이 올해의 자리와 올해의 학적(재학이라 붙는 글이 없다)으로, 다음 해를 고르면 새 자리와 그해의 학적(전출)으로 나온다. 고르지 않으면 지금의 자리와 학적이다",
    same(withNext.years, options([NEXT, ...years])) && same(asThisYear.rows, [[MOVER.name, String(YEAR), code(MOVER.from)]]) && same(asNextYear.rows, [[MOVER.name, String(NEXT), gone]])
      && asNextYear.found === "1명" && same(asNow.rows, [[MOVER.name, String(NEXT), gone]]) && asNow.tabs >= 3, { years: withNext.years, asThisYear: asThisYear.rows, asNextYear: asNextYear.rows, asNow: asNow.rows })

  // 5. 지금 학년도의 줄을 지운다: 학생이 앞 학년도의 자리로 돌아간다
  await openStudent(mover.id)
  const raised = await openInfo()
  asked.length = 0
  const goneNow = await removeLine(NEXT)
  const afterNow = await info()
  const seatBack = await evaluate(HEAD)
  const returned = await named(MOVER.name)
  check("올린 학생의 창: 학년도 칸은 지금 학년도만 고를 수 있고 학적 이력이 두 줄이다. 지금 학년도의 줄을 지우면 확인을 한 번 묻는다(돌아갈 자리를 알려 준다)",
    same(raised.years, [String(NEXT)]) && same(raised.lines, [[String(NEXT), code(MOVER.to), "재학", "삭제"], [String(YEAR), code(MOVER.from), "재학", "삭제"]])
      && same(asked, [`${NEXT}학년도 학적(${code(MOVER.to)})을 삭제하면 학생이 ${YEAR}학년도 ${code(MOVER.from)} 자리로 돌아갑니다. 삭제할까요?`]), { years: raised.years, lines: raised.lines, asked })
  check("지우면 창은 열린 채로 학년도와 자리 칸이 앞 학년도의 자리로 바뀌고 표가 사라지며, 헤더의 자리와 서버의 학생도 앞 학년도의 자리로 돌아간다(케이스는 그대로)",
    goneNow && afterNow !== null && afterNow.year === String(YEAR) && same(afterNow.seat, MOVER.from.map(String)) && afterNow.status === "enrolled" && afterNow.legend === null && afterNow.error === null
      && same(afterNow.years, [String(LAST), String(YEAR), String(NEXT)]) && seatBack === code(MOVER.from) && atHome(returned) && returned.latest_case?.id === mover.latest_case.id, { goneNow, afterNow, seatBack, lines: linesOf(returned) })
  const closedAfter = await closeInfo()

  // 앞 학년도의 줄을 지운다: 그 줄만 없어지고 학생은 지금 자리에 그대로다
  const again = await api("PATCH", `/api/students/${mover.id}`, { school_year: NEXT, grade: MOVER.to[0], class_no: MOVER.to[1], number: MOVER.to[2] })
  if (again.status !== 200) throw new Error(`다음 학년도로 다시 올리지 못함: ${again.status} ${JSON.stringify(again.body)}`)
  await openStudent(mover.id)
  await openInfo()
  asked.length = 0
  const goneOld = await removeLine(YEAR)
  const afterOld = await info()
  const seatKept = await evaluate(HEAD)
  const kept = await named(MOVER.name)
  check("앞 학년도의 줄을 지우면(기록은 남는다고 묻는다) 그 줄만 없어진다: 학년도와 자리 칸, 헤더의 자리, 서버의 학생은 지금 자리 그대로다",
    closedAfter && goneOld && same(asked, [`${YEAR}학년도 학적(${code(MOVER.from)})을 삭제할까요? 상담 기록은 그대로 남습니다.`]) && afterOld !== null && afterOld.year === String(NEXT) && same(afterOld.seat, MOVER.to.map(String))
      && afterOld.error === null && seatKept === code(MOVER.to) && same(linesOf(kept), [[NEXT, code(MOVER.to), "enrolled"]]) && kept.school_year === NEXT, { closedAfter, goneOld, asked, afterOld, seatKept, lines: linesOf(kept) })

  // 6. 제자리로
  await back()
  const restored = await named(MOVER.name)
  const end = await openList()
  check("학생을 올해의 제자리로 되돌렸다(다음 검사를 위해): 학적 이력이 올해의 한 줄이고 케이스가 그대로이며, 목록의 학년도 고르기도 처음과 같다",
    atHome(restored) && restored.status === "enrolled" && restored.latest_case?.id === mover.latest_case.id && same(end.years, options(years)), { lines: linesOf(restored), years: end.years })
  home = null

  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally {
  if (home !== null) { const { id: studentId, ...body } = home; try { await api("PATCH", `/api/students/${studentId}`, body) } catch { /* 도중에 멈췄어도 제자리로 되돌리려 해 본다 */ } }
  try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ }
  process.exit(process.exitCode ?? 0)
}
