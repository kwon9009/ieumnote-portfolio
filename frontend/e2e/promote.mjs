// 새 학년도 명단으로 잇기 (F25-n, 결정 154): 학생 등록 화면의 '명단 업로드' 창에서 지난해 학생이 새 자리로 이어지는지 본다. 기준에 못 미치면 종료 코드 1.
// 피드백(2026-12-04) 13번: 학생 승급 및 이관 관리는 어떻게 할 것인지.
//  1. 미리 보기: 센 수의 줄, 넣지 않은 줄의 까닭, '같은 학생인지 확인'의 줄과 고를 것이 서버의 세어 보기와 같다. 하나씩 봐야 하는 줄이 위에 있다
//  2. 고르기: 버튼 하나로 '한 학년 아래의 지난해 학생이 한 명뿐인 줄'만 골라지고, 한 학생을 두 줄이 고를 수 없으며, 다 고르기 전에는 올릴 수 없다
//  3. 졸업 처리: 같은 학생으로 고른 지난해 맨 위 학년의 학생은 졸업하는 수에서 빠지고, 체크하면 졸업일 칸이 나온다
//  4. 창의 모양: PC(1280)와 태블릿(820, 손가락)에서 줄이 구역 밖으로 나가지 않고, 손가락으로 누르는 글은 44px 이상이다. 좁아서 고를 것의 줄이 바뀌어도 이름 아래로 내려가지 않는다
//  5. 업로드: 이은 학생은 같은 학생(같은 번호)으로 새 학년도의 새 자리에 있고 케이스가 그대로 붙어 있다. 다시 올리면 넣을 것이 없다
// seed의 학생 셋(한이든 1-3-04, 임시우 1-2-09, 류한결 3-3-21)을 다음 학년도로 올렸다가 끝에 제자리로 되돌린다(도중에 멈춰도 되돌리려 해 본다).
// 명단에 새 줄을 넣지 않는다(지울 길이 없다): 새 줄이 생기는 파일은 미리 보기까지만 한다. 이 PC의 개발 서버에서만 돌린다.
import { spawn } from "node:child_process"
import { mkdirSync, rmSync, writeFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9382, BASE = process.env.BASE || "http://localhost:5173"
const OUT = resolve(process.env.OUT || "e2e/out")
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/promote") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
// 올렸다가 되돌리는 학생: 이름, 지금 자리, 새 자리
const MOVED = [
  { name: "한이든", from: [1, 3, 4], to: [2, 5, 1] }, // 이전 반, 이전 번호로 잇는다
  { name: "임시우", from: [1, 2, 9], to: [2, 5, 2] }, // 이전 자리 없이 이름으로: 한 학년 아래의 한 명
  { name: "류한결", from: [3, 3, 21], to: [3, 5, 1] }, // 이전 자리 없이 이름으로: 같은 학년의 한 명(유급으로 보는 줄)
]
const BULK = "지난해 학생이 한 명뿐인 줄은 모두 같은 학생으로"
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") { console.log("이 PC의 개발 서버에서만 돌립니다(학생의 학년도와 자리를 바꿉니다). BASE:", BASE); process.exit(1) } // heavy.mjs와 같은 규칙
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
mkdirSync(OUT, { recursive: true })
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0; const pending = new Map()
let home = null // 되돌릴 자리: [{ id, school_year, grade, class_no, number }]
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
const day = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
const code = ([grade, classNo, number]) => `${grade}-${classNo}-${two(number)}`
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
// 서버의 세어 보기(화면이 보여 줄 것의 기준). 화면을 거치지 않고 같은 파일을 보낸다
const dry = (text, year) => evaluate(`(() => { const form = new FormData(); form.append('file', new Blob([${JSON.stringify(text)}], { type: 'text/csv' }), 'roster.csv')
  return fetch('/api/students/csv?school_year=${year}&dry_run=1', { method: 'POST', headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }, body: form }).then(async (r) => ({ status: r.status, body: await r.json() })) })()`)
// 명단 창에 파일을 건다: 파일 고르기 창을 열지 않고 입력에 파일을 넣은 뒤 change를 낸다
const attach = (text) => evaluate(`(() => { const input = document.querySelector('.modal form.register-csv input[name=file]'); if (!input) return false
  const data = new DataTransfer(); data.items.add(new File([${JSON.stringify(text)}], 'roster.csv', { type: 'text/csv' }))
  input.files = data.files; input.dispatchEvent(new Event('change', { bubbles: true })); return input.files.length === 1 })()`)
// 명단 창에서 읽는 것: 센 수의 줄, 올린 결과, 넣지 않은 줄, 확인할 줄(고를 것마다 v 고름, x 고를 수 없음, - 안 고름), 졸업 처리, 아래 버튼
const CSV = `(() => { const form = document.querySelector('.modal form.register-csv'); if (!form) return null
  const text = (el) => el ? el.innerText.replace(/\\s+/g, ' ').trim() : null
  const rows = [...form.querySelectorAll('.csv-confirm-row')].map((row) => ({ who: text(row.querySelector('.csv-confirm-who')),
    picks: [...row.querySelectorAll('label')].map((label) => { const input = label.querySelector('input'); return (input.checked ? 'v ' : input.disabled ? 'x ' : '- ') + text(label) }) }))
  const buttons = form.querySelector('.note-form-buttons'), main = buttons?.querySelector('.fill-button')
  const tick = form.querySelector('.csv-graduate input[name=graduate]'), date = form.querySelector('.csv-graduate input[name=graduated_on]')
  return { preview: text(form.querySelector('.csv-preview p')), done: text(form.querySelector('.csv-done p')), error: text(form.querySelector('.form-error')),
    conflicts: [...form.querySelectorAll('.csv-conflicts li')].map(text), legend: text(form.querySelector('.csv-confirm > legend')), bulk: text(form.querySelector('.csv-confirm > .line-button')), rows,
    graduate: tick ? { label: text(tick.closest('label')), checked: tick.checked } : null, date: date ? { label: text(date.closest('label')), max: date.max, value: date.value } : null,
    main: main ? { text: text(main), disabled: main.disabled, type: main.type } : null, waiting: text(buttons?.querySelector('.csv-waiting')) } })()`
// 창의 모양: 확인할 줄이 구역 밖으로 나가는지, 창이나 목록이 옆으로 넘치는지, 누르는 글의 가장 낮은 높이, 줄 이름이 몇 줄로 꺾이는지(글자가 놓인 줄의 수),
// 고를 것이 이름 아래로 내려간 줄의 수(좁아서 줄이 바뀌어도 오른쪽 칸 안에 있어야 한다), 줄이 바뀐 고를 것이 있는 줄의 수(좁은 화면에서 이 검사가 실제로 그 경우를 보는지)
const FIT = `(() => { const modal = document.querySelector('.modal'), box = modal?.querySelector('.csv-confirm'), list = box?.querySelector('.csv-confirm-list'); if (!list) return null
  const frame = box.getBoundingClientRect(), rows = [...box.querySelectorAll('.csv-confirm-row')]
  const outside = rows.filter((row) => { const r = row.getBoundingClientRect(); return r.left < frame.left - 1 || r.right > frame.right + 1 }).length
  const heights = [...rows.flatMap((row) => [...row.querySelectorAll('label')]), modal.querySelector('.csv-check')].filter(Boolean).map((el) => Math.round(el.getBoundingClientRect().height))
  const lines = rows.map((row) => { const range = document.createRange(); range.selectNodeContents(row.querySelector('.csv-confirm-who')); return new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size })
  const under = rows.filter((row) => { const edge = row.querySelector('.csv-confirm-who').getBoundingClientRect().right; return [...row.querySelectorAll('label')].some((label) => label.getBoundingClientRect().left < edge - 1) }).length
  const wrapped = rows.filter((row) => new Set([...row.querySelectorAll('label')].map((label) => Math.round(label.getBoundingClientRect().top))).size > 1).length
  const panel = modal.getBoundingClientRect()
  return { rows: rows.length, outside, wide: modal.scrollWidth > modal.clientWidth + 1 || list.scrollWidth > list.clientWidth + 1, lowest: Math.min(...heights), whoLines: Math.max(...lines), under, wrapped,
    inView: panel.left >= 0 && panel.right <= innerWidth + 1, coarse: matchMedia('(pointer: coarse)').matches } })()`
const read = async () => { await sleep(250); return evaluate(CSV) }
const pick = (line, text) => press(`[...[...document.querySelectorAll('.modal .csv-confirm-row')].find((row) => row.querySelector('.csv-confirm-who').innerText.trim().startsWith(${JSON.stringify(line + "줄 ")}))?.querySelectorAll('label') ?? []].find((label) => label.innerText.replace(/\\s+/g, ' ').trim() === ${JSON.stringify(text)})?.querySelector('input')`, `${line}줄의 '${text}'`)
const mainButton = (text) => press(`[...document.querySelectorAll('.modal form.register-csv .note-form-buttons .fill-button')].find((el) => el.innerText.trim() === ${JSON.stringify(text)})`, text)
const tickGraduate = () => press("document.querySelector('.modal .csv-graduate input[name=graduate]')", "졸업 처리 체크")
const previewFile = async (text) => { if (!(await attach(text))) throw new Error("명단 파일을 걸지 못함"); await sleep(200); await mainButton("미리 보기"); await waitFor("!!document.querySelector('.modal .csv-preview') || !!document.querySelector('.modal .form-error')"); return read() }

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

  // 0. 학생 셋의 지금 모습. 앞 실행이 도중에 멈춰 다음 학년도에 남아 있으면 제자리로 되돌리고 시작한다
  const mine = async () => (await api("GET", "/api/students")).body
  const found = MOVED.map((one) => ({ ...one, row: null }))
  for (const one of found) { one.row = (await mine()).find((row) => row.name === one.name); if (!one.row) throw new Error(`seed의 학생이 없음: ${one.name}`) }
  const anchor = (await mine()).find((row) => row.name === "강하루") // 이 검사가 옮기지 않는 seed의 학생: 올해 학년도의 기준
  if (!anchor) throw new Error("seed의 학생이 없음: 강하루")
  const YEAR = anchor.school_year, NEXT = YEAR + 1
  home = found.map((one) => ({ id: one.row.id, school_year: YEAR, grade: one.from[0], class_no: one.from[1], number: one.from[2] }))
  const back = async () => { for (const seat of home) { const { id: studentId, ...body } = seat; const res = await api("PATCH", `/api/students/${studentId}`, body); if (res.status !== 200) throw new Error(`제자리로 되돌리지 못함: ${res.status} ${JSON.stringify(res.body)}`) } }
  if (found.some((one) => one.row.school_year !== YEAR || one.row.display_code !== code(one.from))) { await back(); for (const one of found) one.row = (await mine()).find((row) => row.id === one.row.id) }
  if (found.some((one) => one.row.school_year !== YEAR || one.row.display_code !== code(one.from) || one.row.status !== "enrolled")) throw new Error("seed가 달라짐: 세 학생이 올해의 제자리에 재학으로 있어야 한다(python -m app.seed를 다시 돌린다)")
  const [auto, byName, repeater] = found
  const seatCell = (seat) => `${seat[0]},${seat[1]},${seat[2]}`

  // 1. 미리 보기만 하는 파일: 잇는 줄, 이름이 다른 줄, 같은 후보를 가진 두 줄, 한 학년 아래의 후보 한 명, 같은 학년의 후보 한 명, 새 학생
  const HEAD = "학년,반,번호,이름,이전 반,이전 번호"
  const LOOK = [HEAD, `${seatCell(auto.to)},${auto.name},${auto.from[1]},${auto.from[2]}`, "3,5,9,오라은,4,19", `${seatCell(byName.to)},${byName.name},,`, `2,5,3,${byName.name},,`,
    "3,5,2,백다온,,", `${seatCell(repeater.to)},${repeater.name},,`, "1,5,1,새내기하나,,"].join("\n")
  await go("/students/new"); await waitFor("!!document.querySelector('form.register-one')")
  await choose("select[name=school_year]", String(NEXT)); await sleep(200)
  await press("document.querySelector('.page-head .register-csv-open')", "명단 업로드 (CSV)"); await waitFor("!!document.querySelector('.modal input[name=file]')")
  const counted = (await dry(LOOK, NEXT)).body
  const shown = await previewFile(LOOK)
  const rowOf = (line) => counted.to_confirm.find((one) => one.line === line)
  const whoOf = (line) => `${line}줄 ${rowOf(line).name} ${rowOf(line).display_code}`
  check("미리 보기의 수가 서버의 세어 보기와 같고, 지난해 학생과 이은 수가 함께 나온다",
    shown.preview === `${NEXT}학년도: ${counted.added}명 추가, ${counted.linked}명 지난해 학생과 연결, ${counted.skipped}명 이미 있음, ${counted.conflicts.length}건 겹침`
      && same([counted.added, counted.linked, counted.skipped, counted.to_confirm.map((one) => one.line)], [1, 1, 0, [4, 5, 6, 7]]), { shown: shown.preview, counted })
  check("이전 자리의 학생과 이름이 다른 줄은 넣지 않고 누구였는지 알린다", same(shown.conflicts, ["3줄 오라은 3-5-09: 지난해 2-4-19의 학생(오라온)과 이름이 달라 넣지 않습니다"]), shown.conflicts)
  const from = { byName: code(byName.from), repeater: code(repeater.from) }
  check("확인할 줄은 하나씩 봐야 하는 줄(후보가 겹치는 두 줄, 같은 학년의 후보)이 위에 있고, 아무것도 골라져 있지 않으며, 업로드는 막혀 있다",
    shown.legend === "같은 학생인지 확인" && same(shown.rows.map((row) => row.who), [whoOf(4), whoOf(5), whoOf(7), whoOf(6)])
      && same(shown.rows.map((row) => row.picks), [[`- 지난해 ${from.byName}`, "- 새 학생"], [`- 지난해 ${from.byName}`, "- 새 학생"], [`- 지난해 ${from.repeater} (같은 학년)`, "- 새 학생"], ["- 지난해 2-2-05", "- 새 학생"]])
      && shown.bulk === BULK && shown.waiting === "고르지 않은 줄 4개" && shown.main.disabled && shown.main.text === "6명 업로드", shown)

  // 2. 고르기
  await press("document.querySelector('.modal .csv-confirm > .line-button')", BULK)
  const bulked = await read()
  check("버튼은 한 학년 아래의 지난해 학생이 한 명뿐인 줄만 고른다(후보가 겹치는 줄과 같은 학년의 후보는 그대로). 고른 뒤 버튼은 사라진다",
    same(bulked.rows.map((row) => row.picks[0].slice(0, 1)), ["-", "-", "-", "v"]) && bulked.bulk === null && bulked.waiting === "고르지 않은 줄 3개" && bulked.main.disabled, bulked)
  const before = bulked.graduate?.label ?? null
  await pick(4, `지난해 ${from.byName}`)
  const taken = await read()
  await pick(5, "새 학생"); await pick(7, `지난해 ${from.repeater} (같은 학년)`)
  const all = await read()
  check("한 줄이 고른 지난해 학생은 다른 줄에서 고를 수 없게 되고, 다 고르면 업로드가 열린다",
    same(taken.rows.slice(0, 2).map((row) => row.picks), [[`v 지난해 ${from.byName}`, "- 새 학생"], [`x 지난해 ${from.byName}`, "- 새 학생"]])
      && same(all.rows[1].picks, [`x 지난해 ${from.byName}`, "v 새 학생"]) && all.waiting === null && !all.main.disabled && all.main.text === "6명 업로드", { taken: taken.rows, all })

  // 3. 졸업 처리
  const top = counted.graduating
  const grad = (n) => `새 명단에 없는 ${YEAR}학년도 ${top.grade}학년 ${n}명을 졸업으로 처리`
  await tickGraduate()
  const ticked = await read()
  await tickGraduate()
  const unticked = await read()
  check("졸업 처리의 수는 서버가 센 수이고, 같은 학생으로 고른 지난해 맨 위 학년의 학생만큼 준다. 체크하면 졸업일 칸(오늘까지)이 나오고 풀면 사라진다",
    top !== null && top.school_year === YEAR && rowOf(7).candidates[0].leaving === true && before === grad(top.count) && all.graduate?.label === grad(top.count - 1) && !all.graduate.checked
      && ticked.graduate.checked && same(ticked.date, { label: "졸업일 (선택)", max: day(new Date()), value: "" }) && unticked.date === null && !unticked.graduate.checked, { top, before, after: all.graduate, ticked: ticked.date })

  // 4. 창의 모양: PC와 태블릿(손가락)
  const wide = await evaluate(FIT); await shot("promote-confirm-1280.png")
  await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 })
  await send("Emulation.setDeviceMetricsOverride", { width: 820, height: 1100, deviceScaleFactor: 1, mobile: false }); await sleep(500)
  const narrow = await evaluate(FIT); await shot("promote-confirm-820.png")
  await send("Emulation.setTouchEmulationEnabled", { enabled: false })
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false }); await sleep(400)
  check("확인할 줄이 구역 밖으로 나가거나 옆으로 넘치지 않고 줄 이름이 한 줄이며, 손가락으로 누르는 글은 44px 이상이다(PC 1280, 태블릿 820)",
    [wide, narrow].every((m) => m && m.rows === 4 && m.outside === 0 && !m.wide && m.whoLines === 1 && m.inView) && wide.lowest >= 36 && narrow.coarse && narrow.lowest >= 44, { wide, narrow })
  check("좁은 화면에서 고를 것의 줄이 바뀌어도 오른쪽 칸 안에 있다(이름 아래로 내려가지 않는다). 태블릿 820에서 줄이 바뀌는 경우가 실제로 있다",
    [wide, narrow].every((m) => m && m.under === 0) && narrow.wrapped >= 1, { wide: wide && { under: wide.under, wrapped: wide.wrapped }, narrow: narrow && { under: narrow.under, wrapped: narrow.wrapped } })

  // 5. 업로드: 새 줄이 생기지 않는 파일(세 줄 모두 지난해 학생과 잇는다)
  const UP = [HEAD, `${seatCell(auto.to)},${auto.name},${auto.from[1]},${auto.from[2]}`, `${seatCell(byName.to)},${byName.name},,`, `${seatCell(repeater.to)},${repeater.name},,`].join("\n")
  const again = await previewFile(UP)
  check("다른 파일을 고르면 앞에서 고른 것이 비워지고 새로 센다", again.preview === `${NEXT}학년도: 0명 추가, 1명 지난해 학생과 연결, 0명 이미 있음, 0건 겹침` && again.rows.length === 2
    && again.rows.every((row) => row.picks.every((one) => one.startsWith("- "))) && again.main.text === "3명 업로드" && again.main.disabled && again.graduate?.label === grad(top.count), again)
  await press("document.querySelector('.modal .csv-confirm > .line-button')", BULK); await pick(4, `지난해 ${from.repeater} (같은 학년)`); await sleep(200)
  await mainButton("3명 업로드"); await waitFor("!!document.querySelector('.modal .csv-done')")
  const done = await read()
  const after = (await mine()).filter((row) => found.some((one) => one.row.id === row.id))
  const where = (one) => { const row = after.find((r) => r.id === one.row.id); return row ? [row.school_year, row.display_code, row.status, row.latest_case?.id ?? null] : null }
  check("올리면 세 학생이 같은 학생(같은 번호)으로 새 학년도의 새 자리에 있고 케이스가 그대로 붙어 있다. 명단에 새 줄은 생기지 않는다",
    done.done === "0명을 명단에 넣었습니다. 3명을 지난해 학생과 연결했습니다. 0명 이미 있음, 0건 겹침. 학급 실시는 검사 시작의 학급 실시에서 엽니다." && done.error === null && done.rows.length === 0
      && found.every((one) => same(where(one), [NEXT, code(one.to), "enrolled", one.row.latest_case?.id ?? null])), { done: done.done, error: done.error, after: found.map(where) })

  // 다시 올리면 넣을 것이 없다. 졸업 처리만 고르면 버튼이 '졸업 처리'로 바뀐다(누르지 않는다)
  const repeat = await previewFile(UP)
  const idle = { text: repeat.main?.text, disabled: repeat.main?.disabled }
  await tickGraduate(); const only = await read(); await tickGraduate(); const off = await read()
  check("같은 명단을 다시 미리 보면 모두 이미 있는 줄이고 올릴 것이 없다. 졸업 처리를 체크하면 버튼이 '졸업 처리'로 열리고, 풀면 다시 막힌다",
    repeat.preview === `${NEXT}학년도: 0명 추가, 3명 이미 있음, 0건 겹침` && repeat.rows.length === 0 && same(idle, { text: "0명 업로드", disabled: true }) && repeat.graduate?.label === grad(top.count - 1)
      && same([only.main.text, only.main.disabled], ["졸업 처리", false]) && same([off.main.text, off.main.disabled], ["0명 업로드", true]), { preview: repeat.preview, idle, only: only.main, off: off.main, graduate: repeat.graduate })

  // 이어진 학생의 화면: 헤더의 자리가 새 자리다
  await go(`/students/${auto.row.id}`); await waitFor("!!document.querySelector('.case-head .student-seat')")
  const seat = await evaluate("document.querySelector('.case-head .student-seat')?.innerText.trim() ?? null")
  check("이어진 학생의 화면을 열면 헤더의 자리가 새 자리다", typeof seat === "string" && seat.includes(code(auto.to)), seat)

  // 6. 제자리로
  await back()
  const restored = (await mine()).filter((row) => found.some((one) => one.row.id === row.id))
  check("세 학생을 올해의 제자리로 되돌렸다(다음 검사를 위해)", found.every((one) => { const row = restored.find((r) => r.id === one.row.id); return row && row.school_year === YEAR && row.display_code === code(one.from) && row.status === "enrolled" }),
    restored.map((row) => [row.name, row.school_year, row.display_code, row.status]))
  home = null

  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally {
  if (home !== null) { for (const seat of home) { const { id: studentId, ...body } = seat; try { await api("PATCH", `/api/students/${studentId}`, body) } catch { /* 도중에 멈췄어도 제자리로 되돌리려 해 본다 */ } } }
  try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ }
  process.exit(process.exitCode ?? 0)
}
