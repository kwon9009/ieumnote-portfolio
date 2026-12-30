// 화면 측정 (F22-a, F22-b, F22-d): 상담사 화면을 차례로 열어 눈대중 대신 숫자로 본다.
// 화면마다 본문이 시작하는 자리, 가로 넘침, 글자 대비(WCAG 4.5:1), 글자가 어색하게 꺾인 곳, 손가락 기기에서 누르는 곳의 크기를 재고, 기준에 못 미치면 종료 코드 1.
// AXE에 axe.min.js 경로를 주면 접근성 규칙(axe-core)도 함께 돌려 목록만 보여 준다(저장소에는 넣지 않았다. 받는 곳은 README).
// 읽기만 한다: 창과 양식을 열어 보지만 저장은 누르지 않는다. seed 직후의 DB가 기준이다(2-1-07 학생의 케이스와 검사 결과를 연다).
// 하나만 다르다 (F23-i): 검사 화면을 재려면 실시가 있어야 해서, 이 PC의 개발 서버에서는 실시 둘(종이와 화면)을 만들어 열고 다 잰 뒤 지운다. 학급 실시도 하나 열어 보고 닫는다(닫은 줄 하나가 남는다).
// 다른 주소(시연 서버)에서는 그 화면들을 건너뛴다.
// 휴대폰 크기(WIDTH=390, 2026-12-30)에서는 펼친 메뉴도 잰다. 이 크기에서만 메뉴가 내용 위에 뜨고, 갈 곳을 고르면 접힌다.
import { spawn } from "node:child_process"
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9368, BASE = process.env.BASE || "http://localhost:5173"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/audit"), OUT = resolve(process.env.OUT || "e2e/out") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const WIDTH = Number(process.env.WIDTH || 1440), HEIGHT = Number(process.env.HEIGHT || 900) // PC 1440, 넓은 모니터 1920, 태블릿 세로 820, 휴대폰 390
const TOUCH = process.env.TOUCH === "1" // 손가락 기기 환경: 버튼과 입력창이 커지는 규칙(pointer: coarse)이 켜진다. WIDTH=820과 함께 쓴다
const MIN = Number(process.env.MIN || 40) // 누르는 곳의 최소 크기(px). 터치 환경에서만 판정한다(결정 99)
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const AXE = process.env.AXE ? readFileSync(resolve(process.env.AXE), "utf8") : null
const TAG = `audit-${WIDTH}${TOUCH ? "t" : ""}`
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
mkdirSync(OUT, { recursive: true })
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
const clickText = (scope, text) => evaluate(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(scope)})].find((b) => b.innerText.trim() === ${JSON.stringify(text)}); if (el) el.click(); return !!el })()`)
const authed = (path) => `fetch(${JSON.stringify(path)}, { headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }).then((r) => r.json())`

// 페이지 안에서 도는 측정. 대비: 보이는 글자마다 가장 가까운 불투명 바탕과의 WCAG 비율(보통 글자 4.5, 큰 글자 3). 일부러 흐리게 둔 곳(QUIET: 고를 수 없는 것, 끝낸 일, 다른 달과 주말 날짜)은 뺀다.
// 누르는 곳(터치 환경만): 링크, 버튼, 입력창, 선택 상자의 높이가 MIN보다 낮거나 폭이 24px보다 좁은 것. 체크와 라디오는 이름표째로 잰다
const MEASURE = `(() => {
  const QUIET = '[disabled], [aria-disabled="true"], .memo[data-done="true"], .schedule-item[data-status="done"], .calendar-cell[data-other="true"] .calendar-date, .calendar-cell[data-weekend="true"] .calendar-date'
  const seen = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0 }
  const short = (text) => text.trim().split(String.fromCharCode(10)).join(' ').slice(0, 18)
  const doc = document.documentElement, root = document.querySelector('.app-main > :not(.app-notices)')
  const out = { x: root ? Math.round(root.getBoundingClientRect().left) : null, overflowX: doc.scrollWidth - doc.clientWidth, contrast: [], small: [], broken: [], outside: [], glued: [] }
  const parse = (c) => { const m = c.match(/rgba?[(]([^)]+)[)]/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 } }
  const mix = (top, base) => ({ r: top.r * top.a + base.r * (1 - top.a), g: top.g * top.a + base.g * (1 - top.a), b: top.b * top.a + base.b * (1 - top.a), a: 1 })
  const bgOf = (el) => { const layers = []; for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break } } let base = { r: 255, g: 255, b: 255, a: 1 }; for (const c of layers.reverse()) base = mix(c, base); return base }
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b) }
  const hex = (c) => '#' + [c.r, c.g, c.b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')
  const fails = {}
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const text = n.nodeValue.trim(), el = n.parentElement
    if (!text || !el || !seen(el) || el.closest('svg') || el.closest(QUIET)) continue
    const s = getComputedStyle(el), fg0 = parse(s.color); if (!fg0) continue
    const size = parseFloat(s.fontSize), weight = Number(s.fontWeight) || 400
    const bg = bgOf(el), fg = mix(fg0, bg), a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
    if (ratio < (size >= 24 || (size >= 18.66 && weight >= 700) ? 3 : 4.5)) { const key = hex(fg) + ' on ' + hex(bg); fails[key] ||= { ratio: Math.round(ratio * 100) / 100, n: 0, eg: short(text) }; fails[key].n++ }
  }
  out.contrast = Object.entries(fails).map(([k, v]) => k + ' ' + v.ratio + ':1, ' + v.n + '곳, 예: ' + v.eg)
  // 글자가 어색하게 꺾인 곳 (F22-d): 버튼과 짧은 링크(14자까지)가 두 줄이 된 것, 붙임표가 든 이름(GAD-7, 2-1-07)이 붙임표에서 줄이 갈린 것
  const lineCount = (range) => { const rects = [...range.getClientRects()].filter((c) => c.width > 0 && c.height > 0).sort((a, b) => a.top - b.top); let lines = 0, top = -1e9; for (const c of rects) { if (c.top - top > c.height * 0.6) { lines++; top = c.top } } return lines }
  for (const el of document.querySelectorAll('.fill-button, .line-button, .link-button, .chip, a[href]')) {
    const text = (el.innerText || '').trim()
    if (!seen(el) || el.closest('svg') || !text || text.length > 14 || text.includes(String.fromCharCode(10))) continue
    const range = document.createRange(); range.selectNodeContents(el)
    if (lineCount(range) > 1) out.broken.push('두 줄: ' + short(text))
  }
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let n = texts.nextNode(); n; n = texts.nextNode()) {
    const el = n.parentElement
    if (!el || !seen(el) || el.closest('svg') || n.nodeValue.trim().length > 24) continue  // 이름표처럼 짧은 글만 본다. 긴 문장(상담사가 적은 글)의 줄바꿈은 따지지 않는다
    for (const m of n.nodeValue.matchAll(/[A-Za-z0-9]-[A-Za-z0-9]/g)) {
      const before = document.createRange(), after = document.createRange()
      before.setStart(n, m.index); before.setEnd(n, m.index + 2); after.setStart(n, m.index + 2); after.setEnd(n, m.index + 3)
      const a = before.getClientRects()[0], b = after.getClientRects()[0]
      if (a && b && b.top - a.top > a.height * 0.6) { out.broken.push('붙임표에서 갈림: ' + short(n.nodeValue)); break }
    }
  }
  // 제 상자 밖으로 나간 곳 (2026-12-30): 테두리가 있는 가장 가까운 상자(패널, 양식의 구역, 창)의 오른쪽 끝을 넘은 입력창, 버튼, 링크, 표. 화면이 넘치지 않아도 상자 밖으로 나갈 수 있다.
  // 옆으로 밀어 보는 상자(overflow-x) 안의 것은 뺀다. 창과 사이드바 창은 옆으로 밀리면 안 되므로 따로 본다
  for (const el of document.querySelectorAll('.app-main :is(input:not([type=hidden]), select, textarea, button, a[href], table)')) {
    if (!seen(el) || el.closest('svg')) continue
    for (let box = el.parentElement; box && box !== document.body; box = box.parentElement) {
      const s = getComputedStyle(box)
      if (s.overflowX !== 'visible') break
      if (parseFloat(s.borderLeftWidth) > 0 && parseFloat(s.borderRightWidth) > 0) {
        const over = Math.round(el.getBoundingClientRect().right - box.getBoundingClientRect().right)
        if (over > 0) out.outside.push(over + 'px ' + (String(el.className).split(' ')[0] || el.tagName.toLowerCase()) + ' ' + short(el.innerText || el.name || el.getAttribute('aria-label') || ''))
        break
      }
    }
  }
  for (const box of document.querySelectorAll('.modal, .header-panel')) {
    if (seen(box) && box.scrollWidth > box.clientWidth) out.outside.push('창이 옆으로 ' + (box.scrollWidth - box.clientWidth) + 'px 밀림 ' + short(box.innerText))
  }
  // 맞닿은 상자 (2026-12-30): 모서리가 둥근 상자(패널, 카드)가 틈 없이 이웃하거나 창의 가장자리에 붙은 곳. 두 단이 위아래로 쌓이는 폭에서 생기기 쉽다.
  // 고르는 줄(label)은 일부러 이어 붙인 목록이라 뺀다. 내용 위에 뜨는 창(position: fixed)은 창끼리만 견준다
  const layerOf = (el) => { for (let e = el; e; e = e.parentElement) { if (getComputedStyle(e).position === 'fixed') return e } return null }
  const boxes = [...document.querySelectorAll('main, section, fieldset, form, div')].filter((el) => {
    const s = getComputedStyle(el), r = el.getBoundingClientRect()
    return seen(el) && r.width >= 150 && r.height >= 30 && parseFloat(s.borderTopLeftRadius) >= 8 && parseFloat(s.borderBottomRightRadius) >= 8 && (parseFloat(s.borderTopWidth) > 0 || (parse(s.backgroundColor)?.a ?? 0) > 0)
  }).map((el) => ({ el, r: el.getBoundingClientRect(), layer: layerOf(el), name: String(el.className).split(' ')[0] + ' ' + short(el.querySelector('h1, h2, h3, legend')?.innerText || el.innerText || '') }))
  for (const a of boxes) {
    if ((a.r.left < 1 || a.r.right > doc.clientWidth - 1) && !boxes.some((b) => b !== a && b.el.contains(a.el))) out.glued.push('창 가장자리에 붙음: ' + a.name)
    for (const b of boxes) {
      if (a === b || a.layer !== b.layer || a.el.contains(b.el) || b.el.contains(a.el)) continue
      const down = b.r.top - a.r.bottom, side = b.r.left - a.r.right
      const across = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), along = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top)
      if ((Math.abs(down) < 4 && across > 40) || (Math.abs(side) < 4 && along > 20)) out.glued.push('틈 없음: ' + a.name + ' / ' + b.name)
    }
  }
  if (${TOUCH}) {
    for (const el of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, summary')) {
      if (!seen(el) || el.closest('svg')) continue
      const hit = (el.type === 'checkbox' || el.type === 'radio') && el.closest('label') ? el.closest('label') : el, r = hit.getBoundingClientRect()
      if (r.height < ${MIN} - 0.5 || r.width < 23.5) out.small.push(Math.round(r.width) + 'x' + Math.round(r.height) + ' ' + (String(el.className).split(' ')[0] || el.tagName.toLowerCase()) + ' ' + short(hit.innerText || el.value || el.getAttribute('aria-label') || ''))
    }
  }
  return out
})()`

const rows = [], errors = []
// 지금 화면을 재고(먼저) 전체 높이로 그림을 남긴다(뒤). 그림은 OUT 폴더의 audit-폭-이름.png
async function record(name) {
  await sleep(250)
  const m = await evaluate(MEASURE)
  if (!m) throw new Error(`${name}: 화면을 재지 못했습니다`)
  if (AXE) {
    if (!(await evaluate("typeof window.axe === 'object'"))) await send("Runtime.evaluate", { expression: AXE })
    m.axe = await evaluate("axe.run(document, { resultTypes: ['violations'] }).then((r) => r.violations.map((v) => v.impact + ' ' + v.id + ' ' + v.nodes.length + '곳'))")
  }
  const height = Math.min(Math.max(await evaluate("document.documentElement.scrollHeight"), HEIGHT), 3000)
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height, deviceScaleFactor: 1, mobile: false }); await sleep(350)
  const shot = await send("Page.captureScreenshot", { format: "png" })
  writeFileSync(`${OUT}/${TAG}-${name}.png`, Buffer.from(shot.result.data, "base64"))
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false }); await sleep(150)
  rows.push({ name, ...m, title: await evaluate("document.title"), tab: await evaluate("document.querySelector('.export-tabs [aria-pressed=true]')?.innerText.trim() ?? null"), heading: await evaluate("document.querySelector('.exports-head h2')?.innerText.trim() ?? null"),
    trouble: await evaluate("!!document.querySelector('.trouble, .take-body[role=alert], .login-page[role=alert]')") }) // trouble: 화면을 그리지 못했다는 안내가 떴는가 (F23-j)
  console.log(`${name.padEnd(16)} 시작 ${String(m.x ?? "-").padStart(4)}px  넘침 ${m.overflowX}  상자 밖 ${m.outside.length}  붙은 상자 ${m.glued.length}  대비 미달 ${m.contrast.length}  꺾인 글자 ${m.broken.length}${TOUCH ? `  작은 곳 ${m.small.length}` : ""}`)
}

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data)
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
    if (m.method === "Page.javascriptDialogOpening") send("Page.handleJavaScriptDialog", { accept: true }) // '저장하지 않았습니다' 확인 창: 그냥 나간다(적은 것이 없다)
    if (m.method === "Runtime.exceptionThrown") errors.push(JSON.stringify(m.params.exceptionDetails).slice(0, 200))
  })
  await send("Page.enable"); await send("Runtime.enable")
  if (TOUCH) await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 })
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false })
  await go("/login")
  if (!(await waitFor("!!document.querySelector('input[type=email]')"))) throw new Error(`로그인 화면이 열리지 않습니다. 서버 둘이 켜져 있는지, BASE(${BASE})가 맞는지 확인하세요`)
  await record("login")
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await evaluate("document.querySelector('button[type=submit]').click()")
  if (!(await waitFor("location.pathname === '/'", 8000))) throw new Error("로그인하지 못했습니다. seed 계정(seoyeon@school.kr)이 있는 DB인지, DEMO_PASSWORD가 맞는지 확인하세요")
  await waitFor("!!document.querySelector('.dash-columns')"); await record("home")
  await evaluate("document.querySelector('.alerts-button')?.click()"); await sleep(500); await record("home-alerts")
  await evaluate("document.querySelector('.manage-button')?.click()"); await sleep(600); await record("home-manage")
  if (WIDTH <= 600) { // 휴대폰: 메뉴는 접힌 채 시작하고, 펼치면 내용 위에 뜨고, 갈 곳을 고르면 접힌다(AppLayout.tsx)
    const nav = "document.querySelector('.app-shell')?.dataset.nav"
    await go("/"); await waitFor("!!document.querySelector('.dash-columns')")
    if ((await evaluate(nav)) !== "closed") throw new Error("휴대폰 폭인데 메뉴가 펼쳐진 채 시작합니다")
    await evaluate("document.querySelector('.nav-toggle').click()"); await waitFor(`${nav} === 'open'`); await record("home-menu")
    await evaluate("document.querySelector('.app-nav a[href=\"/schedule\"]')?.click()")
    if (!(await waitFor(`location.pathname === '/schedule' && ${nav} === 'closed'`, 3000))) throw new Error("휴대폰 폭에서 메뉴의 '일정'을 눌러도 일정 화면으로 가면서 메뉴가 접히지 않습니다")
    await go("/"); await waitFor("!!document.querySelector('.dash-columns')") // 펼친 것을 브라우저가 기억하고 있어도, 새로 열면 접혀 있어야 한다
    if ((await evaluate(nav)) !== "closed") throw new Error("휴대폰 폭에서 전에 펼친 메뉴가 새로 연 화면을 덮습니다")
  }
  await go("/schedule"); await waitFor("!!document.querySelector('.calendar-grid')"); await record("schedule")
  await evaluate("document.querySelector('.calendar-cell[aria-current]')?.click()"); await sleep(600); await record("schedule-day")
  await go("/students"); await waitFor("!!document.querySelector('.student-table')"); await record("students")
  await go("/students/new"); await waitFor("!!document.querySelector('form.register-one')"); await record("register")
  await clickText(".page-head button", "명단 업로드 (CSV)"); await waitFor("!!document.querySelector('.modal input[name=file]')", 4000); await record("register-csv") // 전교생 명단은 창으로 연다 (F22-e)
  const students = await evaluate(authed("/api/students"))
  const haru = students.find((r) => r.display_code === "2-1-07"), noCase = students.find((r) => r.latest_case === null)
  if (!haru?.latest_case) throw new Error("2-1-07 학생의 케이스가 없습니다. seed 직후의 DB에서 돌려 주세요")
  await go(`/cases/${haru.latest_case.id}`); await waitFor("!!document.querySelector('.note-list, .note-form')"); await waitFor("!!document.querySelector('.history')"); await record("case")
  await clickText(".notes-head button", "상담일지 추가"); await waitFor("!!document.querySelector('.modal form')", 4000); await record("case-log")
  // 축어록 화면 (F25-a): 일지 줄의 '축어록'에서 여는 화면도 같은 기준으로 잰다. 전에는 이 검사가 들르지 않았다
  const caseNotes = (await evaluate(authed(`/api/cases/${haru.latest_case.id}`)))?.notes ?? []
  const talk = caseNotes.find((note) => !note.pre_intake)
  if (talk) { await go(`/notes/${talk.id}/transcript`); await waitFor("!!document.querySelector('.transcript-page h2')"); await record("transcript") }
  // 축어록이 있는 회기도 잰다 (F25-c). 위의 회기는 seed 직후에는 축어록이 있는 회기지만, 다른 검사가 지나간 뒤에는 축어록이 없는 새 회기다.
  // 그래서 묶음으로 돌릴 때 검수 화면('확인함' 표시)이 빠져 있었다
  const kept = caseNotes.find((note) => !note.pre_intake && note.transcript_status && note.id !== talk?.id)
  if (kept) { await go(`/notes/${kept.id}/transcript`); await waitFor("!!document.querySelector('.transcript-page h2')"); await record("transcript-kept") }
  if (noCase) { await go(`/students/${noCase.id}`); await waitFor("!!document.querySelector('.history')"); await record("student") }
  await clickText("button, a", "학생 정보"); await sleep(600); await record("student-info")
  await go(`/assess?student=${haru.id}`); await waitFor("!!document.querySelector('.picked-student')"); await record("assess-start")
  await go("/assess"); await waitFor("!!document.querySelector('.assess-start .student-search')"); await fill(".assess-start .student-search", "강"); await sleep(400); await record("assess-search") // 이름을 쳐야 학생 목록이 나온다 (F22-e)
  await go("/assess/class"); await sleep(700); await record("class-start")
  // 반을 고른 모습 (F25-i): 그 반의 학생 체크 목록도 같은 기준으로 잰다. 2학년 1반은 seed에서는 한 명이고 대량 자료에서는 한 반 전체다
  for (const [index, value] of [[0, "2"], [1, "1"]]) {
    await evaluate(`(() => { const el = document.querySelectorAll('.class-pick select')[${index}]; if (!el) return; Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('change', { bubbles: true })) })()`); await sleep(250)
  }
  if (!(await waitFor("!!document.querySelector('.class-members')", 4000))) throw new Error("학급 검사 화면에서 2학년 1반을 골라도 학생 체크 목록이 나오지 않습니다")
  await record("class-members")
  // 외부 검사 결과 화면 (F25-g): 처음 모습과, 학생을 골라 양식이 열린 모습
  await go("/external"); await waitFor("!!document.querySelector('.external-page .pick-search')"); await record("external")
  await fill(".external-page .pick-search", "강하"); await sleep(400); await clickText(".external-page .pick-list button", "강하루 2-1-07"); await waitFor("!!document.querySelector('.external-entry form')", 4000); await record("external-form")
  const history = await evaluate(authed(`/api/students/${haru.id}/runs`))
  const run = (history.runs ?? []).find((r) => r.finished_at) // 채점까지 끝난 실시
  if (run) { await go(`/runs/${run.id}`); await sleep(900); await record("result") }
  // 서류 화면 여섯 (F25-w, 결정 161): 메뉴의 줄마다 화면 하나라 주소(?tab=)로 연다. 확인서만 '상담기록과 확인서' 화면에서 둘째 버튼을 눌러 연다
  await go("/exports"); await waitFor("!!document.querySelector('.exports-head h2')"); await record("exports")
  for (const [i, tab] of ["ledger", "record", "certificate", "results", "summary"].entries()) {
    if (tab === "certificate") {   // 눌러도 확인서가 열리지 않으면 멈춘다: 그대로 가면 상담기록 화면을 한 번 더 재고 통과한다
      await evaluate("document.querySelectorAll('.export-tabs button')[1]?.click()")
      if (!(await waitFor("new URLSearchParams(location.search).get('tab') === 'certificate'", 4000))) throw new Error("'상담기록과 확인서' 화면에서 둘째 버튼(상담 사실 확인서)을 눌러도 확인서가 열리지 않습니다")
    }
    else { await go(`/exports?tab=${tab}`); await waitFor("!!document.querySelector('.exports-head h2')") }
    await sleep(700); await record(`exports-${i + 2}`)
  }
  // 학생을 고른 서류의 미리보기와 그림검사 기록지 (2026-12-30): 종이의 모양을 지키는 서류라 좁은 화면에서 넘치기 쉽다
  for (const tab of ["record", "certificate"]) { await go(`/exports?tab=${tab}&student=${haru.id}`); await waitFor("!!document.querySelector('.doc-sheet')"); await sleep(400); await record(`doc-${tab}`) }
  await go("/forms/drawing/htp"); await waitFor("!!document.querySelector('.drawing-form')"); await record("doc-drawing")
  await go("/settings"); await sleep(1200); await record("settings")
  // 설정의 다른 구역과 내 정보 (F22-e): 구역은 주소의 ?s= 로 고른다. 관리자가 아니면 상담사 계정 구역이 없어 첫 구역이 나온다. 직인 구역은 F25-q에서 생겼다(그림을 올리기 전의 모습)
  for (const key of ["seal", "accounts", "ai"]) { await go(`/settings?s=${key}`); await sleep(900); await record(`settings-${key}`) }
  await go("/me"); await sleep(900); await record("me") // 내 정보는 작은 양식 셋을 한 화면에 모두 보인다
  await go("/assessments"); await sleep(900); await record("assessments")
  await go("/assessments/new"); await sleep(900); await record("assessment-new")
  await go("/planned"); await sleep(500); await record("planned")
  // 학생이 보는 화면 (F23-i): 코드를 넣는 화면과 검사 화면도 상담사 화면과 같은 기준(넘침, 글자 대비, 누르는 곳의 크기)으로 잰다.
  // 검사 화면을 열면 이 탭이 검사 모드가 되므로 '종료는 선생님만'에 비밀번호를 넣어 끝낸다. 그 창과 끝난 뒤의 화면도 잰다
  await go("/go"); await waitFor("!!document.querySelector('.go-code')"); await record("go")
  if (["127.0.0.1", "localhost"].includes(new URL(BASE).hostname)) {
    const bearer = "headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }"
    const post = (path, body = {}) => evaluate(`fetch(${JSON.stringify(path)}, { method: 'POST', ${bearer}, body: ${JSON.stringify(JSON.stringify(body))} }).then((r) => r.json())`)
    // 상담사가 보는 실시 화면 (2026-12-30): 종이 응답 입력, 다른 기기의 코드, 학급 실시의 현황
    const paper = await post("/api/runs", { student_id: haru.id, assessment_id: "gad_7", mode: "paper" })
    if (!paper?.id) throw new Error("종이 응답 입력 화면을 잴 실시를 만들지 못했습니다")
    await go(`/runs/${paper.id}/paper`); await waitFor("!!document.querySelector('.paper-row[role=radiogroup]')"); await record("paper")
    await evaluate(`fetch('/api/runs/${paper.id}', { method: 'DELETE', ${bearer} }).then((r) => r.status)`)
    const klass = await post("/api/class-sessions", { assessment_id: "gad_7", grade: 2, class_no: 1 })
    if (!klass?.id) throw new Error("학급 실시 화면을 잴 학급 실시를 열지 못했습니다")
    await go(`/class/${klass.id}`); await waitFor("!!document.querySelector('.class-row:not(.class-row-head)')"); await record("class"); await post(`/api/class-sessions/${klass.id}/close`)
    const made = await post("/api/runs", { student_id: haru.id, assessment_id: "gad_7", mode: "onscreen" })
    if (!made?.id) throw new Error("학생 검사 화면을 잴 실시를 만들지 못했습니다")
    await post(`/api/runs/${made.id}/code`); await go(`/runs/${made.id}/code`); await waitFor("!!document.querySelector('.code-big')"); await record("code")
    await go(`/runs/${made.id}/take`); await waitFor("!!document.querySelector('.take-nav .take-primary')"); await sleep(500); await record("take-intro")
    await evaluate("document.querySelector('.take-nav .take-primary').click()"); await waitFor("!!document.querySelector('.take-option')"); await record("take-item")
    await evaluate("document.querySelector('.take-exit').click()"); await waitFor("!!document.querySelector('.take-password')"); await record("take-exit")
    await fill(".take-password", PASSWORD); await evaluate("document.querySelector('.take-nav .take-primary').click()"); await waitFor("!!document.querySelector('.take-ended')"); await record("take-ended")
    await evaluate(`fetch('/api/runs/${made.id}', { method: 'DELETE', ${bearer} }).then((r) => r.status)`) // 답을 저장하지 않은 실시라 지울 수 있다
  } else console.log("종이 응답 입력, 코드, 학급 실시, 학생 검사 화면은 건너뜁니다. 실시를 만들었다가 지워야 해서 이 PC의 개발 서버에서만 잽니다")

  // 판정: 못 미친 줄을 그 아래에 화면 이름과 함께 보여 준다(열두 줄까지)
  const failed = []
  const check = (label, ok, detail) => { console.log(`${ok ? "PASS" : "FAIL"} ${label}`); if (!ok) { failed.push(label); for (const line of detail.slice(0, 12)) console.log("     " + line) } }
  const inside = rows.filter((r) => r.x !== null) // 로그인 화면은 사이드바 틀 밖이라 뺀다
  check("본문이 시작하는 자리가 모든 상담사 화면에서 같다", new Set(inside.map((r) => r.x)).size === 1, inside.map((r) => `${r.name} ${r.x}px`))
  check("가로 넘침 없음", rows.every((r) => r.overflowX === 0), rows.filter((r) => r.overflowX !== 0).map((r) => `${r.name} ${r.overflowX}px`))
  check("입력창, 버튼, 링크, 표가 제 상자 밖으로 나가지 않는다", rows.every((r) => r.outside.length === 0), rows.flatMap((r) => r.outside.map((o) => `${r.name}: ${o}`)))
  check("상자끼리 맞닿거나 창의 가장자리에 붙지 않는다", rows.every((r) => r.glued.length === 0), rows.flatMap((r) => r.glued.map((g) => `${r.name}: ${g}`)))
  check("글자 대비 4.5:1 이상(일부러 흐리게 둔 곳은 빼고)", rows.every((r) => r.contrast.length === 0), rows.flatMap((r) => r.contrast.map((c) => `${r.name}: ${c}`)))
  check("글자가 어색하게 꺾이지 않는다(버튼과 짧은 링크는 한 줄, 붙임표가 든 이름은 붙임표에서 갈리지 않음)", rows.every((r) => r.broken.length === 0), rows.flatMap((r) => r.broken.map((b) => `${r.name}: ${b}`)))
  if (TOUCH) check(`누르는 곳의 높이 ${MIN}px 이상, 폭 24px 이상`, rows.every((r) => r.small.length === 0), rows.flatMap((r) => r.small.map((s) => `${r.name}: ${s}`)))
  // 화면을 그리다 오류가 나면 이제 화면이 비지 않고 안내가 나온다 (F23-j). 그 안내를 멀쩡한 화면처럼 재고 지나가지 않게, 안내가 뜬 화면은 실패로 본다
  check("화면을 그리지 못했다는 안내가 뜬 화면이 없다", rows.every((r) => !r.trouble), rows.filter((r) => r.trouble).map((r) => r.name))
  // 탭의 제목 (F23-f, WCAG 2.2의 2.4.2): 화면마다 그 화면의 이름이 먼저 오고 제품 이름이 뒤에 온다. 학생의 이름과 코드는 넣지 않는다(방문 기록, 작업 표시줄, PDF 파일 이름에 남는다).
  // 서류 화면은 고른 서류의 이름이다 (F25-w): 서류가 둘인 '상담기록과 확인서'는 그 화면에서 켜진 버튼의 글과 같고, 나머지는 화면 제목(메뉴의 이름)과 같아야 한다
  const TITLE = { login: "로그인", home: "홈", schedule: "일정", students: "학생 목록", register: "학생 등록", case: "상담 및 검사 기록", student: "상담 및 검사 기록",
    "assess-start": "개인 검사", "class-start": "학급 검사", external: "외부 검사 결과", "external-form": "외부 검사 결과", result: "검사 결과", exports: "나이스 업로드", settings: "설정", me: "내 정보", assessments: "검사 관리", "assessment-new": "검사 등록", planned: "준비 중인 기능",
    "doc-record": "학생별 상담기록", "doc-certificate": "상담 사실 확인서", "doc-drawing": "그림검사 기록지", paper: "응답 입력", class: "학급 실시", code: "다른 기기에서 실시",
    go: "마음 체크인", "take-intro": "마음 체크인", "take-item": "마음 체크인", "take-exit": "마음 체크인", "take-ended": "마음 체크인" }
  const people = students.flatMap((one) => [one.name, one.display_code])
  const wrongTitle = (r) => !r.title.endsWith(" - 이음노트") || (TITLE[r.name] !== undefined && r.title !== `${TITLE[r.name]} - 이음노트`) || people.some((word) => r.title.includes(word))
    || (r.name.startsWith("exports-") && r.title !== `${r.tab ?? r.heading} - 이음노트`)
  check("탭의 제목이 화면마다 그 화면의 이름이고(서류 화면은 고른 서류의 이름) 학생의 이름과 코드가 없다", !rows.some(wrongTitle), rows.filter(wrongTitle).map((r) => `${r.name}: ${r.title}`))
  if (AXE) {
    const found = new Map()
    for (const r of rows) for (const v of r.axe || []) { const key = v.split(" ").slice(0, 2).join(" "); found.set(key, (found.get(key) || 0) + 1) }
    console.log(`axe-core 규칙(참고, 판정에는 넣지 않는다): ${found.size === 0 ? "걸린 것 없음" : `${found.size}가지`}`)
    for (const [key, n] of found) console.log(`     ${key}: 화면 ${n}개`)
  }
  if (errors.length > 0) { console.log("화면 오류:"); for (const e of [...new Set(errors)].slice(0, 5)) console.log("     " + e) }
  writeFileSync(`${OUT}/${TAG}.json`, JSON.stringify(rows, null, 1))
  console.log(`화면 ${rows.length}개, 폭 ${WIDTH}px${TOUCH ? ", 터치 환경" : ""}. 그림과 ${TAG}.json은 ${OUT}`)
  if (failed.length > 0) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally { try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ } process.exit(process.exitCode ?? 0) }
