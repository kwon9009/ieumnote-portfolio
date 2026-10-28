// F4-4: 아이콘 · 알림 단계 이름 지킴이 — 그림은 Icon.tsx 한 벌로 늘 글자와 같이(낭독기엔 숨김), 알림 단계 글자('위기 응답' · '확인 권장')는 labels.ts 한 곳에서,
// 위험도 게이지 · 달력 칸의 '!' · 머리말 '위기 응답' 뱃지가 서버 값과 맞는지 본다. 시연 데이터(seed)가 든 서버에서 — seed 바로 뒤(확인 안 한 위기 응답 알림이 있을 때).
// 환경변수: BASE · EDGE · PROFILE · DEMO_PASSWORD (scenario.mjs와 같음)
import { spawn } from "node:child_process"
import { readdirSync, readFileSync, statSync } from "node:fs"
import { join } from "node:path"
import ts from "typescript" // .tsx를 읽는 데만 — 빌드(tsc)에 쓰는 devDependencies 그대로
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9365, BASE = process.env.BASE || "http://localhost:5173", PROFILE = process.env.PROFILE || "e2e/profiles/icons"
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!"
const SRC = new URL("../src/", import.meta.url)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

let passed = 0, total = 0
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail !== "" ? `  — ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`) }

// ── 정적 검사 (TypeScript 파서로 — 주석은 보지 않는다)
const LEVEL_WORDS = ["위기 응답", "확인 권장"]
const SVG_FILES = ["components/Icon.tsx", "components/TrendChart.tsx", "pages/AssessTakePage.tsx"] // 아이콘 한 벌 · 그래프 · 검사 모드 자물쇠
function sourceFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? sourceFiles(path) : /\.tsx?$/.test(name) ? [path] : []
  })
}
const srcDir = decodeURIComponent(SRC.pathname).replace(/^\/([A-Za-z]:)/, "$1")
const svgElsewhere = [], iconProblems = [], wordsElsewhere = []
const labelValues = {} // labels.ts: 이름 → 값 목록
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
        if (tag === "svg" && attr("aria-hidden")?.text !== "true") iconProblems.push(`${where(node)} aria-hidden 없음`)
        if (tag === "title") iconProblems.push(`${where(node)} <title>`)
        for (const name of ["fill", "stroke", "color"]) {
          const value = attr(name)
          if (value && !(ts.isStringLiteral(value) && ["currentColor", "none"].includes(value.text))) iconProblems.push(`${where(node)} ${name} 색 값`)
        }
        if (attr("style")) iconProblems.push(`${where(node)} style`)
      }
    }
    const text = ts.isStringLiteralLike(node) || ts.isTemplateLiteralToken(node) || ts.isJsxText(node) ? node.text : null
    if (text !== null && rel !== "labels.ts" && LEVEL_WORDS.some((word) => text.includes(word))) wordsElsewhere.push(where(node))
    if (rel === "labels.ts" && ts.isVariableDeclaration(node) && node.initializer && ts.isObjectLiteralExpression(node.initializer)) {
      labelValues[node.name.getText(source)] = node.initializer.properties.filter(ts.isPropertyAssignment).map((one) => ts.isStringLiteralLike(one.initializer) ? one.initializer.text : null)
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
}
check(`소스: <svg>는 ${SVG_FILES.join(" · ")}에만`, svgElsewhere.length === 0, svgElsewhere.join(" "))
check("Icon.tsx: <svg>는 모두 aria-hidden, <title> · 색 값 · style 없음(currentColor · none만)", iconProblems.length === 0, iconProblems.join(" | "))
check("알림 단계 글자('위기 응답' · '확인 권장')는 labels.ts에만", wordsElsewhere.length === 0, wordsElsewhere.join(" "))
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

// 그림마다: 낭독기엔 숨기고(aria-hidden) 같은 부모에 글자가 있다 — 글자 없는 곳은 달력 날짜 칸의 '!'뿐(칸 이름이 대신 말한다)
const SVG_AUDIT = `(() => {
  const bad = []
  for (const svg of document.querySelectorAll('svg.icon, svg.risk-gauge')) {
    const holder = svg.closest('.calendar-mark') ? svg.closest('.calendar-cell') : svg.parentElement
    const spoken = holder.matches('.calendar-cell') ? holder.getAttribute('aria-label') : holder.textContent
    if (svg.getAttribute('aria-hidden') !== 'true' || !spoken || !spoken.trim()) bad.push(holder.className)
  }
  return { count: document.querySelectorAll('svg.icon, svg.risk-gauge').length, bad }
})()`
async function auditSvgs(screen) {
  const r = await evaluate(SVG_AUDIT)
  check(`${screen}: 그림 ${r?.count ?? "?"}개 모두 aria-hidden · 글자와 같이`, !!r && r.count > 0 && r.bad.length === 0, r?.bad ?? "no result")
}

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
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
  check("로그인 → 홈", await waitFor("location.pathname === '/' && !!document.querySelector('.dash-main .student-table')", 15000))
  await sleep(600)

  // 홈: 게이지(진행 중 줄만, 막대 높이로 센 칸 수 = 위험도) · 알림 줄의 단계 글자 · 머리말 '위기 응답' 뱃지
  await auditSvgs("홈")
  const gauges = await evaluate(`[...document.querySelectorAll('.dash-main .student-table .risk')].map((risk) => ({
    risk: risk.dataset.risk, closed: risk.dataset.closed === 'true', text: risk.textContent,
    bars: risk.querySelector('svg.risk-gauge') ? [...risk.querySelectorAll('svg.risk-gauge rect')].filter((bar) => bar.getBBox().height > 2).length : null }))`)
  const BARS = { crisis: 4, elevated: 3, watch: 2, none: 1 }
  check("홈 표: 진행 중 줄의 게이지 칸 수 = 위험도, 종결 줄엔 게이지 없음, 칸 글자는 위험도 이름만", gauges.length > 0 && gauges.every((g) => (g.closed ? g.bars === null : g.bars === BARS[g.risk]) && ["위기", "주의", "관찰", "일반"].includes(g.text)), gauges)
  const LEVEL = Object.fromEntries([["crisis", alertWords[0]], ["check", alertWords[1]]])
  const rows = await evaluate(`[...document.querySelectorAll('.alert-item')].map((row) => [row.dataset.level, row.querySelector('.alert-when')?.textContent ?? ''])`)
  check("홈 알림 내역: 시각 줄이 단계 글자로 시작(위기 응답 · 확인 권장)", rows.length > 0 && rows.every(([level, when]) => when.startsWith(LEVEL[level])), rows)
  const alerts = await api("/api/alerts/pending")
  const badge = await evaluate(`({ label: document.querySelector('.alerts-button')?.getAttribute('aria-label') ?? '', text: document.querySelector('.alerts-button .alerts-crisis')?.textContent ?? null })`)
  check(`머리말: 미확인 위기 응답 ${alerts.crisis_unacked}건 → '${LEVEL.crisis}' 뱃지 · 이름에 수`, alerts.crisis_unacked > 0
    ? badge.text === LEVEL.crisis && badge.label.includes(`${LEVEL.crisis} ${alerts.crisis_unacked}건`)
    : badge.text === null, badge)

  // 월간 일정: 칸 줄마다 종류 그림(기타는 빈자리), 날짜 칸의 '!'와 칸 이름 = 서버 일정으로 센 지난 일정(날짜가 지났는데 예정 · 학생 일정) — 숨은 줄까지
  await go(`${BASE}/schedule`); await waitFor("document.querySelectorAll('.calendar-cell').length > 27 && !document.body.textContent.includes('불러오는 중')")
  await auditSvgs("월간 일정")
  const span = await evaluate(`[...document.querySelectorAll('.calendar-cell')].map((cell) => cell.dataset.day)`)
  const month = await api(`/api/schedule?from=${span[0]}&to=${span[span.length - 1]}`)
  const items = month.items ?? month
  const today = await evaluate("(() => { const d = new Date(Date.now() - new Date().getTimezoneOffset() * 60000); return d.toISOString().slice(0, 10) })()")
  const lateOf = (day) => items.filter((item) => item.starts_at.slice(0, 10) === day && item.status === "planned" && day < today && ["counseling", "guardian", "retest"].includes(item.kind)).length
  const cells = await evaluate(`[...document.querySelectorAll('.calendar-cell')].map((cell) => ({ day: cell.dataset.day, mark: !!cell.querySelector('.calendar-mark svg.icon'), label: cell.getAttribute('aria-label'),
    lines: cell.querySelectorAll('.calendar-item').length, kinds: [...cell.querySelectorAll('.calendar-item')].filter((line) => line.querySelector(':scope > svg.icon, :scope > .icon-slot')).length }))`)
  const wrong = cells.filter((cell) => { const late = lateOf(cell.day); return cell.mark !== late > 0 || cell.label.includes(`지난 일정 ${late}건`) !== late > 0 || cell.kinds !== cell.lines })
  check(`월간 일정: 날짜 칸 '!' · 칸 이름 = 지난 일정(${cells.filter((cell) => lateOf(cell.day) > 0).length}칸), 칸 줄마다 종류 그림`, cells.length > 27 && cells.some((cell) => cell.mark) && wrong.length === 0, wrong)

  // 결과 화면(위기 응답 실시) · 케이스의 검사 이력과 추이: 단계 글자, 미확인이면 '미확인', 위기 회차 고리 수 = 위기 점 수
  const students = await api("/api/students")
  const haru = students.find((row) => row.display_code === "2-1-07")
  const runs = (await api(`/api/students/${haru.id}/runs`)).runs
  const crisisRun = runs.find((run) => run.alert_level === "crisis")
  await go(`${BASE}/runs/${crisisRun.id}`); await waitFor("!!document.querySelector('.result-flag')")
  const result = await evaluate(`({ flag: document.querySelector('.result-flag')?.textContent, levels: [...document.querySelectorAll('.result-alerts li')].map((li) => [li.dataset.level, li.querySelector('.result-alert-level')?.textContent ?? '', li.querySelector('.result-alert-ack')?.textContent ?? '']) })`)
  check("결과 화면: 머리 표시 · 알림 카드의 단계 글자, 미확인 줄엔 '미확인'", result.flag === LEVEL.crisis && result.levels.length > 0
    && result.levels.every(([level, text, ack]) => text.startsWith(LEVEL[level]) && (ack.includes("확인하기") ? ack.startsWith("미확인") : ack.includes("확인 ·"))), result)
  await go(`${BASE}/cases/${haru.latest_case.id}`); await waitFor("!!document.querySelector('.history-title') && !!document.querySelector('.trend-chart')")
  const history = await evaluate(`({ notes: [...document.querySelectorAll('.history-note [data-level]')].map((note) => [note.dataset.level, note.textContent]),
    dots: document.querySelectorAll('.trend-point[data-crisis="true"]').length, rings: document.querySelectorAll('.trend-point[data-crisis="true"] .trend-ring').length, allRings: document.querySelectorAll('.trend-ring').length })`)
  check("케이스 검사 이력: 비고의 단계 글자", history.notes.length > 0 && history.notes.every(([level, text]) => text.endsWith(LEVEL[level])), history.notes)
  check("추이 그래프: 위기 응답 회차마다 바깥 고리(다른 점엔 없음)", history.dots > 0 && history.rings === history.dots && history.allRings === history.dots, history)

  console.log(`\n${passed}/${total} checks passed`)
} catch (err) {
  console.error("ERROR", err)
  process.exitCode = 1
} finally { await send("Browser.close").catch(() => {}); process.exit(process.exitCode ?? (passed === total ? 0 : 1)) }
