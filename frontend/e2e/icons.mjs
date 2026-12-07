// F4-4: 아이콘과 알림 단계 이름 자동 검사. 그림(일정 종류 이모지, 위험도 게이지)은 늘 글자와 같이 쓰고 스크린 리더엔 숨긴다(이모지는 index.css에서 CSS로 그린다). 알림 단계 글자('위기 응답', '확인 권장')는 labels.ts 한 곳에서 온다.
// 학생 목록 표가 글자로만 알리는지(F18-g부터 게이지 없음, F22-c에서 검사를 맞춤), 달력 칸 이름의 '지난 일정 N건', 헤더 '알림' 버튼(위기 응답이면 수 배지 점토색)이 서버 값과 맞는지 본다. seed 바로 뒤의 서버에서 돌린다(확인 안 한 위기 응답 알림이 있어야 한다).
// 환경변수: BASE · EDGE · PROFILE · DEMO_PASSWORD (scenario.mjs와 같음)
import { spawn } from "node:child_process"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join, resolve } from "node:path"
import ts from "typescript" // .tsx를 읽는 데만 — 빌드(tsc)에 쓰는 devDependencies 그대로
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9365, BASE = process.env.BASE || "http://localhost:5173", PROFILE = resolve(process.env.PROFILE || "e2e/profiles/icons") // 절대 경로로 — 상대 경로를 주면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!"
const SRC = new URL("../src/", import.meta.url)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

let passed = 0, total = 0
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail !== "" ? `  — ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`) }

// ── 정적 검사 (TypeScript 파서로 — 주석은 보지 않는다)
const LEVEL_WORDS = ["위기 응답", "확인 권장"]
const KIND_EMOJI = ["👤", "👪", "📋", "👥"] // 일정 종류 이모지 — index.css의 .kind-emoji[data-kind] 한 곳에서만 정한다(소스엔 없다)
const SVG_FILES = ["components/AssessmentSheet.tsx", "components/Icon.tsx", "components/TrendChart.tsx", "pages/AssessTakePage.tsx", "pages/PaperEntryPage.tsx"] // 위험도 게이지 · 그래프 · 검사 모드 자물쇠 · 검사지 귀퉁이 표식 격자 · 사진 위 읽은 표시 테(F8 — 아이콘이 아니라 그림)
function sourceFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? sourceFiles(path) : /\.tsx?$/.test(name) ? [path] : []
  })
}
const srcDir = decodeURIComponent(SRC.pathname).replace(/^\/([A-Za-z]:)/, "$1")
const svgElsewhere = [], iconProblems = [], wordsElsewhere = [], orderProblems = []
const labelValues = {} // labels.ts: 이름 → 값 목록
// 학생을 부르는 글의 순서 (F25-b, 결정 143): 이름이 앞, 자리(학년-반-번호)가 뒤. 소스에서 자리 바로 뒤에 이름을 이어 쓴 곳이 없어야 한다
const CODE_THEN_NAME = /display_code\}\s*\$?\{[^{}]*\bname\}/
for (const file of sourceFiles(srcDir)) {
  const rel = file.slice(srcDir.length).replace(/\\/g, "/")
  const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const where = (node) => `${rel}:${source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1}`
  const visit = (node) => {
    if ((ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node))) {
      const tag = node.tagName.getText(source)
      const attr = (name) => node.attributes.properties.find((one) => ts.isJsxAttribute(one) && one.name.getText(source) === name)?.initializer
      if (tag === "svg" && !SVG_FILES.includes(rel)) svgElsewhere.push(where(node))
      if (rel === "components/Icon.tsx") {
        if ((tag === "svg" || tag === "span") && attr("aria-hidden")?.text !== "true") iconProblems.push(`${where(node)} aria-hidden 없음`)
        if (tag === "title") iconProblems.push(`${where(node)} <title>`)
        for (const name of ["fill", "stroke", "color"]) {
          const value = attr(name)
          if (value && !(ts.isStringLiteral(value) && ["currentColor", "none"].includes(value.text))) iconProblems.push(`${where(node)} ${name} 색 값`)
        }
        if (attr("style")) iconProblems.push(`${where(node)} style`)
      }
    }
    // 글 조각(`${a.display_code} ${a.name}`)과 화면 조각({a.display_code} {a.name})에서 자리 다음에 이름이 오는 곳
    if (ts.isTemplateExpression(node) && CODE_THEN_NAME.test(node.getText(source))) orderProblems.push(where(node))
    if (ts.isJsxElement(node) || ts.isJsxFragment(node)) {
      const flat = node.children.map((child) => ts.isJsxExpression(child) ? `{${child.expression?.getText(source) ?? ""}}` : ts.isJsxText(child) ? child.text : "<>").join("")
      if (CODE_THEN_NAME.test(flat)) orderProblems.push(where(node))
    }
    const text = ts.isStringLiteralLike(node) || ts.isTemplateLiteralToken(node) || ts.isJsxText(node) ? node.text : null
    if (text !== null && rel !== "labels.ts" && LEVEL_WORDS.some((word) => text.includes(word))) wordsElsewhere.push(where(node))
    if (text !== null && KIND_EMOJI.some((emoji) => text.includes(emoji))) svgElsewhere.push(`${where(node)} 이모지`)
    if (rel === "labels.ts" && ts.isVariableDeclaration(node) && node.initializer && ts.isObjectLiteralExpression(node.initializer)) {
      labelValues[node.name.getText(source)] = node.initializer.properties.filter(ts.isPropertyAssignment).map((one) => ts.isStringLiteralLike(one.initializer) ? one.initializer.text : null)
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
}
check(`소스: <svg>는 ${SVG_FILES.join(" · ")}에만, 일정 종류 이모지는 소스에 없음(index.css 한 곳)`, svgElsewhere.length === 0, svgElsewhere.join(" "))
check("Icon.tsx: 그림(svg · 이모지 칸)은 모두 aria-hidden, <title> · 색 값 · style 없음(currentColor · none만)", iconProblems.length === 0, iconProblems.join(" | "))
check("알림 단계 글자('위기 응답' · '확인 권장')는 labels.ts에만", wordsElsewhere.length === 0, wordsElsewhere.join(" "))
check("소스: 학생을 부르는 글에서 자리(학년-반-번호) 바로 뒤에 이름을 이어 쓴 곳이 없다(이름이 앞)", orderProblems.length === 0, orderProblems.join(" "))
const alertWords = labelValues.ALERT_LEVEL_LABEL ?? [], riskWords = labelValues.RISK_LABEL ?? []
check("ALERT_LEVEL_LABEL과 RISK_LABEL의 글자가 겹치지 않는다", alertWords.length === 2 && riskWords.length === 4 && !alertWords.some((word) => riskWords.includes(word)), { alertWords, riskWords })

// ── 브라우저
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((resolve) => { const n = ++id; pending.set(n, resolve); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 100) { if (await evaluate(expr)) return true; await sleep(100) } return false }
async function go(url) { await send("Page.navigate", { url }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(400) }
const fill = (selector, value) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
const api = (path) => evaluate(`fetch(${JSON.stringify(path)}, { headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }).then((r) => r.json())`)

// 그림마다: 낭독기엔 숨기고(aria-hidden) 같은 부모에 글자가 있다 — 위험도 게이지와 일정 종류 이모지.
// 이모지 칸은 글자 내용이 비어 있고(CSS ::before로 그린다) 아는 종류엔 그려진 이모지가, 기타엔 빈자리만 있다
const MARK_AUDIT = `(() => {
  const marks = [...document.querySelectorAll('svg.risk-gauge, .kind-emoji')]
  const drawn = (mark) => getComputedStyle(mark, '::before').content
  const bad = marks.filter((mark) => mark.getAttribute('aria-hidden') !== 'true' || !mark.parentElement.textContent.trim()
    || (mark.matches('.kind-emoji') && (mark.textContent !== '' || (mark.dataset.kind === 'other' ? !['none', 'normal'].includes(drawn(mark)) : !/^".+"$/.test(drawn(mark))))))
    .map((mark) => (mark.dataset.kind ?? mark.parentElement.className) + ' ' + (mark.matches('.kind-emoji') ? drawn(mark) : ''))
  return { count: marks.length, kinds: [...new Set(marks.filter((mark) => mark.matches('.kind-emoji')).map((mark) => mark.dataset.kind + ' ' + drawn(mark)))], bad }
})()`
// 화면에 보이는 학생 표기 (F25-b, 결정 143): 자리(학년-반-번호)가 든 굵은 글자, 링크, 고른 학생의 이름표를 모아 '이름 자리' 순인지 본다.
// 자리만 따로 적는 칸(학생 목록 표, 머리의 옅은 자리 글자)은 이름과 한 글자가 아니라 여기에 잡히지 않는다
const LABEL_AUDIT = `(() => {
  const SEAT = /[0-9]-[0-9]{1,2}-[0-9]{2}/, NAME_FIRST = /^[^0-9 ]+ [0-9]-[0-9]{1,2}-[0-9]{2}$/
  const seen = (el) => { const q = el.getBoundingClientRect(); return q.width > 0 && q.height > 0 }
  const texts = [...document.querySelectorAll('.schedule-who b, .alert-item b, .crisis-band b, .crisis-band-student, .result-student, .choice-name, .pick-name, .transcript-head a, .schedule-form-student b')]
    .filter(seen).map((el) => el.textContent.trim()).filter((text) => SEAT.test(text))
  return { count: texts.length, bad: texts.filter((text) => !NAME_FIRST.test(text)) }
})()`
const labelRows = []
async function auditLabels(screen) { const r = await evaluate(LABEL_AUDIT); labelRows.push({ screen, count: r?.count ?? 0, bad: r?.bad ?? ["no result"] }) }

async function auditMarks(screen) {
  const r = await evaluate(MARK_AUDIT)
  check(`${screen}: 그림 ${r?.count ?? "?"}개 모두 aria-hidden · 글자와 같이, 이모지는 CSS로(${r?.kinds?.join(" · ") ?? "?"})`, !!r && r.count > 0 && r.bad.length === 0, r?.bad ?? "no result")
}

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다 — EDGE(${EDGE}) · PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Runtime.exceptionThrown") console.log("  [page exception]", JSON.stringify(m.params.exceptionDetails).slice(0, 300))
  })
  await send("Page.enable"); await send("Runtime.enable")
  await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
  await go(`${BASE}/login`); await waitFor("!!document.querySelector('input[type=email]')")
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await evaluate("document.querySelector('button[type=submit]').click()")
  check("로그인 → 홈", await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')", 15000))
  await sleep(600)

  // 홈: 게이지(진행 중 줄만, 막대 높이로 센 칸 수 = 위험도) · 알림 줄의 단계 글자 · 머리말 '알림' 단추(위기 응답이면 수 배지 점토색 · 이름에 수, 글자 뱃지 없음)
  await auditMarks("홈")
  await auditLabels("홈")
  // 홈 메모 줄의 삭제 버튼 (F25-a, 결정 139): 글자 '지우기' 대신 휴지통 그림 하나. 버튼의 이름(aria-label)과 마우스 설명(title)이 있고, 그림은 낭독기에 숨기며 CSS로 그린다
  const memoButtons = await evaluate(`[...document.querySelectorAll('.memo > button')].map((b) => { const icon = b.querySelector('.trash-icon'), q = b.getBoundingClientRect(); return {
    text: b.innerText.trim(), label: b.getAttribute('aria-label') ?? '', title: b.getAttribute('title') ?? '', hidden: icon ? icon.getAttribute('aria-hidden') : null,
    drawn: icon ? getComputedStyle(icon, '::before').content : null, w: Math.round(q.width), h: Math.round(q.height) } })`)
  check("홈 메모: 삭제 버튼은 휴지통 그림 하나(글자 없음), 이름과 마우스 설명이 있고 그림은 낭독기에 숨김", memoButtons.length > 0
    && memoButtons.every((b) => b.text === "" && b.label.startsWith("메모 삭제: ") && b.title === "삭제" && b.hidden === "true" && (b.drawn ?? "").length > 2 && b.drawn !== "none" && b.w === b.h), memoButtons)
  // 학생 목록 (F18-g, 결정 93): 다른 상담 도구의 내담자 목록처럼 여덟 칸의 글자 표다. 위험도 게이지와 이모지는 없고, 관심군과 자살위험은 종류마다 다른 글자로 알린다(색만으로 알리지 않는다)
  await go(`${BASE}/students`); await waitFor("document.querySelectorAll('.students .student-table tbody tr').length > 0"); await sleep(400)
  const table = await evaluate(`(() => { const t = document.querySelector('.students .student-table'); return {
    heads: [...t.querySelectorAll('thead th')].map((th) => th.textContent), marks: t.querySelectorAll('svg, .kind-emoji').length,
    flags: [...t.querySelectorAll('tbody .flag')].map((flag) => [flag.dataset.flag, flag.textContent]) } })()`)
  const HEADS = ["이름", "학년도", "학반번호", "성별", "정서행동특성검사", "자살위험", "마지막 상담일", "다음 일정"]
  check("학생 목록 표: 표 머리 여덟 칸 그대로, 그림(게이지, 이모지) 없이 글자로만", JSON.stringify(table?.heads) === JSON.stringify(HEADS) && table.marks === 0, { heads: table?.heads, marks: table?.marks })
  const FLAG_TEXT = { general: "일반관리군", priority: "우선관리군", suicide: "자살위험" }
  check("학생 목록 표: 관심군과 자살위험 표시는 종류마다 정해진 글자(색만으로 알리지 않는다)", (table?.flags.length ?? 0) > 0 && table.flags.every(([kind, text]) => FLAG_TEXT[kind] === text), table?.flags ?? "no result")
  const LEVEL = Object.fromEntries([["crisis", alertWords[0]], ["check", alertWords[1]]])
  // 알림 줄의 단계 글자: 홈엔 알림 내역이 없으니(결정 60) 헤더 '알림' 창을 열어 본다
  await go(`${BASE}/`); await waitFor("!!document.querySelector('.dash-columns')"); await sleep(300)
  await evaluate("document.querySelector('.alerts-button').click()"); await waitFor("!!document.querySelector('.alerts-panel .alert-item')", 6000)
  const rows = await evaluate(`[...document.querySelectorAll('.alerts-panel .alert-item')].map((row) => [row.dataset.level, row.querySelector('.alert-when')?.textContent ?? ''])`)
  check("헤더 알림 창: 시각 줄이 단계 글자로 시작(위기 응답 · 확인 권장)", rows.length > 0 && rows.every(([level, when]) => when.startsWith(LEVEL[level])), rows)
  await auditLabels("알림 창")
  await evaluate("document.querySelector('.alerts-panel .modal-close')?.click()"); await sleep(200)
  const alerts = await api("/api/alerts/pending")
  const button = await evaluate(`(() => { const btn = document.querySelector('.alerts-button'), count = btn?.querySelector('.alerts-count')
    const probe = document.createElement('span'); probe.style.background = 'var(--clay)'; document.body.append(probe); const clay = getComputedStyle(probe).backgroundColor; probe.remove()
    return { label: btn?.getAttribute('aria-label') ?? '', crisis: btn?.dataset.crisis ?? null, clayCount: !!count && getComputedStyle(count).backgroundColor === clay, badges: btn ? btn.querySelectorAll('span:not(.nav-label)').length - (count ? 1 : 0) : -1 } })()`)
  check(`머리말 '알림' 단추: 미확인 위기 응답 ${alerts.crisis_unacked}건 → 수 배지 점토색 · 이름에 수, 글자 뱃지 없음`, button.badges === 0 && (alerts.crisis_unacked > 0
    ? button.crisis === "true" && button.clayCount && button.label.includes(`${LEVEL.crisis} ${alerts.crisis_unacked}건`)
    : button.crisis === "false" && !button.clayCount && !button.label.includes(LEVEL.crisis)), button)

  // 월간 일정: 칸 줄마다 종류 이모지(기타는 빈칸), 날짜 칸 이름의 '지난 일정 N건' = 서버 일정으로 센 지난 일정(날짜가 지났는데 예정 · 학생 일정) — 숨은 줄까지. 칸에 '!'는 없다
  await go(`${BASE}/schedule`); await waitFor("document.querySelectorAll('.calendar-cell').length > 27 && !document.body.textContent.includes('불러오는 중')")
  await auditMarks("월간 일정")
  const span = await evaluate(`[...document.querySelectorAll('.calendar-cell')].map((cell) => cell.dataset.day)`)
  const month = await api(`/api/schedule?from=${span[0]}&to=${span[span.length - 1]}`)
  const items = month.items ?? month
  const today = await evaluate("(() => { const d = new Date(Date.now() - new Date().getTimezoneOffset() * 60000); return d.toISOString().slice(0, 10) })()")
  const lateOf = (day) => items.filter((item) => item.starts_at.slice(0, 10) === day && item.status === "planned" && day < today && item.kind === "student").length
  const cells = await evaluate(`[...document.querySelectorAll('.calendar-cell')].map((cell) => ({ day: cell.dataset.day, label: cell.getAttribute('aria-label'), marks: cell.querySelectorAll('.calendar-date svg, .calendar-date span:not(.calendar-holiday)').length,
    lines: cell.querySelectorAll('.calendar-item').length, kinds: [...cell.querySelectorAll('.calendar-item')].filter((line) => line.querySelector(':scope > .kind-emoji')).length }))`)
  const wrong = cells.filter((cell) => { const late = lateOf(cell.day); return cell.marks > 0 || cell.label.includes(`지난 일정 ${late}건`) !== late > 0 || cell.kinds !== cell.lines })
  check(`월간 일정: 칸 이름의 '지난 일정 N건' = 지난 일정(${cells.filter((cell) => lateOf(cell.day) > 0).length}칸 — 숨은 줄까지), 날짜엔 표시 없음, 칸 줄마다 종류 이모지`, cells.length > 27 && cells.some((cell) => lateOf(cell.day) > 0) && wrong.length === 0, wrong)

  // 공휴일 (F25-c, 결정 144): 2026년 10월을 연다. 개천절(토요일), 그 대체 휴일(월요일), 한글날이 있는 달이다. 이름은 네이버 달력과 같게 적는다.
  // 공휴일 칸에는 날짜 숫자와 이름이 붉은 글자로 있고, 칸의 이름(낭독기)에도 그 이름이 있다. 다른 칸에는 표시가 없다.
  // 날짜 창을 열면 제목 옆에 그 이름이 있다. 위의 '날짜엔 표시 없음'은 공휴일 이름을 빼고 센다(경고 표시를 두지 않는다는 뜻이다)
  await go(`${BASE}/schedule?month=2026-10`); await waitFor("document.querySelectorAll('.calendar-cell[data-holiday=\"true\"]').length > 0", 6000)
  const holidayCells = await evaluate(`(() => { const probe = document.createElement('span'); probe.style.color = 'var(--holiday)'; document.body.append(probe); const red = getComputedStyle(probe).color; probe.remove()
    return [...document.querySelectorAll('.calendar-cell')].filter((cell) => cell.dataset.day.startsWith('2026-10')).map((cell) => { const name = cell.querySelector('.calendar-holiday'), date = cell.querySelector('.calendar-date')
      return { day: cell.dataset.day.slice(8), holiday: cell.dataset.holiday, name: name ? name.textContent : null, red: getComputedStyle(date).color === red && (!name || getComputedStyle(name).color === red), label: cell.getAttribute('aria-label') } }) })()`)
  const HOLIDAYS_2026_10 = { "03": ["개천절", "개천절"], "05": ["대체 휴일", "대체 휴일"], "09": ["한글날", "한글날"] }   // 날짜: [칸의 글자, 전체 이름]
  const holidayWrong = (holidayCells ?? []).filter((cell) => { const want = HOLIDAYS_2026_10[cell.day]
    return want ? !(cell.holiday === "true" && cell.name === want[0] && cell.red && cell.label.includes(`, ${want[1]}`)) : !(cell.holiday === "false" && cell.name === null && !cell.red) })
  await evaluate("document.querySelector('.calendar-cell[data-day=\"2026-10-05\"]')?.click()"); await waitFor("!!document.querySelector('#calendar-day-title')", 4000)
  const dayTitle = await evaluate("document.querySelector('#calendar-day-title')?.textContent ?? null")
  // 추석의 앞뒤 날(2026년 9월 24일과 26일)은 이름 없이 붉은 숫자만이고 칸의 이름(낭독기)에는 '공휴일'이 있다. 당일(25일)에만 '추석'이 있다
  await go(`${BASE}/schedule?month=2026-09`); await waitFor("document.querySelectorAll('.calendar-cell[data-holiday=\"true\"]').length > 0", 6000)
  const chuseok = await evaluate(`(() => { const probe = document.createElement('span'); probe.style.color = 'var(--holiday)'; document.body.append(probe); const red = getComputedStyle(probe).color; probe.remove()
    return ['24', '25', '26'].map((no) => { const cell = document.querySelector('.calendar-cell[data-day="2026-09-' + no + '"]'), name = cell ? cell.querySelector('.calendar-holiday') : null, date = cell ? cell.querySelector('.calendar-date') : null
      return { day: no, holiday: cell ? cell.dataset.holiday : null, name: name ? name.textContent : null, red: !!date && getComputedStyle(date).color === red, label: cell ? cell.getAttribute('aria-label') : '' } }) })()`)
  const chuseokOk = (chuseok ?? []).length === 3 && chuseok.every((cell) => cell.holiday === "true" && cell.red)
    && chuseok[0].name === null && chuseok[0].label.includes(", 공휴일") && chuseok[1].name === "추석" && chuseok[1].label.includes(", 추석") && chuseok[2].name === null && chuseok[2].label.includes(", 공휴일")
  check("월간 일정: 공휴일 칸에 붉은 숫자와 이름(2026년 10월의 개천절, 대체 휴일, 한글날), 칸의 이름과 날짜 창의 제목에도 그 이름, 다른 칸에는 표시 없음. 추석의 앞뒤 날은 이름 없이 붉은 숫자만",
    (holidayCells ?? []).length === 31 && holidayWrong.length === 0 && (dayTitle ?? "").endsWith(" 대체 휴일") && chuseokOk, { holidayWrong, dayTitle, chuseok })

  // 결과 화면(위기 응답 실시) · 케이스의 검사 이력과 추이: 단계 글자, 미확인이면 '미확인', 위기 회차 고리 수 = 위기 점 수
  const students = await api("/api/students")
  const haru = students.find((row) => row.display_code === "2-1-07")
  const runs = (await api(`/api/students/${haru.id}/runs`)).runs
  const crisisRun = runs.find((run) => run.alert_level === "crisis")
  await go(`${BASE}/runs/${crisisRun.id}`); await waitFor("!!document.querySelector('.result-flag')")
  await auditLabels("검사 결과")
  // 알림 줄 (F24-a, 결정 136): 단계와 확인 처리가 한 줄('위기 응답, 미확인'), 버튼은 줄 끝의 '확인' 하나. 확인한 줄은 '단계, 누가 확인, 언제'이고 버튼이 없다
  const result = await evaluate(`({ flag: document.querySelector('.result-flag')?.textContent, levels: [...document.querySelectorAll('.result-alerts li')].map((li) => [li.dataset.level, li.querySelector('.result-alert-level')?.textContent ?? '', li.querySelector('.result-alert-ack')?.textContent ?? '', [...li.querySelectorAll('button, a')].map((el) => el.innerText.trim()).join(), li.lastElementChild.classList.contains('ack-button')]) })`)
  check("결과 화면: 머리 표시, 알림 줄은 '단계, 미확인'과 줄 끝의 '확인' 버튼 하나(확인한 줄은 버튼 없이 누가 언제 확인했는지)", result.flag === LEVEL.crisis && result.levels.length > 0
    && result.levels.every(([level, text, ack, buttons, last]) => text.startsWith(LEVEL[level]) && text.endsWith(`, ${ack}`)
      && (ack === "미확인" ? buttons === "확인" && last : ack.includes("확인,") && buttons === "" && !last)), result)
  await go(`${BASE}/cases/${haru.latest_case.id}`); await waitFor("!!document.querySelector('.history-title') && !!document.querySelector('.trend-chart')")
  const history = await evaluate(`({ notes: [...document.querySelectorAll('.history-note [data-level]')].map((note) => [note.dataset.level, note.textContent]),
    dots: document.querySelectorAll('.trend-point[data-crisis="true"]').length, rings: document.querySelectorAll('.trend-point[data-crisis="true"] .trend-ring').length, allRings: document.querySelectorAll('.trend-ring').length })`)
  check("케이스 검사 이력: 비고의 단계 글자", history.notes.length > 0 && history.notes.every(([level, text]) => text.endsWith(LEVEL[level])), history.notes)
  check("추이 그래프: 위기 응답 회차마다 바깥 고리(다른 점엔 없음)", history.dots > 0 && history.rings === history.dots && history.allRings === history.dots, history)

  // 축어록 화면의 돌아가기 (F25-a, 결정 141): 케이스 화면의 일지 줄에서 '축어록'으로 들어가고, 제목 위의 '← 돌아가기'로 그 케이스 화면에 돌아온다.
  // 전에는 이 화면에 돌아가기 버튼이 없어 위쪽의 작은 학생 이름 링크가 유일한 길이었다
  const casePath = `/cases/${haru.latest_case.id}`
  await evaluate("document.querySelector('.note .note-transcript')?.click()")
  const onTranscript = await waitFor("location.pathname.endsWith('/transcript') && !!document.querySelector('.transcript-page h2')", 6000)
  await auditLabels("축어록")
  const backText = await evaluate("document.querySelector('.transcript-page > .link-button:first-child')?.innerText.trim() ?? null")
  await evaluate("document.querySelector('.transcript-page > .link-button:first-child')?.click()")
  const returned = await waitFor(`location.pathname === '${casePath}'`, 6000)
  check("축어록 화면: 제목 위에 '← 돌아가기'가 있고, 누르면 들어온 케이스 화면으로 돌아간다", onTranscript && backText === "← 돌아가기" && returned, { onTranscript, backText, path: await evaluate("location.pathname") })
  // 학생 표기의 순서 (F25-b, 결정 143): 들른 화면마다 모은 것을 한 번에 판정한다. 네 화면 모두에서 표기를 하나 이상 봤어야 한다
  check("화면의 학생 표기는 이름이 앞, 자리(학년-반-번호)가 뒤(홈, 알림 창, 검사 결과, 축어록)", labelRows.length === 4 && labelRows.every((row) => row.count > 0 && row.bad.length === 0), labelRows)

  console.log(`\n${passed}/${total} checks passed`)
} catch (err) {
  console.error("ERROR", err)
  process.exitCode = 1
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? (passed === total ? 0 : 1)) }
