// 서류의 직인 그림 (F25-q, 결정 157): 학교 설정에 올린 직인 그림이 서류 맺음 부분의 '학교장' 자리에 규칙대로 놓이는지 본다. 기준에 못 미치면 종료 코드 1.
// 피드백(2026-12-04) 15번(직인을 그림으로). 자리와 크기의 근거는 「국립 각급 학교 관인규칙」 제6조(끝 글자가 인영의 가운데), 제2조와 별표(한 변 2.4cm)이다.
//  1. 직인을 올리기 전: 설정에 '직인' 구역이 '학교' 바로 다음에 있고 '직인 그림 등록' 버튼뿐이다. 서류에는 '직인 포함'이 없고 전처럼 '(직인)' 글자가 있다
//  2. 설정의 파일 고르기로 올린다: 그림이 아닌 파일은 문구로 거절하고, 그림은 둘레의 빈 곳이 잘린 긴 변 600px PNG로 바뀌어(투명한 배경 그대로) 저장된다. 미리 보기는 한 변 2.4cm이고 올린 사람이 적힌다
//  3. 내보내기 서류 다섯(대장, 검사 결과, 실적 집계, 학생별 상담기록, 확인서): '인쇄' 바로 옆에 '직인 포함'이 꺼진 채로 있다. 켜면 종이에서 직인이 한 변 2.4cm로
//     학교장 줄의 끝 글자 한가운데에 놓이고, 위의 서명 줄을 덮지 않고, '(직인)' 글자는 숨는다. '인쇄'를 누르면 기록(서류 이름)이 먼저 남고 그 뒤에 인쇄 창이 열린다.
//     '인쇄' 버튼을 거치지 않은 인쇄에는 직인이 빠지고 '(직인)' 글자와 여백이 직인을 고르기 전과 같다. 기록을 남기지 못하면 인쇄 창을 열지 않고 문구를 보인다. 화면을 떠났다 오면 다시 꺼져 있다
//  4. 케이스와 학생 화면의 인쇄 창: '직인 포함'이 있고, 켜서 인쇄하면 서류 이름 '상담 및 검사 기록'으로 기록이 남는다. 창을 닫았다 열면 꺼져 있다
//  5. 태블릿(820, 손가락): '직인 포함'과 설정의 버튼이 40px 이상이다
//  6. 설정에서 삭제하면 '직인 포함'이 사라지고 서류는 전과 같다
// 시험용 그림(붉은 네모 안에 '시험')을 만들어 올렸다가 끝에 지운다(도중에 멈춰도 지우려 해 본다). 남기는 것은 접속기록 몇 줄뿐이다. 이 PC의 개발 서버에서만 돌린다.
import { spawn } from "node:child_process"
import { mkdirSync, rmSync, writeFileSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9386, BASE = process.env.BASE || "http://localhost:5173"
const OUT = resolve(process.env.OUT || "e2e/out")
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/seal") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const SIDE = 2.4 * 96 / 2.54 // 직인의 한 변 2.4cm를 화면 단위로: 90.7px
const SHEET = "상담 및 검사 기록" // 케이스와 학생 화면을 인쇄한 서류의 이름(labels.ts의 CASE_SHEET_TITLE)
const RULE = "직인을 넣어 인쇄할 때는 학교의 관인 규정(학교장 승인, 관인 관리대장 기록)을 따릅니다."
const UNREADABLE = "그림 파일을 읽을 수 없습니다. PNG, JPG, WEBP 파일을 골라 주세요."
const TABS = [["ledger", "상담관리대장"], ["results", "검사 결과"], ["summary", "실적 집계"], ["record", "학생별 상담기록"], ["certificate", "상담 사실 확인서"]]
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") { console.log("이 PC의 개발 서버에서만 돌립니다(학교 설정에 시험용 직인 그림을 올립니다). BASE:", BASE); process.exit(1) } // heavy.mjs와 같은 규칙
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
mkdirSync(OUT, { recursive: true })
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0, loggedIn = false; const pending = new Map()
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await sleep(500) }
async function shot(name) { await sleep(300); const s = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(`${OUT}/${name}`, Buffer.from(s.result.data, "base64")) }
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`) }
const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
const api = (method, path, body) => evaluate(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') }${body ? `, body: ${JSON.stringify(JSON.stringify(body))}` : ""} }).then(async (r) => ({ status: r.status, body: r.status === 204 ? null : await r.json().catch(() => null) }))`)
const near = (a, b, by = 0.75) => typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= by
const printing = async (on) => { await send("Emulation.setEmulatedMedia", { media: on ? "print" : "" }); await sleep(200) }
const arm = (on) => evaluate(`document.documentElement.classList.${on ? "add" : "remove"}('seal-armed')`)
const tablet = async (on) => { await send("Emulation.setTouchEmulationEnabled", on ? { enabled: true, maxTouchPoints: 5 } : { enabled: false })
  await send("Emulation.setDeviceMetricsOverride", on ? { width: 820, height: 1180, deviceScaleFactor: 1, mobile: false } : { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false }); await sleep(500) }
// 파일 고르기 칸에 파일을 넣는다(화면에서 고른 것과 같다). 브라우저가 change를 알리지 않았으면 알린다
async function setFile(selector, path) {
  const found = await send("Runtime.evaluate", { expression: `document.querySelector(${JSON.stringify(selector)})` })
  const objectId = found.result?.result?.objectId
  if (!objectId) throw new Error(`파일 칸을 못 찾음: ${selector}`)
  const done = await send("DOM.setFileInputFiles", { files: [path], objectId })
  if (done.error) throw new Error(`파일을 넣지 못함: ${JSON.stringify(done.error)}`)
  await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (el && el.files.length > 0) el.dispatchEvent(new Event('change', { bubbles: true })) })()`)
}

// 맺음 부분에서 읽는 것(지금 보이는 것 가운데 마지막): 학교장 줄의 글과 여백, 직인 그림의 자리(보일 때만), 끝 글자의 자리, '(직인)' 글자가 보이는지, 서명 줄과 맺음 부분의 자리
const CLOSING = `(() => { const on = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 }
  const box = [...document.querySelectorAll('.doc-closing')].filter(on).pop(); if (!box) return null
  const rect = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height, cx: r.left + r.width / 2, cy: r.top + r.height / 2 } }
  const head = box.querySelector('.doc-head'), seal = box.querySelector('.doc-seal'), anchor = box.querySelector('.doc-seal-anchor'), mark = head ? head.querySelector('.doc-sign-mark') : null
  const style = head ? getComputedStyle(head) : null, shown = (el) => !!el && getComputedStyle(el).display !== 'none'
  return { headClass: head ? head.className : null, text: head ? head.textContent : null, seal: shown(seal) ? rect(seal) : null, loaded: seal ? seal.complete && seal.naturalWidth > 0 : null,
    blend: seal ? getComputedStyle(seal).mixBlendMode : null, anchor: rect(anchor), last: anchor ? anchor.textContent : null, mark: shown(mark), lines: rect(box.querySelector('.doc-sign-lines')), box: rect(box), head: rect(head),
    space: style ? [style.marginTop, style.marginBottom, style.paddingTop, style.paddingBottom] : null, armed: document.documentElement.classList.contains('seal-armed') } })()`
// '인쇄' 버튼의 줄에서 읽는 것: '직인 포함'이 있는지와 글, 켜져 있는지, '인쇄' 바로 오른쪽 같은 높이에 있는지, 누르는 곳의 높이, 못 했을 때의 문구
const ACTIONS = `(() => { const row = document.querySelector('.export-actions'); if (!row) return null
  const choice = row.querySelector('.seal-choice'), box = choice ? choice.querySelector('input') : null, print = [...row.querySelectorAll('button')].find((one) => one.innerText.trim() === '인쇄')
  const c = choice ? choice.getBoundingClientRect() : null, p = print ? print.getBoundingClientRect() : null, next = print ? print.nextElementSibling : null
  return { choice: !!choice, label: choice ? choice.innerText.trim() : null, checked: box ? box.checked : null, print: !!print, next: next === choice,
    level: c && p ? Math.abs((c.top + c.height / 2) - (p.top + p.height / 2)) <= 2 && c.left >= p.right - 1 : null, height: c ? Math.round(c.height) : null,
    error: row.querySelector('.seal-error') ? row.querySelector('.seal-error').innerText.trim() : null, title: document.querySelector('.sheet-title') ? document.querySelector('.sheet-title').innerText.trim() : null } })()`
// 인쇄 창(케이스와 학생 화면)에서 읽는 것: 체크의 글과 값, '직인 포함'의 높이, 문구
const RANGE = `(() => { const box = document.querySelector('.print-range'); if (!box) return null
  const labels = [...box.querySelectorAll('.export-options label')], seal = labels.find((one) => one.innerText.trim() === '직인 포함')
  return { labels: labels.map((one) => one.innerText.trim()), checked: seal ? seal.querySelector('input').checked : null, height: seal ? Math.round(seal.getBoundingClientRect().height) : null,
    error: box.querySelector('.form-error') ? box.querySelector('.form-error').innerText.trim() : null } })()`
// 설정의 '직인' 구역에서 읽는 것: 구역 목록과 고른 구역, 제목, 버튼, 미리 보기의 크기와 그림, 올린 사람의 줄, 안내 글, 문구, 버튼의 가장 낮은 높이
const SECTION = `(() => { const block = document.querySelector('.settings-seal'); if (!block) return null
  const text = (el) => el ? el.innerText.replace(/\\s+/g, ' ').trim() : null
  const tabs = [...document.querySelectorAll('.settings-nav .settings-tab')], img = block.querySelector('.seal-preview img'), buttons = [...block.querySelectorAll('button')]
  const i = img ? img.getBoundingClientRect() : null
  return { tabs: tabs.map(text), tab: text(tabs.find((el) => el.getAttribute('aria-pressed') === 'true')), title: text(block.querySelector('h3')), buttons: buttons.map(text),
    lowest: buttons.length ? Math.min(...buttons.map((el) => Math.round(el.getBoundingClientRect().height))) : null, preview: !!block.querySelector('.seal-preview'),
    image: img ? { loaded: img.complete && img.naturalWidth > 0, natural: [img.naturalWidth, img.naturalHeight], width: i.width, height: i.height } : null,
    updated: text(block.querySelector('.settings-updated')), notes: [...block.querySelectorAll(':scope > p.muted')].map(text), error: text(block.querySelector('.form-error')),
    rule: parseFloat(getComputedStyle(block.querySelector('.settings-actions')).borderTopWidth) || 0,
    overflow: document.documentElement.scrollWidth > innerWidth + 1 } })()`
// 인쇄 창을 실제로 열지 않고, 기록 요청과 인쇄가 어떤 순서로 일어나는지 적어 둔다(이 페이지에서만). fail을 켜면 기록 요청이 서버에 닿지 못한다
const SPY = `(() => { window.__seal = { calls: [], prints: [], fail: false }
  const real = window.fetch.bind(window)
  window.fetch = async (input, init) => { const url = typeof input === 'string' ? input : input.url
    if (!url.includes('/api/settings/seal/uses')) return real(input, init)
    if (window.__seal.fail) throw new TypeError('Failed to fetch')
    const res = await real(input, init)
    window.__seal.calls.push({ method: init && init.method, document: init && init.body ? JSON.parse(init.body).document : null, status: res.status, at: performance.now() })
    return res }
  window.print = () => { window.__seal.prints.push({ armed: document.documentElement.classList.contains('seal-armed'), at: performance.now() }) } })()`
const spied = () => evaluate("window.__seal")
const afterPrint = () => evaluate("window.dispatchEvent(new Event('afterprint'))")
// 직인이 규칙대로 놓였는가: 한 변 2.4cm, 끝 글자('장')의 한가운데, 위의 서명 줄을 덮지 않고 맺음 부분 안, '(직인)' 글자는 숨고 줄의 글은 그대로
const placed = (look, headLine) => look !== null && look.seal !== null && look.loaded === true && near(look.seal.width, SIDE) && near(look.seal.height, SIDE)
  && near(look.seal.cx, look.anchor?.cx, 1) && near(look.seal.cy, look.anchor?.cy, 1) && look.last === "장" && look.mark === false && look.text === headLine
  && look.seal.top >= look.lines.bottom - 0.5 && look.seal.bottom <= look.box.bottom + 0.5 && look.blend === "multiply"
const plain = (look, headLine) => look !== null && look.seal === null && look.mark === true && look.text === headLine

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) } })
  await send("Page.enable"); await send("Runtime.enable"); await send("DOM.enable")
  await tablet(false)
  await go("/login"); await waitFor("!!document.querySelector('input[type=email]')")
  const type = (selector, value) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)})
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`)
  await type("input[type=email]", "seoyeon@school.kr"); await type("input[type=password]", PASSWORD)
  await press("document.querySelector('button[type=submit]')", "로그인")
  if (!(await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')"))) throw new Error("로그인 뒤 홈이 안 열림")
  loggedIn = true

  // 0. 기준 값. 앞 실행이 도중에 멈춰 시험용 직인이 남아 있으면 지우고 시작한다
  const settings = async () => (await api("GET", "/api/settings")).body
  if ((await settings()).school.seal !== null) await api("DELETE", "/api/settings/seal")
  const me = (await api("GET", "/api/auth/me")).body
  const students = (await api("GET", "/api/students")).body
  const haru = students.find((row) => row.display_code === "2-1-07"), loose = students.find((row) => row.display_code === "2-3-11")
  if (!haru?.latest_case || !loose) throw new Error("seed의 학생(2-1-07의 케이스, 2-3-11)이 없음. seed 직후의 DB에서 돌린다")
  const headLine = `${(await settings()).school.name} 학교장 (직인)`.trim() // 학교장의 줄: 직인을 넣어도 글은 그대로다(끝 글자 위에 그림이 놓일 뿐이다)
  const tabUrl = (tab) => `/exports?tab=${tab}${tab === "record" || tab === "certificate" ? `&student=${haru.id}` : ""}`
  const openTab = async (tab) => { await go(tabUrl(tab)); if (!(await waitFor("!!document.querySelector('.export-actions') && !!document.querySelector('.ledger-sheet .form-table, .doc-sheet .form-table')"))) throw new Error(`서류가 안 열림: ${tab}`); await sleep(400) }
  const openSection = async () => { await go("/settings?s=seal"); if (!(await waitFor("!!document.querySelector('.settings-seal')"))) throw new Error("설정의 직인 구역이 안 열림"); await sleep(300); return evaluate(SECTION) }
  const paper = async (armed) => { await printing(true); await arm(armed); await sleep(150); const look = await evaluate(CLOSING); await arm(false); await printing(false); return look }
  const tick = async (on) => { await evaluate(`(() => { const box = document.querySelector('.export-actions .seal-choice input'); if (box && box.checked !== ${on}) box.click() })()`); await sleep(250) }

  // 1. 올리기 전
  const empty = await openSection()
  check("설정에 '직인' 구역이 '학교' 바로 다음에 있다. 올리기 전에는 '직인 그림 등록' 버튼과 관인 규정 안내 한 줄뿐이다(미리 보기 없음, 버튼 위에 가르는 선 없음, 개발 서버에는 베타 테스트 안내도 없음)",
    empty !== null && empty.tabs[0] === "학교" && empty.tabs[1] === "직인" && empty.tab === "직인" && empty.title === "직인" && JSON.stringify(empty.buttons) === JSON.stringify(["직인 그림 등록"])
      && empty.preview === false && empty.rule === 0 && JSON.stringify(empty.notes) === JSON.stringify([RULE]) && empty.error === null && empty.overflow === false, empty)
  await openTab("ledger")
  const before = { actions: await evaluate(ACTIONS), screen: await evaluate(CLOSING), paper: await paper(false) }
  check("직인을 올리지 않은 학교의 서류는 전과 같다: '인쇄' 옆에 '직인 포함'이 없고, 맺음 부분의 학교장 줄은 '(직인)' 글자다(화면과 종이)",
    before.actions?.print === true && before.actions.choice === false && before.paper !== null && before.paper.headClass === "doc-head" && plain(before.paper, headLine), before)
  await go(`/cases/${haru.latest_case.id}`); await waitFor("!!document.querySelector('.case-head .print-button')")
  await press("document.querySelector('.case-head .print-button')", "케이스의 인쇄"); await waitFor("!!document.querySelector('.print-range')")
  const rangeBefore = await evaluate(RANGE)
  check("케이스의 인쇄 창에도 '직인 포함'이 없다", rangeBefore !== null && !rangeBefore.labels.includes("직인 포함"), rangeBefore)

  // 2. 설정에서 올린다(화면의 파일 고르기로). 시험용 그림은 이 페이지의 캔버스로 만든다: 붉은 네모와 '시험'. 하나는 투명한 배경(PNG), 하나는 흰 바탕(JPG)이다.
  //    네모(바깥 선까지 736px)는 900px 그림의 왼쪽 위로 치우쳐 있다(여백은 왼쪽 48, 위 96, 오른쪽 116, 아래 68): 올리면 둘레의 빈 곳이 잘려야 한다
  const draw = (kind) => evaluate(`(() => { const c = document.createElement('canvas'); c.width = 900; c.height = 900; const x = c.getContext('2d')
    if (${JSON.stringify(kind)} === 'image/jpeg') { x.fillStyle = '#fff'; x.fillRect(0, 0, 900, 900) }
    x.strokeStyle = '#d01c1f'; x.lineWidth = 36; x.strokeRect(66, 114, 700, 700); x.fillStyle = '#d01c1f'; x.font = 'bold 270px sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'
    x.fillText('시', 276, 474); x.fillText('험', 556, 474); return c.toDataURL(${JSON.stringify(kind)}, 0.92).split(',')[1] })()`)
  const pngFile = resolve(OUT, "seal_test.png"), jpgFile = resolve(OUT, "seal_test.jpg"), textFile = resolve(OUT, "seal_test.txt")
  writeFileSync(pngFile, Buffer.from(await draw("image/png"), "base64")); writeFileSync(jpgFile, Buffer.from(await draw("image/jpeg"), "base64")); writeFileSync(textFile, "그림이 아닌 파일")
  await openSection()
  await setFile(".settings-seal input[type=file]", textFile)
  await waitFor("!!document.querySelector('.settings-seal .form-error')", 4000)
  const refused = await evaluate(SECTION)
  check("그림이 아닌 파일을 고르면 그 자리에서 문구로 알리고 올리지 않는다",
    refused !== null && refused.error === UNREADABLE && refused.preview === false && (await settings()).school.seal === null, refused)
  // 저장된 그림을 받아 네 곳의 점을 읽는다: 왼쪽 위와 오른쪽 아래의 모서리, 왼쪽 가장자리의 가운데(셋 다 직인의 선이어야 한다), 선 안쪽의 빈 곳
  const STORED = `fetch('/api/settings/seal', { headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }).then(async (r) => { const bitmap = await createImageBitmap(await r.blob())
    const c = document.createElement('canvas'); c.width = bitmap.width; c.height = bitmap.height; const x = c.getContext('2d'); x.drawImage(bitmap, 0, 0)
    const at = (px, py) => [...x.getImageData(Math.round(px), Math.round(py), 1, 1).data]
    return { status: r.status, type: r.headers.get('content-type'), cache: r.headers.get('cache-control'), size: [bitmap.width, bitmap.height],
      corner: at(14, 14), far: at(bitmap.width - 15, bitmap.height - 15), edge: at(14, bitmap.height / 2), inside: at(bitmap.width * 0.1, bitmap.height * 0.1) } })`
  const red = (dot) => dot[0] > 180 && dot[1] < 80 && dot[3] === 255 // 직인의 선: 붉고 불투명
  const PREVIEW = "document.querySelector('.settings-seal .seal-preview img')"
  // 미리 보기에 지금 보이는 그림에서 선 안쪽의 빈 곳 한 점을 읽는다: 투명한 그림이면 알파 0, 흰 바탕의 그림이면 흰색
  const SHOWN = `(() => { const img = ${PREVIEW}; if (!img || !img.complete || !img.naturalWidth) return null
    const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight; const x = c.getContext('2d'); x.drawImage(img, 0, 0)
    return [...x.getImageData(Math.round(c.width * 0.1), Math.round(c.height * 0.1), 1, 1).data] })()`
  const shows = async (alpha, ms = 8000) => (await waitFor(`(() => { const dot = ${SHOWN}; return !!dot && dot[3] === ${alpha} })()`, ms)) ? evaluate(SHOWN) : null
  // 파일 칸에 넣고 다 올라갈 때까지 기다린다: 설정의 그림 크기(바이트)가 앞의 것과 달라지고 버튼이 다시 눌릴 때까지. 시험용 그림 둘은 크기가 다르다
  const put = async (file, before) => { await setFile(".settings-seal input[type=file]", file)
    for (let t = 0; t < 8000; t += 40) { const seal = (await settings()).school.seal
      if (seal !== null && seal.size !== before && (await evaluate("!document.querySelector('.settings-seal button[disabled]')"))) return seal
      await sleep(40) }
    throw new Error("그림이 올라가지 않음") }
  // 투명한 배경의 그림을 올린다('직인 그림 등록'이 여는 파일 칸)
  const meta = await put(pngFile, -1)
  const previewed = (await shows(0)) !== null
  const filled = await evaluate(SECTION)
  const stored = await evaluate(STORED)
  check("그림을 고르면 바로 올라가 미리 보기가 종이에 찍히는 크기(한 변 2.4cm)로 보인다. 버튼은 '변경'과 '삭제'이고 올린 사람과 때가 적힌다",
    previewed && filled !== null && filled.error === null && JSON.stringify(filled.buttons) === JSON.stringify(["변경", "삭제"]) && filled.image !== null && near(filled.image.width, SIDE) && near(filled.image.height, SIDE)
      && (filled.updated ?? "").startsWith(`등록: ${me.name} `) && JSON.stringify(filled.notes) === JSON.stringify([RULE]) && filled.overflow === false, filled)
  check("저장된 그림은 둘레의 빈 곳이 잘려 직인의 바깥 선이 그림의 가장자리다(한쪽으로 치우친 그림도 네 모서리가 선이다). 긴 변 600px PNG이고 선 안쪽의 투명한 배경은 그대로다. 서버는 캐시에 남기지 않게 보내고, 설정에는 종류와 올린 사람이 적힌다",
    stored.status === 200 && stored.type === "image/png" && stored.cache === "no-store" && JSON.stringify(stored.size) === JSON.stringify([600, 600])
      && red(stored.corner) && red(stored.far) && red(stored.edge) && stored.inside[3] === 0 && JSON.stringify(filled?.image?.natural) === JSON.stringify([600, 600])
      && meta !== null && meta.content_type === "image/png" && meta.uploaded_by === me.name && meta.size > 0, { stored, meta })
  // 바꾸기('변경'이 여는 것과 같은 파일 칸): 흰 바탕의 그림(JPG)으로 바꿨다가 곧바로 투명한 그림으로 되돌린다.
  // 서버가 적는 '올린 때'는 초까지다. 초가 막 바뀐 때에 맞춰 잇달아 올려 두 번이 같은 초에 들게 하고(초를 넘겼으면 다시 한다), 그때도 화면의 그림이 새 그림인지 본다
  let white = null, whiteMeta = null, whiteShown = null, back = null, backShown = null, tries = 0
  for (; tries < 4 && !(whiteMeta !== null && back !== null && whiteMeta.uploaded_at === back.uploaded_at); tries++) {
    await evaluate("new Promise((done) => setTimeout(done, 1000 - Date.now() % 1000 + 30))")
    whiteMeta = await put(jpgFile, meta.size)
    whiteShown = await shows(255, 3000)
    if (white === null) white = await evaluate(STORED)
    back = await put(pngFile, whiteMeta.size)
    backShown = await shows(0, 3000)
  }
  check("흰 바탕의 그림(JPG)으로 바꾸면 둘레의 흰 여백이 잘려 직인의 바깥 선이 그림의 가장자리가 되고, PNG로 바뀌어 저장된다(선 안쪽의 흰 바탕은 그대로). 미리 보기도 그 그림으로 바뀐다",
    white !== null && white.status === 200 && white.type === "image/png" && Math.max(...white.size) === 600 && Math.min(...white.size) >= 596 && red(white.corner) && red(white.far) && red(white.edge)
      && white.inside.every((value) => value >= 240) && whiteMeta.content_type === "image/png" && whiteShown !== null && whiteShown.every((value) => value >= 240), { white, whiteMeta, whiteShown })
  check("같은 초 안에 그림을 다시 바꿔도 미리 보기가 새 그림으로 바뀐다(서버가 적는 '올린 때'가 같아도 그림을 다시 받는다)",
    whiteMeta.uploaded_at === back.uploaded_at && backShown !== null && backShown[3] === 0 && back.size === meta.size, { tries, white: whiteMeta.uploaded_at, back: back.uploaded_at, backShown, sizes: [meta.size, whiteMeta.size, back.size] })
  await shot("seal_settings.png")

  // 3. 내보내기 서류 다섯
  for (const [tab, name] of TABS) {
    await openTab(tab)
    const offered = await waitFor("!!document.querySelector('.export-actions .seal-choice')")
    const off = { actions: await evaluate(ACTIONS), paper: await paper(true) } // 고르지 않았으면, 기록을 거친 인쇄여도 직인이 없다
    check(`${name}: '인쇄' 바로 옆에 '직인 포함'이 꺼진 채로 있고, 고르기 전의 서류는 전과 같다('(직인)' 글자)`,
      offered && off.actions.choice && off.actions.label === "직인 포함" && off.actions.checked === false && off.actions.next && off.actions.level && plain(off.paper, headLine) && off.paper.headClass === "doc-head", off)
    await tick(true)
    await waitFor("!!document.querySelector('.doc-seal')")
    const sealed = await paper(true), bypass = await paper(false)
    check(`${name}: '직인 포함'을 켜면 종이에서 직인이 한 변 2.4cm로 학교장 줄의 끝 글자 한가운데에 놓인다. 위의 서명 줄을 덮지 않고 맺음 부분 안에 있으며 '(직인)' 글자는 숨는다`, placed(sealed, headLine), sealed)
    check(`${name}: '인쇄' 버튼을 거치지 않은 인쇄에는 직인이 빠지고 '(직인)' 글자가 찍힌다. 줄의 여백과 맺음 부분의 높이가 고르기 전과 같다`,
      plain(bypass, headLine) && JSON.stringify(bypass.space) === JSON.stringify(off.paper.space) && near(bypass.box.height, off.paper.box.height, 0.5) && near(bypass.head.height, off.paper.head.height, 0.5), { bypass, before: off.paper })
    if (tab === "ledger" || tab === "certificate") { await evaluate("document.querySelector('.doc-seal')?.scrollIntoView({ block: 'center' })"); await shot(`seal_${tab}.png`) }
    await evaluate(SPY)
    await press("[...document.querySelectorAll('.export-actions button')].find((one) => one.innerText.trim() === '인쇄')", `${name}의 인쇄`)
    await waitFor("window.__seal.prints.length === 1", 5000)
    const first = await spied()
    await afterPrint(); await sleep(100)
    const disarmed = await evaluate("!document.documentElement.classList.contains('seal-armed')")
    check(`${name}: '인쇄'를 누르면 기록(서류 이름)이 먼저 남고 그 뒤에 인쇄 창이 열린다. 인쇄 창이 닫히면 다시 잠긴다`,
      first.calls.length === 1 && first.calls[0].method === "POST" && first.calls[0].status === 204 && first.calls[0].document === off.actions.title && first.prints.length === 1 && first.prints[0].armed === true
        && first.calls[0].at <= first.prints[0].at && disarmed, { first, title: off.actions.title, disarmed })
    if (tab === "ledger") {
      await evaluate("window.__seal.fail = true")
      await press("[...document.querySelectorAll('.export-actions button')].find((one) => one.innerText.trim() === '인쇄')", "기록이 안 될 때의 인쇄")
      await waitFor("!!document.querySelector('.export-actions .seal-error')", 5000)
      const failed = { spy: await spied(), actions: await evaluate(ACTIONS), armed: await evaluate("document.documentElement.classList.contains('seal-armed')") }
      check("기록을 남기지 못하면 인쇄 창을 열지 않고 그 자리에서 문구로 알린다(직인도 풀린 채다)",
        failed.spy.prints.length === 1 && failed.spy.calls.length === 1 && failed.armed === false && (failed.actions.error ?? "") !== "", failed)
      await evaluate("window.__seal.fail = false")
      await tick(false)
      const back = { actions: await evaluate(ACTIONS), paper: await paper(true) }
      await press("[...document.querySelectorAll('.export-actions button')].find((one) => one.innerText.trim() === '인쇄')", "직인 없이 인쇄")
      await sleep(400)
      const loose2 = await spied()
      check("'직인 포함'을 끄면 서류가 전으로 돌아가고, 그때의 인쇄는 기록 없이 바로 열린다",
        back.actions.checked === false && plain(back.paper, headLine) && back.paper.headClass === "doc-head" && loose2.prints.length === 2 && loose2.prints[1].armed === false && loose2.calls.length === 1, { back, loose2 })
      await tick(true)
      // 앱 안에서 홈으로 갔다가 뒤로 돌아온다(주소를 새로 여는 것이 아니다: 새로 열면 무엇이든 처음 값이 되어 이 검사가 아무것도 못 잡는다)
      await press("document.querySelector('a[href=\"/\"]')", "홈으로")
      const left = await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')")
      await evaluate("history.back()")
      const cameBack = await waitFor("location.pathname === '/exports' && !!document.querySelector('.export-actions .seal-choice')")
      await sleep(300)
      const again = await evaluate(ACTIONS)
      check("켜 둔 채 다른 화면에 갔다 오면 '직인 포함'은 다시 꺼져 있다(서류마다 그때그때 고른다)", left && cameBack && again !== null && again.choice && again.checked === false, { left, cameBack, again })
    }
  }

  // 4. 케이스와 학생 화면의 인쇄 창
  for (const [path, name] of [[`/cases/${haru.latest_case.id}`, "케이스"], [`/students/${loose.id}`, "케이스 없는 학생"]]) {
    await go(path); await waitFor("!!document.querySelector('.case-head .print-button')")
    await evaluate(SPY)
    const openRange = async () => { await press("document.querySelector('.case-head .print-button')", `${name}의 인쇄`); await waitFor("!!document.querySelector('.print-range')"); await waitFor("[...document.querySelectorAll('.print-range .export-options label')].some((one) => one.innerText.trim() === '직인 포함')", 6000); return evaluate(RANGE) }
    const sealBox = "[...document.querySelectorAll('.print-range .export-options label')].find((one) => one.innerText.trim() === '직인 포함')?.querySelector('input')"
    const opened = await openRange()
    await press(sealBox, "직인 포함"); await sleep(250)
    const sealed = await paper(true), bypass = await paper(false)
    await press("document.querySelector('.print-range .print-range-actions .fill-button')", "인쇄 창의 인쇄")
    await waitFor("window.__seal.prints.length === 1", 5000)
    const first = await spied()
    await afterPrint()
    check(`${name} 화면의 인쇄 창: '직인 포함'이 꺼진 채로 있고, 켜면 종이의 '${SHEET}' 맺음 부분에 직인이 규칙대로 놓인다. 버튼을 거치지 않은 인쇄에는 '(직인)' 글자가 찍힌다`,
      opened !== null && opened.labels[opened.labels.length - 1] === "직인 포함" && opened.checked === false && placed(sealed, headLine) && plain(bypass, headLine), { opened, sealed, bypass })
    check(`${name} 화면의 인쇄 창: '인쇄'를 누르면 서류 이름 '${SHEET}'으로 기록이 먼저 남고 그 뒤에 인쇄 창이 열린다`,
      first.calls.length === 1 && first.calls[0].status === 204 && first.calls[0].document === SHEET && first.prints.length === 1 && first.prints[0].armed === true && first.calls[0].at <= first.prints[0].at, first)
    await press("[...document.querySelectorAll('.print-range .line-button')].find((one) => one.innerText.trim() === '닫기')", "닫기"); await waitFor("!document.querySelector('.print-range')")
    const reopened = await openRange()
    check(`${name} 화면의 인쇄 창: 닫았다 열면 '직인 포함'은 다시 꺼져 있다`, reopened !== null && reopened.checked === false, reopened)
    if (name === "케이스") await shot("seal_range.png")
  }

  // 5. 태블릿(820, 손가락)
  await tablet(true)
  await openTab("ledger"); await waitFor("!!document.querySelector('.export-actions .seal-choice')")
  const touchActions = await evaluate(ACTIONS)
  await go(`/cases/${haru.latest_case.id}`); await waitFor("!!document.querySelector('.case-head .print-button')")
  await press("document.querySelector('.case-head .print-button')", "케이스의 인쇄"); await waitFor("[...document.querySelectorAll('.print-range .export-options label')].some((one) => one.innerText.trim() === '직인 포함')", 6000)
  const touchRange = await evaluate(RANGE)
  const touchSection = await openSection()
  await shot("seal_settings_820.png")
  check("태블릿(820, 손가락): '직인 포함'(내보내기와 인쇄 창)과 설정의 '변경', '삭제'가 40px 이상이고 가로로 넘치지 않는다",
    touchActions.height >= 40 && touchRange !== null && touchRange.height >= 40 && touchSection !== null && touchSection.lowest >= 40 && touchSection.overflow === false, { touchActions, touchRange, touchSection })
  await tablet(false)

  // 6. 삭제
  await openSection()
  await press("[...document.querySelectorAll('.settings-seal button')].find((one) => one.innerText.trim() === '삭제')", "삭제")
  await waitFor("!document.querySelector('.settings-seal .seal-preview')")
  const removed = await evaluate(SECTION)
  await openTab("ledger"); await sleep(600)
  const after = { actions: await evaluate(ACTIONS), paper: await paper(true), seal: (await settings()).school.seal }
  check("설정에서 삭제하면 미리 보기가 없어지고 '직인 그림 등록'으로 돌아간다. 서류에서도 '직인 포함'이 사라지고 '(직인)' 글자로 돌아간다",
    removed !== null && removed.preview === false && JSON.stringify(removed.buttons) === JSON.stringify(["직인 그림 등록"]) && removed.error === null && after.seal === null
      && after.actions.choice === false && plain(after.paper, headLine) && after.paper.headClass === "doc-head", { removed, after })

  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally {
  if (loggedIn) { try { await send("Emulation.setEmulatedMedia", { media: "" }); await api("DELETE", "/api/settings/seal") } catch { /* 도중에 멈췄어도 시험용 직인을 지우려 해 본다(없으면 404) */ } }
  try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ }
  process.exit(process.exitCode ?? 0)
}
