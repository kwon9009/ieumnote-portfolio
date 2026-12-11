// 넓은 화면의 틀 (F25-s, F25-x, F25-z, 결정 159와 162와 163): 메뉴 폭이 창 폭에 따라 넓어지고, 메뉴는 어느 크기에서나 창 왼쪽 끝에 붙으며, 내용 영역은 아주 넓은 화면에서도 메뉴 옆에서 창 오른쪽 끝까지 채우는지 본다. 기준에 못 미치면 종료 코드 1.
// 사용 중 지적(2026-12-10, 창 폭 2552px): 메뉴가 좁아서 화면이 가로로 너무 길어 보이고 한눈에 들어오지 않는다. 피드백 2번(2026-12-04)의 뒤쪽과 같은 말이다.
// 사용 중 지적(2026-12-11 오전, 같은 창): 틀을 통째로 가운데에 묶어 두니 양쪽 여백이 거슬린다. 그래서 내용 영역만 1920px로 묶고 남는 폭을 양쪽에 나눴다(F25-x).
// 사용 중 지적(2026-12-11 낮, 같은 창): 이제는 내용의 양옆에 여백이 생긴다. 그래서 내용 영역의 폭 상한과 옆 여백을 없앴다(F25-z).
//  1. 메뉴 폭: 창 폭 1440px 미만은 208px, 1440px부터 256px, 1920px부터 320px
//  2. 틀은 어느 크기에서나 창을 채우고 메뉴는 창 왼쪽 끝에 붙는다(사이드바 왼쪽에 선이 없다)
//  3. 내용 영역은 어느 크기에서나 메뉴 옆에서 창 오른쪽 끝까지 채운다(3440px 창에서도). 내용 영역에 폭 상한과 옆 여백이 없다
//  4. 넓은 화면에서 본문이 시작하는 자리(메뉴에서 24px)와 내용의 폭(내용 영역에서 양쪽 24px씩을 뺀 폭)은 화면마다 같다(결정 100). 세로 스크롤 막대가 폭을 차지하면 내용이 그만큼만 좁아지고 시작하는 자리는 그대로다
//  5. 메뉴를 접으면 어느 창에서나(2552, 2042, 1920) 접은 만큼 내용 영역이 넓어져 창을 채운다
//  6. 화면에 고정된 것: 알림 창은 사이드바 바로 옆, 창과 잠깐 뜨는 알림의 자리는 내용 영역의 가운데
// 자료를 만들거나 고치지 않는다(창을 열었다 닫고 메뉴를 접었다 편다). seed를 다시 하지 않아도 여러 번 돌릴 수 있다.
import { spawn } from "node:child_process"
import { rmSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9388, BASE = process.env.BASE || "http://localhost:5173"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/wide") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const PAD = 24, OPEN = 320, CLOSED = 64 // 내용 영역의 양쪽 여백, 넓은 화면에서 펴진 메뉴와 접힌 메뉴의 폭
// 창 크기와 그때의 메뉴 폭. 1919는 메뉴가 넓어지는 경계의 바로 앞이다. 2239와 2240은 F25-x에서 내용 영역이 상한(1920px)에 닿던 자리의 앞과 바로 그 자리라서, 상한이 되살아나면 여기서부터 어긋난다.
// 2042와 2552는 사용자의 화면 크기(2560 화면의 125% 배율과 100% 배율), 3440은 가로로 긴 모니터다
const SIZES = [[1280, 800, 208], [1440, 810, 256], [1919, 960, 256], [1920, 960, 320], [2042, 1013, 320], [2239, 1100, 320], [2240, 1100, 320], [2300, 1100, 320], [2552, 1265, 320], [3440, 1300, 320]]
const WIDE = [2552, 1265] // 넓은 화면의 대표(사용자의 화면): 내용 영역은 2552 - 320 = 2232px
const ROUTES = ["/", "/schedule", "/students", "/students/new", "/assess", "/assess/class", "/exports", "/settings"]
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* 앞 실행의 Edge가 아직 잡고 있으면 그대로 쓴다 */ }
spawn(EDGE, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "about:blank"], { stdio: "ignore" })
let ws, id = 0, total = 0, passed = 0; const pending = new Map()
const send = (method, params = {}) => new Promise((done) => { const n = ++id; pending.set(n, done); ws.send(JSON.stringify({ id: n, method, params })) })
const evaluate = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value
async function fill(selector, value) { await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event('input', { bubbles: true })) })()`) }
async function waitFor(expr, ms = 8000) { for (let t = 0; t < ms; t += 50) { if (await evaluate(expr)) return true; await sleep(50) } return false }
async function go(path) { await send("Page.navigate", { url: BASE + path }); await sleep(300); await waitFor("document.readyState === 'complete'"); await waitFor("!!document.querySelector('.app-main > :not(.app-notices)')"); await sleep(400) }
async function size(width, height) { await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false }); await sleep(350) }
function check(name, ok, detail = "") { total++; if (ok) passed++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok || detail === "" ? "" : `\n     ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`) }
const press = async (finder, label) => { if (!(await evaluate(`(() => { const el = ${finder}; if (!el || el.disabled) return false; el.click(); return true })()`))) throw new Error(`누를 것을 못 찾음: ${label}`) }
// 틀, 사이드바, 내용 영역, 화면의 뿌리(내용)가 놓인 자리와, 내용 영역에 계산된 폭 상한과 옆 여백. client는 세로 스크롤 막대를 뺀 창의 안쪽 폭이다
const BOX = `(() => {
  const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right), w: Math.round(r.width) } }
  const main = document.querySelector('.app-main'), nav = document.querySelector('.app-header')
  const root = main ? [...main.children].find((el) => !el.classList.contains('app-notices') && el.getBoundingClientRect().width > 0) : null
  const style = main ? getComputedStyle(main) : null
  return { vw: innerWidth, client: document.documentElement.clientWidth, over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    shell: box(document.querySelector('.app-shell')), nav: box(nav), main: box(main), root: box(root), edge: nav ? Math.round(parseFloat(getComputedStyle(nav).borderLeftWidth)) : null,
    cap: style ? style.maxWidth : null, ml: style ? style.marginLeft : null, mr: style ? style.marginRight : null }
})()`
// 메뉴와 내용 영역 사이에 남는 폭(없어야 한다), 내용 영역 오른쪽에 남는 폭(세로 스크롤 막대가 있으면 그 폭이다)
const left = (b) => (b.main && b.nav ? b.main.l - b.nav.r : null), right = (b) => (b.main ? b.vw - b.main.r : null)
const say = (b) => `창 ${b.vw}: 틀 ${b.shell?.l}에서 ${b.shell?.r}, 메뉴 ${b.nav?.l}에서 ${b.nav?.r}, 내용 영역 ${b.main?.l}에서 ${b.main?.r}(${b.main?.w}), 양쪽에 남는 폭 ${left(b)}와 ${right(b)}, 왼쪽 선 ${b.edge}px`
// 내용 영역이 메뉴(폭 menu) 옆에서 창의 안쪽 끝까지 채우는가
const fills = (b, menu) => !!b.main && b.nav?.w === menu && b.nav.l === 0 && left(b) === 0 && b.main.r === b.client && b.main.w === b.client - menu
const alertsButton = `[...document.querySelectorAll('.app-header .account button')].find((el) => el.innerText.includes('알림'))`

try {
  let targets; for (let i = 0; i < 60; i++) { try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); break } catch { await sleep(250) } }
  if (!targets) throw new Error(`Edge 디버깅 포트 ${PORT}에 붙지 못했습니다. EDGE(${EDGE})와 PROFILE(${PROFILE})을 확인하세요`)
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener("open", r))
  ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) } })
  await send("Page.enable"); await send("Runtime.enable")
  await size(1440, 810)
  await send("Page.navigate", { url: BASE + "/login" }); await waitFor("!!document.querySelector('input[type=email]')"); await sleep(300)
  await fill("input[type=email]", "seoyeon@school.kr"); await fill("input[type=password]", PASSWORD)
  await press("document.querySelector('button[type=submit]')", "로그인")
  if (!(await waitFor("location.pathname === '/' && !!document.querySelector('.app-header')"))) throw new Error("로그인하지 못했습니다. 서버 둘이 켜져 있는지, seed 계정의 비밀번호가 맞는지 확인하세요")
  await sleep(500)

  // 1, 2, 3. 창 크기마다 홈에서 잰다
  const rows = []
  for (const [width, height, menu] of SIZES) { await size(width, height); await go("/"); rows.push({ ...(await evaluate(BOX)), menu }) }
  check("메뉴 폭: 창 폭 1440px 미만은 208px, 1440px부터 256px, 1920px부터 320px", rows.every((b) => b.nav?.w === b.menu), rows.map((b) => `창 ${b.vw}: 메뉴 ${b.nav?.w}px(기준 ${b.menu})`).join(", "))
  check("틀은 어느 크기에서나 창을 채우고 메뉴는 창 왼쪽 끝에 붙는다(사이드바 왼쪽에 선이 없다)",
    rows.length === SIZES.length && rows.every((b) => b.shell?.l === 0 && b.shell.r === b.client && b.nav?.l === 0 && b.edge === 0), rows.map(say).join(" | "))
  check("내용 영역은 어느 크기에서나 메뉴 옆에서 창 오른쪽 끝까지 채운다(2552px와 3440px 창에서도 양쪽에 남는 폭이 없다)",
    rows.length === SIZES.length && rows.every((b) => fills(b, b.menu)), rows.map(say).join(" | "))
  check("내용 영역에 폭 상한과 옆 여백이 없다(계산된 max-width는 none, 옆 여백은 0px)",
    rows.length === SIZES.length && rows.every((b) => b.cap === "none" && b.ml === "0px" && b.mr === "0px"), rows.map((b) => `창 ${b.vw}: max-width ${b.cap}, 옆 여백 ${b.ml}와 ${b.mr}`).join(", "))
  check("어느 크기에서도 가로 넘침이 없다", rows.every((b) => b.over === 0), rows.map((b) => `창 ${b.vw}: ${b.over}px`).join(", "))

  // 4. 넓은 화면(2552)의 화면마다: 본문이 시작하는 자리와 내용의 폭
  await size(...WIDE)
  const screens = []
  for (const path of ROUTES) { await go(path); screens.push({ path, ...(await evaluate(BOX)) }) }
  check(`넓은 화면에서 본문이 시작하는 자리(메뉴에서 ${PAD}px)와 내용의 폭(내용 영역에서 양쪽 ${PAD}px씩을 뺀 폭)은 화면 ${ROUTES.length}개가 같다`,
    screens.every((b) => b.root && fills(b, OPEN) && b.root.l - b.nav.r === PAD && b.root.w === b.main.w - PAD * 2),
    screens.map((b) => `${b.path} 메뉴에서 ${b.root ? b.root.l - b.nav.r : "-"}px 폭 ${b.root?.w}(내용 영역 ${b.main?.w})`).join(", "))
  // 세로 스크롤 막대: 화면이 세로로 넘치는지는 자료에 달렸으므로, 같은 화면에서 막대가 없는 상태와 있는 상태를 직접 만들어 견준다.
  // 있는 상태는 화면을 길게 늘여 실제로 넘치게 한다. 막대가 폭을 차지하지 않고 내용 위에 겹쳐 뜨는 브라우저에서도 같은 것을 보도록, html의 오른쪽에 15px를 비워 막대를 흉내 낸 상태도 잰다
  await go("/students")
  const probe = async (css) => { await evaluate(`(() => { let el = document.getElementById('wide-probe'); if (!el) { el = document.createElement('style'); el.id = 'wide-probe'; document.head.appendChild(el) } el.textContent = ${JSON.stringify(css)} })()`); await sleep(300); return await evaluate(BOX) }
  const plain = await probe("html { overflow-y: hidden; }")
  const real = await probe("html { min-height: 4000px; }")
  const fake = await probe("html { overflow-y: hidden; margin-right: 15px; }")
  await probe("")
  check(`세로 스크롤 막대가 폭을 차지해도 본문이 시작하는 자리는 그대로이고 내용 영역은 막대의 왼쪽까지 채운다(실제 막대 ${real.vw - real.client}px와 흉내 낸 막대 15px)`,
    plain.client === plain.vw && fills(plain, OPEN) && !!plain.root &&
    fills(real, OPEN) && real.root?.l === plain.root.l && real.root.w === real.main.w - PAD * 2 &&
    fake.nav?.w === OPEN && left(fake) === 0 && fake.main.r === fake.vw - 15 && fake.root?.l === plain.root.l,
    `막대 없음 ${say(plain)} | 실제 막대 ${real.vw - real.client}px ${say(real)} | 흉내 낸 막대 15px ${say(fake)}`)

  // 5. 메뉴를 접었다 편다: 사용자의 화면(2552), 그 화면의 125% 배율(2042), 메뉴가 넓어지는 경계(1920).
  // 폭은 창의 안쪽 폭(client)으로 견준다: 홈이 세로로 넘쳐 스크롤 막대가 생기는 날에도 같은 판정이 되게
  const fold = async () => {
    const open = await evaluate(BOX)
    await press("document.querySelector('.nav-toggle')", "메뉴 접기"); await waitFor("document.querySelector('.app-header').getBoundingClientRect().width < 100"); await sleep(300)
    const closed = await evaluate(BOX)
    await press("document.querySelector('.nav-toggle')", "메뉴 펴기"); await waitFor("document.querySelector('.app-header').getBoundingClientRect().width > 300"); await sleep(300)
    return { open, closed, again: await evaluate(BOX) }
  }
  for (const [width, height] of [WIDE, [2042, 1013], [1920, 960]]) {
    await size(width, height); await go("/")
    const f = await fold()
    check(`${width}px 창에서 메뉴를 접으면 접은 만큼 내용 영역이 넓어져 창을 채운다(메뉴 ${OPEN}px에서 ${CLOSED}px로). 펴면 처음과 같다`,
      fills(f.open, OPEN) && fills(f.closed, CLOSED) && fills(f.again, OPEN) && f.again.main.w === f.open.main.w,
      `펴짐 ${say(f.open)} | 접힘 ${say(f.closed)} | 다시 ${say(f.again)}`)
  }

  // 6. 화면에 고정된 것: 알림 창(넓은 화면 2552와 1920), 일지 창, 잠깐 뜨는 알림의 자리
  const gaps = []
  for (const [width, height] of [WIDE, [1920, 960]]) {
    await size(width, height); await go("/")
    await press(alertsButton, "알림"); await waitFor("!!document.querySelector('.header-panel')"); await sleep(300)
    gaps.push(await evaluate(`(() => { const p = document.querySelector('.header-panel'), n = document.querySelector('.app-header'); return p ? { vw: innerWidth, gap: Math.round(p.getBoundingClientRect().left - n.getBoundingClientRect().right) } : { vw: innerWidth, gap: null } })()`))
    await press(alertsButton, "알림 닫기"); await sleep(200)
  }
  check("알림 창은 사이드바 바로 옆에서 열린다(틈 10px)", gaps.every((g) => g.gap === 10), gaps.map((g) => `창 ${g.vw}: 틈 ${g.gap}px`).join(", "))
  await size(...WIDE); await go("/")
  const middle = `(() => { const m = document.querySelector('.app-main').getBoundingClientRect(); return m.left + m.width / 2 })()`
  // 알림 자리(.toasts)는 늘 있지만 알림이 없으면 폭이 0이라 기준점만 재게 된다. 알림 상자 하나를 그 자리에 잠깐 넣어 상자의 가운데를 잰다(자료는 만들지 않는다)
  const toastAt = await evaluate(`(() => { const t = document.querySelector('.toasts'); if (!t) return null
    const box = document.createElement('div'); box.className = 'toast'; box.innerHTML = '<span class="toast-text">12월 14일 일정에 넣었습니다.</span>'; t.appendChild(box)
    const r = box.getBoundingClientRect(), at = r.width > 100 ? Math.round(r.left + r.width / 2 - ${middle}) : null
    box.remove(); return at })()`)
  await press(`[...document.querySelectorAll('.app-main button')].find((el) => el.innerText.trim() === '상담일지 추가')`, "상담일지 추가"); await waitFor("!!document.querySelector('.modal-backdrop .modal')"); await sleep(400)
  const modalAt = await evaluate(`(() => { const box = document.querySelector('.modal-backdrop .modal'); if (!box) return null; const r = box.getBoundingClientRect(); return Math.round(r.left + r.width / 2 - ${middle}) })()`)
  check("창은 내용 영역의 가운데에 뜬다", modalAt !== null && Math.abs(modalAt) <= 1, `가운데에서 ${modalAt}px 어긋남`)
  check("잠깐 뜨는 알림도 내용 영역의 가운데에 뜬다(알림 상자의 가운데를 잰다)", toastAt !== null && Math.abs(toastAt) <= 1, toastAt === null ? "알림 자리가 없거나 넣은 상자에 폭이 없음" : `가운데에서 ${toastAt}px 어긋남`)
  await go("/") // 연 창은 저장하지 않고 화면을 다시 열어 닫는다

  console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
} catch (err) {
  console.error(String(err?.message ?? err))
  process.exitCode = 1
} finally {
  try { await send("Browser.close") } catch { /* 붙지 못했거나 이미 닫혔다 */ }
  process.exit(process.exitCode ?? 0)
}
