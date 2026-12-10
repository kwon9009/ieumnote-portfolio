// 지난 학생 (F25-m, 결정 153): 학적을 재학이 아닌 값으로 적은 학생이 평소 목록과 반 명단에서 빠지고 '지난 학생'에 남는지 본다. 기준에 못 미치면 종료 코드 1.
// 피드백(2026-12-04) 13번: 학생 승급 및 이관 관리는 어떻게 할 것인지.
//  1. 학생 목록: 탭의 수가 서버의 줄로 센 값과 같다. seed의 지난 학생(전출)은 '전체'에서 찾으면 없고 '지난 학생에서 검색' 버튼이 나온다.
//     누르면 '지난 학생' 탭으로 옮겨 그 줄이 보이고 학반번호 뒤에 학적이 붙어 있다
//  2. 학생 정보 창: 학적 고르기의 값이 공식 용어 아홉이고, 전출을 고르면 날짜 칸과 안내 한 줄이 나온다. 칸이 구역 밖으로 나가거나 겹치지 않는다.
//     저장하면 헤더의 자리 옆에 '전출'이 붙는다
//  3. 그 학생은 전교생 명단에서 빠지고(등록 화면은 그 자리의 주인으로 알려 준다), 검사 시작의 목록에는 '전출'과 함께 남고, 학급 실시의 반 명단에는 없다
//  4. 케이스를 종결하지 않은 학생은 지난 학생이 되어도 '진행중'에 남는다
//  5. 재학으로 되돌리면 날짜 칸이 사라지고, 저장하면 헤더의 글자와 '지난 학생'의 줄이 없어진다
// seed의 학생 둘(케이스 없는 정우주 2-3-11, 진행 중 케이스가 있는 오라온 2-4-19)의 학적을 바꿨다가 끝에 재학으로 되돌린다(도중에 멈춰도 되돌리려 해 본다).
// 다른 검사가 쓰지 않는 학생들이다. 이 PC의 개발 서버에서만 돌린다.
import { spawn } from "node:child_process"
import { mkdirSync, rmSync, writeFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9380, BASE = process.env.BASE || "http://localhost:5173"
const OUT = resolve(process.env.OUT || "e2e/out")
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/past") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const LEAVER = "정우주 2-3-11" // 케이스 없는 학생: 전출로 바꿨다가 되돌린다
const WITH_CASE = "오라온 2-4-19" // 진행 중 케이스가 있는 학생
const GONE = "채은결 2-2-25" // seed의 지난 학생(전출, 케이스 종결)
const TERMS = ["재학", "전출", "휴학", "면제", "유예", "제적", "자퇴", "퇴학", "졸업"] // 「학교생활기록 작성 및 관리지침」 별표 7의 순서
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") { console.log("이 PC의 개발 서버에서만 돌립니다(학생의 학적을 바꿉니다). BASE:", BASE); process.exit(1) } // heavy.mjs와 같은 규칙
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
mkdirSync(OUT, { recursive: true })
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0; const pending = new Map()
const changed = [] // 학적을 바꾼 학생의 번호. 끝에 재학으로 되돌린다
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`) }
async function choose(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)})
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('change', { bubbles: true })) })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
async function shot(name) { await sleep(300); const s = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(`${OUT}/${name}`, Buffer.from(s.result.data, "base64")) }
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`) }
const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
const api = (method, path, body) => evaluate(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }${body ? `, body: ${JSON.stringify(JSON.stringify(body))}` : ""} }).then(async (r) => ({ status: r.status, body: await r.json().catch(() => null) }))`)
const two = (n) => String(n).padStart(2, "0")
const day = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
const label = (one) => `${one.name} ${one.display_code}`
const mark = async (studentId, body) => { const res = await api("PATCH", `/api/students/${studentId}`, body); if (res.status !== 200) throw new Error(`학적을 적지 못함: ${res.status} ${JSON.stringify(res.body)}`); return res.body }

// 학생 목록 화면에서 읽는 것: 탭의 글과 눌린 탭, 표의 줄(이름, 학년도, 학반번호 칸의 글), 빈 목록의 글과 버튼, 찾기 칸
const LIST = `(() => { const page = document.querySelector('.students'); if (!page) return null
  const tabs = [...page.querySelectorAll('.students-tabs .tab-chip')]
  const box = page.querySelector('.student-search')
  return { tabs: tabs.map((el) => el.innerText.trim()), pressed: tabs.find((el) => el.getAttribute('aria-pressed') === 'true')?.innerText.trim() ?? null,
    rows: [...page.querySelectorAll('.student-table tbody tr')].map((tr) => ({ name: tr.querySelector('.student-name')?.innerText.trim(), year: tr.children[1]?.innerText.trim(), seat: tr.querySelector('td.code')?.innerText.trim() })),
    empty: page.querySelector(':scope > p.muted')?.innerText.trim() ?? null, buttons: [...page.querySelectorAll(':scope > p.muted button')].map((el) => el.innerText.trim()),
    query: box?.value ?? null, focused: document.activeElement === box, risk: !!page.querySelector('.risk-counts') } })()`
const tab = async (name) => { await press(`[...document.querySelectorAll('.students-tabs .tab-chip')].find((el) => el.innerText.trim().startsWith(${JSON.stringify(name + " (")}))`, `탭 ${name}`); await sleep(300) }
const search = async (text) => { await fill(".students .student-search", text); await sleep(350) }
const openList = async () => { await go("/students"); await waitFor("!!document.querySelector('.students .students-tabs')"); await sleep(300) }
// 서버의 줄로 센 탭의 수: 화면과 같은 규칙을 여기서 따로 센다
const countsOf = (rows) => { const past = (s) => s.status !== "enrolled", closed = (s) => s.latest_case !== null && s.latest_case.status === "closed"
  const current = rows.filter((s) => !past(s) || (s.latest_case !== null && !closed(s)))
  return { "진행중": current.filter((s) => !closed(s)).length, "종결": current.filter(closed).length, "전체": current.length, "지난 학생": rows.filter(past).length } }
const tabText = (counts) => Object.entries(counts).filter(([name, n]) => name !== "지난 학생" || n > 0).map(([name, n]) => `${name} (${n}명)`)
// 표 위 관심군 수의 줄이 나와야 하는가: 재학 중인 학생 가운데 진행 중 케이스가 없는 자살위험, 우선관리군이 있을 때
const riskLine = (rows) => rows.some((s) => s.status === "enrolled" && (s.latest_case === null || s.latest_case.status === "closed") && (s.suicide_risk || s.concern_group === "priority"))
// 학생 정보 창에서 읽는 것: 학적 고르기와 날짜 칸, 안내, 기본 정보 구역 안의 칸들이 구역을 벗어나거나 서로 겹치는지
const INFO = `(() => { const form = document.querySelector('.modal form.student-info'); if (!form) return null
  const select = form.querySelector('select[name=status]'), date = form.querySelector('input[name=ended_on]'), section = select?.closest('fieldset')
  const boxes = [...(section?.querySelectorAll('.schedule-form-row > label') ?? [])].map((el) => el.getBoundingClientRect()), frame = section?.getBoundingClientRect()
  const outside = boxes.filter((b) => b.left < frame.left - 1 || b.right > frame.right + 1).length
  let overlap = 0; for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) { const a = boxes[i], b = boxes[j]
    if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1) overlap++ }
  const owner = select?.closest('label'), hint = owner?.querySelector('.field-hint')
  const words = (el) => [...el.childNodes].filter((node) => node.nodeType === 3).map((node) => node.textContent).join('').trim() // 이름표의 글자만(칸의 값은 빼고)
  const hintBox = hint?.getBoundingClientRect(), ownerBox = owner?.getBoundingClientRect()
  return { options: [...(select?.options ?? [])].map((o) => o.text), value: select?.value ?? null, date: date ? { value: date.value, label: words(date.closest('label')), max: date.max } : null,
    hint: hint?.innerText.trim() ?? null, hintClipped: hint ? hintBox.left < ownerBox.left - 1 || hintBox.right > ownerBox.right + 1 || hint.scrollWidth > hint.clientWidth + 1 : false,
    hintLines: hint ? Math.round(hintBox.height / parseFloat(getComputedStyle(hint).lineHeight)) : 0, fields: boxes.length, outside, overlap,
    wide: form.scrollWidth > form.clientWidth + 1 } })()`
const HEAD = `(() => { const head = document.querySelector('.case-head'); return head ? { name: head.querySelector('h2')?.innerText.trim(), seat: head.querySelector('.student-seat')?.innerText.trim(), tag: head.querySelector('.status-tag')?.innerText.trim() ?? null } : null })()`
const openInfo = async () => { await press("document.querySelector('.case-head .student-info-button')", "학생 정보"); await waitFor("!!document.querySelector('.modal form.student-info select[name=status]')"); await sleep(300) }
const saveInfo = async () => { await press("document.querySelector('.modal form.student-info button[type=submit]')", "저장"); const closed = await waitFor("!document.querySelector('.modal')"); await sleep(400); return closed }

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true })
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
  await go("/login"); await waitFor("!!document.querySelector('input[type=email]')")
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await press("document.querySelector('button[type=submit]')", "로그인")
  if (!(await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')"))) throw new Error("로그인 뒤 홈이 안 열림")
  const mine = async () => (await api("GET", "/api/students")).body
  const find = async (name) => { const one = (await mine()).find((row) => label(row) === name); if (!one) throw new Error(`seed의 학생이 없음: ${name}`); return one }
  const leaver = await find(LEAVER), withCase = await find(WITH_CASE)
  for (const one of [leaver, withCase]) { changed.push(one.id); if (one.status !== "enrolled") await mark(one.id, { status: "enrolled" }) } // 앞 실행이 도중에 멈췄으면 재학으로 되돌리고 시작한다
  if (leaver.latest_case !== null || withCase.latest_case === null || withCase.latest_case.status === "closed") throw new Error("seed가 달라짐: 정우주는 케이스가 없고 오라온은 진행 중 케이스가 있어야 한다")
  const gone = await find(GONE)
  if (gone.status !== "transferred") throw new Error("seed의 지난 학생이 없음(python -m app.seed를 다시 돌린다)")

  // 1. 학생 목록의 탭과 '지난 학생에서 검색'
  const rowsBefore = await mine()
  const before = countsOf(rowsBefore)
  await openList()
  const first = await evaluate(LIST)
  check("학생 목록: 탭은 진행중, 종결, 전체, 지난 학생이고 수가 서버의 줄로 센 값과 같다(관심군 수의 줄은 재학 중인 학생만 센 대로)",
    JSON.stringify(first.tabs) === JSON.stringify(tabText(before)) && first.pressed === `진행중 (${before["진행중"]}명)` && before["지난 학생"] >= 2 && first.risk === riskLine(rowsBefore), { tabs: first.tabs, expect: tabText(before), risk: first.risk, riskExpect: riskLine(rowsBefore) })
  await tab("전체"); await search(gone.name)
  const missing = await evaluate(LIST)
  check("전체 탭에서 지난 학생을 찾으면 줄이 없고 '지난 학생에서 검색' 버튼이 나온다", missing.rows.length === 0 && missing.empty?.startsWith("찾는 학생이 없습니다.") && JSON.stringify(missing.buttons) === JSON.stringify(["지난 학생에서 검색"]), missing)
  await press("[...document.querySelectorAll('.students > p.muted button')].find((el) => el.innerText.trim() === '지난 학생에서 검색')", "지난 학생에서 검색"); await sleep(400)
  const found = await evaluate(LIST)
  check("버튼을 누르면 '지난 학생' 탭으로 옮기고, 찾던 글과 초점이 찾기 칸에 남고, 그 줄의 학반번호 뒤에 학적이 붙어 있다",
    found.pressed === `지난 학생 (${before["지난 학생"]}명)` && found.query === gone.name && found.focused && found.rows.length === 1 && found.rows[0].seat === `${gone.display_code} 전출`, found)
  await search("")
  const pastTab = await evaluate(LIST)
  const graduate = pastTab.rows.find((row) => row.seat.endsWith("졸업"))
  check("'지난 학생' 탭: 지난 학생만 있고(줄마다 학적), 지난해에 졸업한 학생은 그해의 학년도로 보이고, 관심군 수의 줄은 없다",
    pastTab.rows.length === before["지난 학생"] && pastTab.rows.every((row) => TERMS.slice(1).some((term) => row.seat.endsWith(" " + term))) && graduate !== undefined && Number(graduate.year) < Number(leaver.school_year) && !pastTab.risk, pastTab)
  await shot("past-list.png")

  // 2. 학생 정보 창의 학적 칸 (케이스 없는 학생이라 학생 화면이 열린다)
  const weekAgo = new Date(); weekAgo.setDate(weekAgo.getDate() - 7)
  await go(`/students/${leaver.id}`); await waitFor("!!document.querySelector('.case-head .student-info-button')")
  const headBefore = await evaluate(HEAD)
  await openInfo()
  const infoBefore = await evaluate(INFO)
  check("학생 정보 창: 학적 고르기의 값은 공식 용어 아홉이 그 순서대로이고, 재학인 학생에게는 날짜 칸과 안내가 없다",
    headBefore.tag === null && JSON.stringify(infoBefore.options) === JSON.stringify(TERMS) && infoBefore.value === "enrolled" && infoBefore.date === null && infoBefore.hint === null, { headBefore, infoBefore })
  await choose(".modal form.student-info select[name=status]", "transferred"); await sleep(300)
  const infoChosen = await evaluate(INFO)
  check("전출을 고르면 '전출일 (선택)' 칸이 빈 채로 나오고(오늘까지만), 안내 한 줄이 '지난 학생'으로 옮겨진다고 알린다",
    infoChosen.date?.label === "전출일 (선택)" && infoChosen.date.value === "" && infoChosen.date.max === day(new Date()) && (infoChosen.hint ?? "").includes("'지난 학생'") && (infoChosen.hint ?? "").includes("기록은 그대로"), infoChosen)
  check("학적 칸과 날짜 칸이 구역을 벗어나거나 다른 칸과 겹치지 않고, 안내 글이 잘리지 않는다", infoChosen.fields === 9 && infoChosen.outside === 0 && infoChosen.overlap === 0 && !infoChosen.hintClipped && !infoChosen.wide, infoChosen)
  await shot("past-info-1280.png")
  await send("Emulation.setDeviceMetricsOverride", { width: 820, height: 1180, deviceScaleFactor: 1, mobile: false }); await sleep(400)
  const infoNarrow = await evaluate(INFO)
  check("태블릿 폭(820)에서도 칸이 구역을 벗어나거나 겹치지 않는다", infoNarrow.fields === 9 && infoNarrow.outside === 0 && infoNarrow.overlap === 0 && !infoNarrow.hintClipped && !infoNarrow.wide, infoNarrow)
  await shot("past-info-820.png")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false }); await sleep(300)
  await fill(".modal form.student-info input[name=ended_on]", day(weekAgo))
  const savedClosed = await saveInfo()
  const headAfter = await evaluate(HEAD)
  const kept = (await api("GET", `/api/students/${leaver.id}`)).body
  check("저장하면 창이 닫히고 헤더의 자리 옆에 '전출'이 붙으며, 서버에 학적과 날짜가 남는다",
    savedClosed && headAfter.tag === "전출" && headAfter.seat === leaver.display_code && kept.status === "transferred" && kept.ended_on === day(weekAgo), { savedClosed, headAfter, kept: { status: kept.status, ended_on: kept.ended_on } })

  // 3. 그 학생이 빠지는 곳과 남는 곳
  const after = countsOf(await mine())
  await openList(); await search(leaver.name)
  const listed = await evaluate(LIST)
  await press("[...document.querySelectorAll('.students > p.muted button')].find((el) => el.innerText.trim() === '지난 학생에서 검색')", "지난 학생에서 검색"); await sleep(400)
  const moved = await evaluate(LIST)
  check("학생 목록: 그 학생은 '진행중'에서 빠지고(수가 하나 줄고) '지난 학생'에 '전출'과 함께 남는다(수가 하나 는다)",
    after["진행중"] === before["진행중"] - 1 && after["지난 학생"] === before["지난 학생"] + 1 && JSON.stringify(listed.tabs) === JSON.stringify(tabText(after)) && listed.rows.length === 0
      && moved.rows.length === 1 && moved.rows[0].seat === `${leaver.display_code} 전출`, { before, after, listed, moved })
  const roster = (await api("GET", "/api/students/roster")).body, withPast = (await api("GET", "/api/students/roster?past=true")).body
  await go("/students/new"); await waitFor("!!document.querySelector('input[name=grade]')")
  const [grade, classNo, number] = leaver.display_code.split("-").map(Number)
  await fill("input[name=grade]", String(grade)); await fill("input[name=class_no]", String(classNo)); await fill("input[name=number]", String(number))
  await waitFor("!!document.querySelector('.seat-note')", 4000)
  const seatNote = await evaluate("document.querySelector('.seat-note')?.innerText.trim() ?? null")
  check("전교생 명단에는 없고(지난 학생까지 받으면 학적과 함께 온다), 등록 화면은 그 자리의 주인으로 알려 준다",
    !roster.some((row) => row.id === leaver.id) && withPast.find((row) => row.id === leaver.id)?.status === "transferred" && seatNote === `이미 등록한 학생입니다: ${LEAVER} 전출`, { seatNote })
  await go("/assess"); await waitFor("!!document.querySelector('.assess-start-student .student-search')")
  await fill(".assess-start-student .student-search", leaver.name); await sleep(400)
  const choices = await evaluate("[...document.querySelectorAll('.student-pick-list .choice-name')].map((el) => el.innerText.trim())")
  await go("/assess/class"); await waitFor("!!document.querySelector('.class-pick select')")
  await choose(".class-pick select", String(grade)); await sleep(300)
  await evaluate(`(() => { const el = document.querySelectorAll('.class-pick select')[1]; Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, ${JSON.stringify(String(classNo))}); el.dispatchEvent(new Event('change', { bubbles: true })) })()`)
  await waitFor("document.querySelectorAll('.class-members-list .class-member').length > 0", 4000)
  const members = await evaluate("[...document.querySelectorAll('.class-members-list .class-member')].map((el) => el.innerText.trim())")
  check("검사 시작의 학생 목록에는 '전출'과 함께 남고(시작을 막지 않는다), 학급 실시의 반 명단에는 없다",
    JSON.stringify(choices) === JSON.stringify([`${LEAVER} 전출`]) && members.length > 0 && !members.some((text) => text.includes(leaver.name)), { choices, members: members.length })

  // 4. 케이스를 종결하지 않은 지난 학생은 '진행중'에도 남는다
  await mark(withCase.id, { status: "deferred" })
  await openList(); await search(withCase.name)
  const open = await evaluate(LIST)
  await tab("지난 학생")
  const openPast = await evaluate(LIST)
  check("진행 중 케이스가 있는 학생은 유예로 적어도 '진행중'에 남고(학반번호 뒤에 '유예'), '지난 학생'에도 있다",
    open.pressed.startsWith("진행중") && open.rows.length === 1 && open.rows[0].seat === `${withCase.display_code} 유예` && openPast.rows.length === 1 && openPast.rows[0].seat === `${withCase.display_code} 유예`, { open, openPast })
  await mark(withCase.id, { status: "enrolled" })

  // 5. 재학으로 되돌리기
  await go(`/students/${leaver.id}`); await waitFor("!!document.querySelector('.case-head .student-info-button')")
  await openInfo()
  const infoPast = await evaluate(INFO)
  await choose(".modal form.student-info select[name=status]", "enrolled"); await sleep(300)
  const infoBack = await evaluate(INFO)
  const backClosed = await saveInfo()
  const headBack = await evaluate(HEAD)
  const restored = (await api("GET", `/api/students/${leaver.id}`)).body
  const end = countsOf(await mine())
  check("창을 다시 열면 적어 둔 학적과 날짜가 있고, 재학을 고르면 날짜 칸이 사라지며, 저장하면 헤더의 글자와 서버의 날짜가 없어지고 탭의 수가 처음으로 돌아온다",
    infoPast.value === "transferred" && infoPast.date?.value === day(weekAgo) && infoBack.date === null && infoBack.hint === null && backClosed && headBack.tag === null
      && restored.status === "enrolled" && restored.ended_on === null && JSON.stringify(end) === JSON.stringify(before), { infoPast, infoBack, headBack, restored: { status: restored.status, ended_on: restored.ended_on }, end, before })

  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally {
  for (const studentId of changed) { try { await api("PATCH", `/api/students/${studentId}`, { status: "enrolled" }) } catch { /* 도중에 멈췄어도 재학으로 되돌리려 해 본다 */ } }
  try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ }
  process.exit(process.exitCode ?? 0)
}
