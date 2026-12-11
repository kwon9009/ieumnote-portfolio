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

  // 검사 고르기 (F25-h, 결정 147): 검사 시작과 학급 실시의 '2. 검사'가 주제마다 묶여 있고, 고를 것이 열 개가 되면 찾기 칸이 생긴다.
  // 묶음마다 role="group"이고 이름(aria-labelledby)이 그 주제 글자다. 작은 글자에는 주제가 없다(묶음의 이름에 있다)
  const CHOICES = `(() => { const box = document.querySelector('.assess-start-columns fieldset') ?? document.querySelector('.assess-start fieldset:last-of-type')
    const groups = [...document.querySelectorAll('.assess-start .choice-group')].map((g) => { const title = g.querySelector('.choice-group-title')
      return { title: title?.textContent ?? null, named: g.getAttribute('role') === 'group' && !!title && g.getAttribute('aria-labelledby') === title.id,
        names: [...g.querySelectorAll('.choice-name')].map((el) => el.textContent.trim()), metas: [...g.querySelectorAll('.choice-meta')].map((el) => el.firstChild?.textContent ?? '') } })
    return { groups, search: !!document.querySelector('.assess-start .choice-search'), radios: document.querySelectorAll('.assess-start .choice-group input[type=radio][name=assessment]').length,
      loose: document.querySelectorAll('.assess-start-columns fieldset:first-of-type .choice').length - document.querySelectorAll('.assess-start-columns fieldset:first-of-type .choice-group .choice').length,
      empty: [...document.querySelectorAll('.assess-start .muted')].map((el) => el.textContent.trim()), picked: document.querySelector('.assess-start .choice-group input:checked')?.value ?? null, box: !!box } })()`
  const titles = (c) => c.groups.map((g) => `${g.title}: ${g.names.join(", ")}`)
  const TOPICS = ["우울", "불안", "외상", "자살 위험"]
  await go(`${BASE}/assess`); await waitFor("document.querySelectorAll('.assess-start .choice-group').length > 0", 8000); await sleep(300)
  const startChoices = await evaluate(CHOICES)
  await go(`${BASE}/assess/class`); await waitFor("document.querySelectorAll('.assess-start .choice-group').length > 0", 8000); await sleep(300)
  const classChoices = await evaluate(CHOICES)
  const WANT_START = ["우울: PHQ-9, PHQ-A", "불안: GAD-7", "외상: CATS-2, PC-PTSD-5", "자살 위험: P4 Screener", "그림검사: HTP 그림검사, KFD 그림검사"]
  const WANT_CLASS = ["우울: PHQ-9, PHQ-A", "불안: GAD-7", "외상: CATS-2"]
  const noTopic = (c) => c.groups.every((g) => g.metas.every((meta) => !TOPICS.some((topic) => meta.includes(topic))))
  check("검사 고르기: 개인 검사와 학급 검사 화면의 검사가 주제마다 묶여 있다(우울, 불안, 외상, 자살 위험, 그림검사 순). 묶음마다 이름이 있고, 여덟 개일 때는 찾기 칸이 없다",
    JSON.stringify(titles(startChoices)) === JSON.stringify(WANT_START) && JSON.stringify(titles(classChoices)) === JSON.stringify(WANT_CLASS)
    && [startChoices, classChoices].every((c) => c.groups.every((g) => g.named) && c.loose === 0 && !c.search && noTopic(c)) && startChoices.radios === 8 && classChoices.radios === 4,
    { start: titles(startChoices), class: titles(classChoices), named: startChoices.groups.map((g) => g.named), loose: [startChoices.loose, classChoices.loose], search: [startChoices.search, classChoices.search], metas: startChoices.groups.map((g) => g.metas) })
  // 검사를 둘 등록해 열 개로 만든다(하나는 주제 '정서', 하나는 주제 없음). 끝나면 사용 중지로 돌려 목록에서 뺀다(등록한 검사는 지울 수 없다)
  const send2 = (method, path, body) => evaluate(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }, body: ${JSON.stringify(JSON.stringify(body))} }).then(async (r) => ({ status: r.status, body: await r.json().catch(() => null) }))`)
  const stamp = String(Date.now()).slice(-6)
  const registryBody = (name, topic) => ({ name, topic, target: "중학생", minutes: 2, instruction: "지난 한 주를 떠올리며 고르세요.",
    scale: [{ value: 0, label: "아니다" }, { value: 1, label: "그렇다" }], items: [{ text: "요즘 잠을 잘 잤다", reverse: false, crisis_min: null }, { text: "이유 없이 불안했다", reverse: false, crisis_min: null }],
    bands: [{ min: 0, max: 0, label: "낮음", guidance: "관찰" }, { min: 1, max: 2, label: "높음", guidance: "상담 개입 검토" }], cutoff: 1, cutoff_note: "화면 검사용",
    missing: { method: "none" }, license: { source: "own", basis: "화면 검사용 설문", confirmed: true }, visibility: "private", status: "active" })
  const madeTests = []
  for (const [name, topic] of [[`정서 살핌 ${stamp}`, "정서"], [`주제 없는 설문 ${stamp}`, null]]) { const made = await send2("POST", "/api/assessments/registry", registryBody(name, topic)); madeTests.push({ status: made.status, id: made.body?.id, name, topic }) }
  const type = async (text) => { await fill(".assess-start .choice-search", text); await sleep(250) }
  let ten = null, onlyAnxiety = null, keptPick = null, nothing = null
  try {
    await go(`${BASE}/assess`); await waitFor("!!document.querySelector('.assess-start .choice-search')", 8000); await sleep(300)
    ten = await evaluate(CHOICES)
    await type("불안"); onlyAnxiety = await evaluate(CHOICES)
    await evaluate("document.querySelector('.assess-start .choice-group input[value=\"gad_7\"]').click()"); await type("우울"); keptPick = await evaluate(CHOICES)
    await type("없는검사이름"); nothing = await evaluate(CHOICES)
  } finally {
    for (const one of madeTests) if (one.id) one.retired = (await send2("PUT", `/api/assessments/registry/${one.id}`, { ...registryBody(one.name, one.topic), status: "retired" })).status
  }
  check("검사 고르기: 고를 것이 열 개가 되면 찾기 칸이 생긴다. 주제를 치면 그 묶음만 남고(고른 검사는 맞지 않아도 남는다), 맞는 것이 없으면 그렇게 알린다. 등록한 검사는 제 주제나 '기타' 묶음에 든다",
    madeTests.every((one) => one.status === 201 && one.retired === 200) && !!ten && ten.search && ten.radios === 10
    && JSON.stringify(ten.groups.map((g) => g.title)) === JSON.stringify(["우울", "불안", "외상", "자살 위험", "정서", "기타", "그림검사"])
    && JSON.stringify(titles(onlyAnxiety)) === JSON.stringify(["불안: GAD-7"]) && JSON.stringify(titles(keptPick)) === JSON.stringify(["우울: PHQ-9, PHQ-A", "불안: GAD-7"]) && keptPick.picked === "gad_7"
    && JSON.stringify(titles(nothing)) === JSON.stringify(["불안: GAD-7"]) && nothing.empty.includes("찾는 검사가 없습니다."),
    { made: madeTests, ten: ten && [ten.search, ten.radios, ten.groups.map((g) => g.title)], anxiety: onlyAnxiety && titles(onlyAnxiety), kept: keptPick && [titles(keptPick), keptPick.picked], nothing: nothing && [titles(nothing), nothing.empty] })

  // 왼쪽 메뉴 (F25-f, 결정 146): 링크와 묶음(학생, 검사, 서류) 두 단계. 창 크기를 바꿔 가며 보고, 이 브라우저에 기억한 값(메뉴 접기, 접은 묶음)은 볼 때마다 지운다.
  // 이 검사가 파일의 맨 끝이다(창 크기와 터치 환경을 바꾼 채로 끝난다)
  const size = async (width, height) => { await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false }); await sleep(250) }
  const fresh = async (path) => { await evaluate("localStorage.removeItem('ieumnote.nav'); localStorage.removeItem('ieumnote.navgroups')"); await go(`${BASE}${path}`); await waitFor("!!document.querySelector('.app-nav')"); await sleep(400) }
  const MENU = `(() => {
    const seen = (el) => { const q = el.getBoundingClientRect(); return q.width > 0 && q.height > 0 }
    const nav = document.querySelector('.app-nav')
    const tops = [...nav.querySelectorAll(':scope > ul > li')].map((li) => { const head = li.querySelector(':scope > .nav-group-head'), sub = li.querySelector(':scope > ul')
      return head ? { group: head.textContent.trim(), key: head.dataset.nav, expanded: head.getAttribute('aria-expanded'), on: head.dataset.current, hidden: sub.hidden, height: Math.round(head.getBoundingClientRect().height),
        items: [...sub.querySelectorAll('a')].map((a) => a.textContent.trim()), shown: [...sub.querySelectorAll('a')].filter(seen).length } : { link: li.querySelector(':scope > a').textContent.trim() } })
    const fly = nav.querySelector('.nav-flyout'), box = fly ? fly.getBoundingClientRect() : null
    return { path: location.pathname + location.search, shell: document.querySelector('.app-shell').dataset.nav, tops, current: [...nav.querySelectorAll('a[aria-current="page"]')].map((a) => a.textContent.trim()),
      active: [...nav.querySelectorAll('a.active')].map((a) => a.textContent.trim()), scroll: nav.scrollHeight - nav.clientHeight, saved: localStorage.getItem('ieumnote.navgroups'), focus: document.activeElement?.dataset?.nav ?? null,
      fly: fly ? { fixed: getComputedStyle(fly).position === 'fixed', left: Math.round(box.left), navRight: Math.round(document.querySelector('.app-header').getBoundingClientRect().right), bottom: Math.round(box.bottom), win: innerHeight,
        links: [...fly.querySelectorAll('a')].filter(seen).map((a) => a.innerText.trim()), heights: [...fly.querySelectorAll('a')].map((a) => Math.round(a.getBoundingClientRect().height)) } : null }
  })()`
  const menu = () => evaluate(MENU)
  const group = (m, name) => m.tops.find((one) => one.group === name) ?? {}
  const pressHead = async (key) => { await evaluate(`document.querySelector('.nav-group-head[data-nav="${key}"]').click()`); await sleep(300) }
  const pressLink = async (scope, text) => { await evaluate(`[...document.querySelectorAll(${JSON.stringify(scope)})].find((a) => a.textContent.trim() === ${JSON.stringify(text)}).click()`); await sleep(700) }
  const NAV_ITEMS = { 학생: ["학생 목록", "학생 등록"], 검사: ["개인 검사", "학급 검사", "외부 검사 결과", "검사 관리"], 서류: ["나이스 업로드", "상담관리대장", "상담기록과 확인서", "검사 결과", "실적 집계"] }
  const NAV_SHAPE = JSON.stringify([{ link: "홈" }, { link: "일정" }, ...Object.entries(NAV_ITEMS).map(([name, items]) => ({ group: name, items })), { link: "설정" }])
  const shape = (m) => JSON.stringify(m.tops.map((one) => (one.group ? { group: one.group, items: one.items } : { link: one.link })))
  const open = (m, name) => { const one = group(m, name); return one.expanded === "true" && one.hidden === false && one.shown === NAV_ITEMS[name].length }
  const shut = (m, name) => { const one = group(m, name); return one.expanded === "false" && one.hidden === true && one.shown === 0 }

  await size(1440, 960); await fresh("/")
  const roomy = await menu()
  check("왼쪽 메뉴: 링크와 묶음 두 단계(홈, 일정, 학생, 검사, 서류, 설정). 넉넉한 창(1440x960)에서는 모두 펼쳐져 있고 메뉴가 굴러가지 않는다. 지금 화면의 링크 하나에만 aria-current",
    roomy.shell === "open" && shape(roomy) === NAV_SHAPE && Object.keys(NAV_ITEMS).every((name) => open(roomy, name)) && roomy.scroll <= 0 && JSON.stringify(roomy.current) === '["홈"]' && JSON.stringify(roomy.active) === '["홈"]', roomy)

  // 화면 제목은 누른 메뉴의 이름과 같다 (F25-w, 결정 161). 근거: 미국 보건복지부 웹 지침 10:5 "Make the link text consistent with the title or headings on the destination (i.e., target) page."
  // 홈과 일정만 다르다: 홈의 제목은 '오늘의 상담 노트', 일정의 제목은 보고 있는 달이다(둘은 그대로 두었다).
  // 서류 묶음은 메뉴의 줄마다 화면 하나다. 메뉴와 같은 서류들을 다시 늘어놓던 탭 줄은 없고, 서류가 둘인 '상담기록과 확인서'에만 둘 사이를 고르는 버튼 줄이 있다
  // 제목이나 고른 버튼과 같은 이름의 소제목(h3)이 그 아래에 다시 나오지도 않는다(again): 전에는 서류마다 소제목이 그 서류의 이름이었다.
  // 서류 화면에서는 그 이름으로 시작하는 소제목도 같은 것으로 본다(나이스 업로드의 옛 소제목은 '나이스 업로드 파일'이었다). 서류 미리 보기의 제목(h4)은 인쇄할 서류의 제목이라 보지 않는다
  const HEAD = `(() => { const main = document.querySelector('.app-main'), h2 = main.querySelector('h2')?.textContent.trim() ?? null, pressed = main.querySelector('.export-tabs [aria-pressed="true"]')?.textContent.trim() ?? null
    return { path: location.pathname + location.search, h2, pressed, tabs: [...main.querySelectorAll('.export-tabs button')].map((b) => b.textContent.trim()),
      again: [...main.querySelectorAll('h3')].map((h) => h.textContent.trim()).filter((text) => text === h2 || text === pressed || (!!main.querySelector('.exports') && [h2, pressed].some((name) => name && text.startsWith(name)))) } })()`
  const heads = {}
  for (const label of ["홈", "일정", ...Object.values(NAV_ITEMS).flat(), "설정"]) {
    await pressLink(".app-nav a", label); await waitFor("!!document.querySelector('.app-main h2')", 4000)
    heads[label] = await evaluate(HEAD)
  }
  await pressLink(".app-nav a", "상담기록과 확인서"); await waitFor("!!document.querySelector('.export-tabs')", 4000)
  await pressLink(".export-tabs button", "상담 사실 확인서")
  const certificate = { ...(await evaluate(HEAD)), current: (await menu()).current }
  const OWN_TITLE = { 홈: (h2) => h2 === "오늘의 상담 노트", 일정: (h2) => /^\d{4}년 \d{1,2}월$/.test(h2 ?? "") }
  const PAIR = ["학생별 상담기록", "상담 사실 확인서"]
  const misnamed = Object.entries(heads).filter(([label, one]) => !(OWN_TITLE[label] ? OWN_TITLE[label](one.h2) : one.h2 === label)).map(([label, one]) => `${label}: ${one.h2}`)
  const doubled = Object.entries(heads).filter(([label, one]) => JSON.stringify(one.tabs) !== JSON.stringify(label === "상담기록과 확인서" ? PAIR : [])).map(([label, one]) => `${label}: ${one.tabs.join(", ")}`)
  const repeated = [...Object.entries(heads), ["상담 사실 확인서", certificate]].filter(([, one]) => one.again.length > 0).map(([label, one]) => `${label}: ${one.again.join(", ")}`)
  check("화면 제목이 누른 메뉴의 이름과 같다(홈은 '오늘의 상담 노트', 일정은 보고 있는 달). 서류 화면에는 메뉴와 겹치는 탭 줄이 없고, '상담기록과 확인서'에서만 서류 둘 사이를 고른다(확인서를 골라도 제목과 켜진 메뉴는 그대로). 같은 이름의 소제목이 그 아래에 다시 나오지 않는다",
    misnamed.length === 0 && doubled.length === 0 && repeated.length === 0 && heads["상담기록과 확인서"].pressed === PAIR[0] && certificate.path.startsWith("/exports?tab=certificate") && certificate.h2 === "상담기록과 확인서"
    && certificate.pressed === PAIR[1] && JSON.stringify(certificate.current) === '["상담기록과 확인서"]',
    { misnamed, doubled, repeated, record: heads["상담기록과 확인서"], certificate })

  // 서류 화면의 주소에 모르는 값이 오면 나이스 업로드로 열린다. 브라우저 탭의 글과 켜진 메뉴도 같아야 한다.
  // 전에는 객체에 원래 있는 이름(?tab=constructor)에서 탭의 글이 "function Object() …"였다 (F25-w에서 고침, pageTitle.ts)
  const odd = []
  for (const tab of ["zzz", "constructor"]) {
    await go(`${BASE}/exports?tab=${tab}`); await waitFor("!!document.querySelector('.app-main h2')", 4000); await sleep(300)
    odd.push({ tab, ...(await evaluate(HEAD)), title: await evaluate("document.title"), current: (await menu()).current })
  }
  check("서류 화면의 주소에 모르는 값이 오면(?tab=zzz, ?tab=constructor) 나이스 업로드로 열리고 브라우저 탭의 글과 켜진 메뉴도 나이스 업로드다",
    odd.every((one) => one.h2 === "나이스 업로드" && one.title === "나이스 업로드 - 이음노트" && one.tabs.length === 0 && JSON.stringify(one.current) === '["나이스 업로드"]'), odd)

  await size(1440, 810); await fresh("/")
  const low = await menu()
  check("왼쪽 메뉴: 낮은 창(1440x810)에서는 처음에 서류만 접혀 있고 메뉴가 굴러가지 않는다", open(low, "학생") && open(low, "검사") && shut(low, "서류") && low.scroll <= 0 && low.saved === null, low)

  // 접어 둔 묶음(서류)의 화면에 주소로 들어가면 펼쳐지고, 메뉴로 다른 묶음에 가면 다시 접힌다. '상담기록과 확인서'의 확인서나 안쪽 화면도 제 메뉴가 켜진다
  await go(`${BASE}/exports?tab=certificate`); await waitFor("!!document.querySelector('.export-tabs')"); await sleep(400)
  const inDocs = await menu()
  await pressLink(".app-nav a", "학생 목록")
  const inStudents = await menu()
  await go(`${BASE}${casePath}`); await waitFor("!!document.querySelector('.history-title')"); await sleep(300)
  const inCase = await menu()
  await pressLink(".app-nav a", "학급 검사")
  const inClass = await menu()
  check("왼쪽 메뉴: 접어 둔 묶음의 화면에 들어가면 펼쳐지고 나가면 다시 접힌다. '상담기록과 확인서'의 확인서와 안쪽 화면(케이스)도 제 메뉴가 켜진다",
    open(inDocs, "서류") && JSON.stringify(inDocs.current) === '["상담기록과 확인서"]' && inStudents.path === "/students" && shut(inStudents, "서류") && JSON.stringify(inStudents.current) === '["학생 목록"]'
    && JSON.stringify(inCase.current) === '["학생 목록"]' && inClass.path === "/assess/class" && JSON.stringify(inClass.current) === '["학급 검사"]',
    { inDocs: [inDocs.current, group(inDocs, "서류")], inStudents: [inStudents.path, inStudents.current, group(inStudents, "서류")], inCase: inCase.current, inClass: [inClass.path, inClass.current] })

  // 지금 화면이 든 묶음을 접으면 링크가 숨고(보조 기술도 닿지 않는다) 이름 줄이 켜진다. 접은 묶음은 이 브라우저에 기억한다
  await pressHead("tests")
  const folded = await menu()
  await pressHead("tests")
  const unfolded = await menu()
  check("왼쪽 메뉴: 묶음의 이름을 누르면 접히고(링크는 숨고, 지금 화면이 그 안이면 이름 줄이 켜진다) 다시 누르면 펴진다. 접은 묶음을 기억한다",
    shut(folded, "검사") && group(folded, "검사").on === "true" && JSON.parse(folded.saved ?? "[]").includes("tests") && open(unfolded, "검사") && group(unfolded, "검사").on === "false" && !JSON.parse(unfolded.saved ?? "[]").includes("tests"),
    { folded: [group(folded, "검사"), folded.saved], unfolded: [group(unfolded, "검사"), unfolded.saved] })

  // 접힌 메뉴(그림만): 묶음의 그림을 누르면 하위 메뉴가 옆에 창으로 뜬다. Esc로 닫히면 초점이 그 그림으로 돌아가고, 창의 링크를 누르면 그 화면으로 가며 창이 닫힌다
  await evaluate("document.querySelector('.nav-toggle').click()"); await sleep(300)
  await pressHead("tests")
  const flyOpen = await menu()
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 }); await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 }); await sleep(300)
  const flyEsc = await menu()
  await pressHead("docs"); await pressLink(".nav-flyout a", "실적 집계")
  const flyGone = await menu()
  await pressHead("docs"); await pressLink(".nav-flyout a", "검사 결과")   // 같은 화면의 다른 탭: 주소의 앞부분이 그대로여도 창이 닫혀야 한다
  const flySame = await menu()
  check("왼쪽 메뉴: 접힌 메뉴에서 묶음의 그림을 누르면 하위 메뉴가 옆에 창으로 뜨고(글자가 보인다), Esc로 닫히면 초점이 그 그림으로 돌아가며, 창의 링크를 누르면 그 화면으로 가고 창이 닫힌다",
    flyOpen.shell === "closed" && !!flyOpen.fly && flyOpen.fly.fixed && flyOpen.fly.left >= flyOpen.fly.navRight && flyOpen.fly.bottom <= flyOpen.fly.win && JSON.stringify(flyOpen.fly.links) === JSON.stringify(NAV_ITEMS["검사"])
    && group(flyOpen, "검사").expanded === "true" && flyEsc.fly === null && flyEsc.focus === "tests" && flyGone.path === "/exports?tab=summary" && flyGone.fly === null && group(flyGone, "서류").on === "true"
    && flySame.path === "/exports?tab=results" && flySame.fly === null,
    { flyOpen: flyOpen.fly, esc: [flyEsc.fly, flyEsc.focus], gone: [flyGone.path, flyGone.fly, group(flyGone, "서류").on], same: [flySame.path, flySame.fly] })

  // 메뉴가 넘치는 낮은 창(노트북 높이): 지금 화면의 묶음이 메뉴 안에 보이게 메뉴가 굴러가 있어야 한다 (F25-w, NavMenu.tsx의 reveal).
  // 서류 화면의 탭 줄을 없앤 뒤로는 메뉴가 서류 사이를 오가는 하나뿐인 길이다. 고치기 전에는 이 창에서 서류의 줄 다섯이 모두 메뉴 아래로 숨어 있었다.
  // 화면 자체는 굴러가지 않아야 하고(page), 넘치지 않는데 굴리지도 않아야 한다(홈에서는 굴린 자리가 0). 묶음의 이름 줄을 눌러 펼쳐도 그 아래 줄들이 보여야 한다
  const INSIDE = `(() => { const nav = document.querySelector('.app-nav'), frame = nav.getBoundingClientRect()
    const inside = (el) => { const q = el.getBoundingClientRect(); return q.height > 0 && q.top >= frame.top - 1 && q.bottom <= frame.bottom + 1 }
    const head = nav.querySelector('.nav-group-head[data-nav="docs"]')
    return { path: location.pathname + location.search, over: nav.scrollHeight - nav.clientHeight, at: Math.round(nav.scrollTop), page: Math.round(scrollY), head: inside(head),
      rows: [...head.parentElement.querySelectorAll('a')].filter(inside).map((a) => a.textContent.trim()), current: [...nav.querySelectorAll('a[aria-current="page"]')].map((a) => [a.textContent.trim(), inside(a)]) } })()`
  await size(1440, 650); await fresh("/exports?tab=ledger")
  const lowDocs = await evaluate(INSIDE)
  await pressLink(".app-nav a", "실적 집계")
  const lowNext = await evaluate(INSIDE)
  await fresh("/")
  const lowHome = await evaluate(INSIDE)
  await pressHead("docs")
  const lowOpened = await evaluate(INSIDE)
  await fresh("/settings")
  const lowLast = await evaluate(INSIDE)
  const whole = (one) => one.head && JSON.stringify(one.rows) === JSON.stringify(NAV_ITEMS["서류"]) && one.page === 0
  check("왼쪽 메뉴: 메뉴가 넘치는 낮은 창(1440x650)에서 서류 화면에 주소로 들어오면 서류 묶음의 이름 줄과 줄 다섯이 메뉴 안에 보이고(화면은 굴러가지 않는다) 다른 서류로 옮겨도 그대로다. 홈에서는 메뉴가 굴러가 있지 않고, 서류를 눌러 펼치면 그 줄들이 보이며, 맨 아래의 설정 화면에서는 설정 줄이 보인다",
    lowDocs.over > 0 && whole(lowDocs) && lowNext.path === "/exports?tab=summary" && whole(lowNext) && JSON.stringify(lowNext.current) === '[["실적 집계",true]]'
    && lowHome.over > 0 && lowHome.at === 0 && lowHome.rows.length === 0 && JSON.stringify(lowHome.current) === '[["홈",true]]' && whole(lowOpened)
    && lowLast.over > 0 && JSON.stringify(lowLast.current) === '[["설정",true]]' && lowLast.page === 0,
    { lowDocs, lowNext, lowHome, lowOpened, lowLast })

  // 손가락으로 누르는 기기(태블릿 세로): 묶음의 그림과 하위 메뉴 창의 줄이 44px 이상
  await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 }); await size(820, 1180); await fresh("/")
  await pressHead("docs")
  const touch = await menu()
  check("왼쪽 메뉴: 손가락으로 누르는 기기에서는 처음에 접힌 메뉴이고, 묶음의 그림과 하위 메뉴 창의 줄이 44px 이상",
    touch.shell === "closed" && touch.tops.filter((one) => one.group).every((one) => one.height >= 44) && !!touch.fly && touch.fly.heights.length === 5 && touch.fly.heights.every((h) => h >= 44),
    { heads: touch.tops.filter((one) => one.group).map((one) => one.height), fly: touch.fly })
  await evaluate("localStorage.removeItem('ieumnote.nav'); localStorage.removeItem('ieumnote.navgroups')")

  console.log(`\n${passed}/${total} checks passed`)
} catch (err) {
  console.error("ERROR", err)
  process.exitCode = 1
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? (passed === total ? 0 : 1)) }
