// 넓은 화면의 틀 (F25-s, 결정 159): 메뉴 폭이 창 폭에 따라 넓어지고, 아주 넓은 화면에서는 틀(메뉴와 내용)의 폭이 묶여 화면 가운데에 놓이는지 본다. 기준에 못 미치면 종료 코드 1.
// 사용 중 지적(2026-12-10, 창 폭 2552px): 메뉴가 좁아서 화면이 가로로 너무 길어 보이고 한눈에 들어오지 않는다. 피드백 2번(2026-12-04)의 뒤쪽과 같은 말이다.
//  1. 메뉴 폭: 창 폭 1440px 미만은 208px, 1440px부터 256px, 1920px부터 320px
//  2. 창 폭 2112px 미만은 틀이 화면을 채운다. 2112px부터는 틀이 1952px이고 양옆에 같은 폭의 바탕이 남는다(80px 이상). 그때만 사이드바 왼쪽에 선이 있다
//  3. 넓은 화면에서도 본문은 메뉴 바로 옆에서 시작하고(결정 100) 내용의 폭은 1584px이다. 화면마다 같다
//  4. 메뉴를 접으면 틀의 자리는 그대로이고 내용이 그만큼 넓어진다
//  5. 화면에 고정된 것도 틀을 따라간다: 알림 창은 사이드바 바로 옆, 창과 잠깐 뜨는 알림의 자리는 내용 영역의 가운데
// 자료를 만들거나 고치지 않는다(창을 열었다 닫고 메뉴를 접었다 편다). seed를 다시 하지 않아도 여러 번 돌릴 수 있다.
import { spawn } from "node:child_process"
import { rmSync } from "node:fs"
import { resolve } from "node:path"
const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
const PORT = 9388, BASE = process.env.BASE || "http://localhost:5173"
const PROFILE = resolve(process.env.PROFILE || "e2e/profiles/wide") // 절대 경로로 바꿔 넘긴다. 상대 경로면 Edge가 뜨자마자 꺼진다
const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정 비밀번호
const SHELL = 1952, CONTENT = 1584, PAD = 24 // 틀의 폭 상한 = 메뉴 320 + 내용 1584 + 내용 양쪽 여백 24px씩
const CAP_FROM = 2112 // 이 창 폭부터 틀을 묶는다. 그보다 좁은 창에서 묶으면 양옆의 바탕이 80px보다 가는 띠가 된다
// 창 크기와 그때의 메뉴 폭. 1919와 2111은 경계의 바로 앞이다. 2042와 2552는 사용자의 화면 크기(2560 화면의 125% 배율과 100% 배율)
const SIZES = [[1280, 800, 208], [1440, 810, 256], [1919, 960, 256], [1920, 960, 320], [2042, 1013, 320], [2111, 1050, 320], [2112, 1050, 320], [2552, 1265, 320]]
const ROUTES = ["/", "/schedule", "/students", "/assess", "/exports", "/settings"]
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
// 틀, 사이드바, 화면의 뿌리(내용)가 놓인 자리. 오른쪽에 남는 폭은 창 폭(스크롤 막대 포함)에서 센다: 틀을 미는 값이 100vw로 계산되기 때문이다
const BOX = `(() => {
  const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right), w: Math.round(r.width) } }
  const main = document.querySelector('.app-main'), nav = document.querySelector('.app-header')
  const root = main ? [...main.children].find((el) => !el.classList.contains('app-notices') && el.getBoundingClientRect().width > 0) : null
  return { vw: innerWidth, client: document.documentElement.clientWidth, over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    shell: box(document.querySelector('.app-shell')), nav: box(nav), main: box(main), root: box(root), edge: nav ? Math.round(parseFloat(getComputedStyle(nav).borderLeftWidth)) : null }
})()`
const say = (b) => `창 ${b.vw}: 틀 ${b.shell?.l}에서 ${b.shell?.r}, 메뉴 ${b.nav?.w}, 내용 ${b.root?.l}에서 ${b.root?.r}(${b.root?.w}), 왼쪽 선 ${b.edge}px`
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

  // 1과 2. 창 크기마다 홈에서 잰다
  const rows = []
  for (const [width, height, menu] of SIZES) { await size(width, height); await go("/"); rows.push({ ...(await evaluate(BOX)), menu }) }
  check("메뉴 폭: 창 폭 1440px 미만은 208px, 1440px부터 256px, 1920px부터 320px", rows.every((b) => b.nav?.w === b.menu), rows.map((b) => `창 ${b.vw}: 메뉴 ${b.nav?.w}px(기준 ${b.menu})`).join(", "))
  const fits = rows.filter((b) => b.vw < CAP_FROM), spare = rows.filter((b) => b.vw >= CAP_FROM)
  check(`창 폭 ${CAP_FROM}px 미만은 틀이 화면을 채운다(양옆에 남는 폭 없음)`, fits.length === 6 && fits.every((b) => b.shell?.l === 0 && b.shell?.r === b.client), fits.map(say).join(" | "))
  check(`창 폭 ${CAP_FROM}px부터는 틀의 폭이 ${SHELL}px이고 화면 가운데에 놓인다(양옆에 남는 폭이 같고 80px 이상)`,
    spare.length === 2 && spare.every((b) => b.shell?.w === SHELL && b.shell.l >= 80 && Math.abs(b.shell.l - (b.vw - b.shell.r)) <= 1), spare.map(say).join(" | "))
  check("사이드바의 왼쪽 선은 틀 옆에 바탕이 남는 화면에만 있다", rows.every((b) => b.edge === (b.vw >= CAP_FROM ? 1 : 0)), rows.map((b) => `창 ${b.vw}: ${b.edge}px`).join(", "))
  check("어느 크기에서도 가로 넘침이 없다", rows.every((b) => b.over === 0), rows.map((b) => `창 ${b.vw}: ${b.over}px`).join(", "))

  // 3. 넓은 화면(2552)의 화면마다: 본문이 시작하는 자리와 내용의 폭
  const [wideW, wideH] = SIZES[SIZES.length - 1]
  await size(wideW, wideH)
  const screens = []
  for (const path of ROUTES) { await go(path); screens.push({ path, ...(await evaluate(BOX)) }) }
  check(`넓은 화면에서도 본문은 메뉴 바로 옆에서 시작하고 내용의 폭은 ${CONTENT}px이다(화면 ${ROUTES.length}개가 같다)`,
    screens.every((b) => b.root && b.root.l - b.nav.r === PAD && b.root.w === CONTENT), screens.map((b) => `${b.path} 시작 ${b.root ? b.root.l - b.nav.r : "-"}px 폭 ${b.root?.w}`).join(", "))

  // 4. 메뉴를 접었다 편다(틀의 자리는 그대로)
  await go("/")
  const open = await evaluate(BOX)
  await press("document.querySelector('.nav-toggle')", "메뉴 접기"); await waitFor("document.querySelector('.app-header').getBoundingClientRect().width < 100"); await sleep(300)
  const closed = await evaluate(BOX)
  await press("document.querySelector('.nav-toggle')", "메뉴 펴기"); await waitFor("document.querySelector('.app-header').getBoundingClientRect().width > 300"); await sleep(300)
  const again = await evaluate(BOX)
  check("메뉴를 접으면 틀의 자리는 그대로이고 내용이 그만큼 넓어진다. 펴면 처음과 같다",
    closed.nav.w === 64 && closed.shell.l === open.shell.l && closed.shell.r === open.shell.r && closed.root.w === SHELL - 64 - PAD * 2 && again.nav.w === open.nav.w && again.root.w === open.root.w,
    `펴짐 ${say(open)} | 접힘 ${say(closed)} | 다시 ${say(again)}`)

  // 5. 화면에 고정된 것: 알림 창(틀이 가운데 놓인 2552와 화면을 채우는 1920), 일지 창, 잠깐 뜨는 알림의 자리
  const gaps = []
  for (const [width, height] of [[wideW, wideH], [1920, 960]]) {
    await size(width, height); await go("/")
    await press(alertsButton, "알림"); await waitFor("!!document.querySelector('.header-panel')"); await sleep(300)
    gaps.push(await evaluate(`(() => { const p = document.querySelector('.header-panel'), n = document.querySelector('.app-header'); return p ? { vw: innerWidth, gap: Math.round(p.getBoundingClientRect().left - n.getBoundingClientRect().right) } : { vw: innerWidth, gap: null } })()`))
    await press(alertsButton, "알림 닫기"); await sleep(200)
  }
  check("알림 창은 사이드바 바로 옆에서 열린다(틈 10px)", gaps.every((g) => g.gap === 10), gaps.map((g) => `창 ${g.vw}: 틈 ${g.gap}px`).join(", "))
  await size(wideW, wideH); await go("/")
  const middle = `(() => { const m = document.querySelector('.app-main').getBoundingClientRect(); return m.left + m.width / 2 })()`
  const toastAt = await evaluate(`(() => { const t = document.querySelector('.toasts'); if (!t) return null; const r = t.getBoundingClientRect(); return Math.round(r.left + r.width / 2 - ${middle}) })()`)
  await press(`[...document.querySelectorAll('.app-main button')].find((el) => el.innerText.trim() === '상담일지 추가')`, "상담일지 추가"); await waitFor("!!document.querySelector('.modal-backdrop .modal')"); await sleep(400)
  const modalAt = await evaluate(`(() => { const box = document.querySelector('.modal-backdrop .modal'); if (!box) return null; const r = box.getBoundingClientRect(); return Math.round(r.left + r.width / 2 - ${middle}) })()`)
  check("창은 내용 영역의 가운데에 뜬다", modalAt !== null && Math.abs(modalAt) <= 1, `가운데에서 ${modalAt}px 어긋남`)
  check("잠깐 뜨는 알림의 자리도 내용 영역의 가운데다", toastAt !== null && Math.abs(toastAt) <= 1, `가운데에서 ${toastAt}px 어긋남`)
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
