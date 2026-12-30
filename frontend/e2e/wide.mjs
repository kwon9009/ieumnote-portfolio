// 창 폭 1280px부터 3440px까지 메뉴의 폭과 내용 영역이 규칙대로 놓이는지 검사한다
import { check, fail, finish, launch, sleep } from "./browser.mjs"

const PAD = 24
const OPEN = 320
const CLOSED = 64 // 내용 영역의 여백, 펼친 메뉴와 접힌 메뉴의 폭
// [창 폭, 창 높이, 메뉴 폭]. 1919는 메뉴가 넓어지는 경계의 바로 앞이다
const SIZES = [
  [1280, 800, 208],
  [1440, 810, 256],
  [1919, 960, 256],
  [1920, 960, 320],
  [2042, 1013, 320],
  [2239, 1100, 320],
  [2240, 1100, 320],
  [2300, 1100, 320],
  [2552, 1265, 320],
  [3440, 1300, 320],
]
const WIDE = [2552, 1265]
const ROUTES = [
  "/",
  "/schedule",
  "/students",
  "/students/new",
  "/assess",
  "/assess/class",
  "/exports",
  "/settings",
]

const browser = await launch()
const page = await browser.firstPage()
const { evaluate, waitFor, press, resize } = page

// 화면을 열고 내용이 그려질 때까지 기다린다
async function open(path) {
  await page.go(path)
  await waitFor("!!document.querySelector('.app-main > :not(.app-notices)')")
}

const BOX = `(() => {
  const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right), w: Math.round(r.width) } }
  const main = document.querySelector('.app-main'), nav = document.querySelector('.app-header')
  const root = main ? [...main.children].find((el) => !el.classList.contains('app-notices') && el.getBoundingClientRect().width > 0) : null
  const style = main ? getComputedStyle(main) : null
  return { vw: innerWidth, client: document.documentElement.clientWidth, over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    shell: box(document.querySelector('.app-shell')), nav: box(nav), main: box(main), root: box(root), edge: nav ? Math.round(parseFloat(getComputedStyle(nav).borderLeftWidth)) : null,
    cap: style ? style.maxWidth : null, ml: style ? style.marginLeft : null, mr: style ? style.marginRight : null }
})()`
const left = (b) => (b.main && b.nav ? b.main.l - b.nav.r : null)
const right = (b) => (b.main ? b.vw - b.main.r : null)
const say = (b) =>
  `창 ${b.vw}: 틀 ${b.shell?.l}에서 ${b.shell?.r}, 메뉴 ${b.nav?.l}에서 ${b.nav?.r}, 내용 영역 ${b.main?.l}에서 ${b.main?.r}(${b.main?.w}), 양쪽에 남는 폭 ${left(b)}와 ${right(b)}, 왼쪽 선 ${b.edge}px`
const fills = (b, menu) =>
  !!b.main &&
  b.nav?.w === menu &&
  b.nav.l === 0 &&
  left(b) === 0 &&
  b.main.r === b.client &&
  b.main.w === b.client - menu
const alertsButton = `[...document.querySelectorAll('.app-header .account button')].find((el) => el.innerText.includes('알림'))`

try {
  await page.login()

  // 1. 창 크기마다 홈
  const rows = []
  for (const [width, height, menu] of SIZES) {
    await resize(width, height)
    await open("/")
    rows.push({ ...(await evaluate(BOX)), menu })
  }
  check(
    "메뉴 폭: 창 폭 1440px 미만은 208px, 1440px부터 256px, 1920px부터 320px",
    rows.every((b) => b.nav?.w === b.menu),
    rows.map((b) => `창 ${b.vw}: 메뉴 ${b.nav?.w}px(기준 ${b.menu})`).join(", "),
  )
  check(
    "틀은 어느 크기에서나 창을 채우고 메뉴는 창 왼쪽 끝에 붙는다(사이드바 왼쪽에 선이 없다)",
    rows.length === SIZES.length &&
      rows.every(
        (b) => b.shell?.l === 0 && b.shell.r === b.client && b.nav?.l === 0 && b.edge === 0,
      ),
    rows.map(say).join(" | "),
  )
  check(
    "내용 영역은 어느 크기에서나 메뉴 옆에서 창 오른쪽 끝까지 채운다(2552px와 3440px 창에서도 양쪽에 남는 폭이 없다)",
    rows.length === SIZES.length && rows.every((b) => fills(b, b.menu)),
    rows.map(say).join(" | "),
  )
  check(
    "내용 영역에 폭 상한과 옆 여백이 없다(계산된 max-width는 none, 옆 여백은 0px)",
    rows.length === SIZES.length &&
      rows.every((b) => b.cap === "none" && b.ml === "0px" && b.mr === "0px"),
    rows.map((b) => `창 ${b.vw}: max-width ${b.cap}, 옆 여백 ${b.ml}와 ${b.mr}`).join(", "),
  )
  check(
    "어느 크기에서도 가로 넘침이 없다",
    rows.every((b) => b.over === 0),
    rows.map((b) => `창 ${b.vw}: ${b.over}px`).join(", "),
  )

  // 2. 넓은 화면(2552px)의 모든 화면
  await resize(...WIDE)
  const screens = []
  for (const path of ROUTES) {
    await open(path)
    screens.push({ path, ...(await evaluate(BOX)) })
  }
  check(
    `넓은 화면에서 본문이 시작하는 자리(메뉴에서 ${PAD}px)와 내용의 폭(내용 영역에서 양쪽 ${PAD}px씩을 뺀 폭)은 화면 ${ROUTES.length}개가 같다`,
    screens.every(
      (b) =>
        b.root && fills(b, OPEN) && b.root.l - b.nav.r === PAD && b.root.w === b.main.w - PAD * 2,
    ),
    screens
      .map(
        (b) =>
          `${b.path} 메뉴에서 ${b.root ? b.root.l - b.nav.r : "-"}px 폭 ${b.root?.w}(내용 영역 ${b.main?.w})`,
      )
      .join(", "),
  )
  // 스크롤 막대가 있을 때와 없을 때
  await open("/students")
  const probe = async (css) => {
    await evaluate(
      `(() => { let el = document.getElementById('wide-probe'); if (!el) { el = document.createElement('style'); el.id = 'wide-probe'; document.head.appendChild(el) } el.textContent = ${JSON.stringify(css)} })()`,
    )
    await sleep(300)
    return await evaluate(BOX)
  }
  const plain = await probe("html { overflow-y: hidden; }")
  const real = await probe("html { min-height: 4000px; }")
  const fake = await probe("html { overflow-y: hidden; margin-right: 15px; }")
  await probe("")
  check(
    `세로 스크롤 막대가 폭을 차지해도 본문이 시작하는 자리는 그대로이고 내용 영역은 막대의 왼쪽까지 채운다(실제 막대 ${real.vw - real.client}px와 흉내 낸 막대 15px)`,
    plain.client === plain.vw &&
      fills(plain, OPEN) &&
      !!plain.root &&
      fills(real, OPEN) &&
      real.root?.l === plain.root.l &&
      real.root.w === real.main.w - PAD * 2 &&
      fake.nav?.w === OPEN &&
      left(fake) === 0 &&
      fake.main.r === fake.vw - 15 &&
      fake.root?.l === plain.root.l,
    `막대 없음 ${say(plain)} | 실제 막대 ${real.vw - real.client}px ${say(real)} | 흉내 낸 막대 15px ${say(fake)}`,
  )

  // 3. 메뉴 접기
  const fold = async () => {
    const open = await evaluate(BOX)
    await press("document.querySelector('.nav-toggle')", "메뉴 접기")
    await waitFor("document.querySelector('.app-header').getBoundingClientRect().width < 100")
    await sleep(300)
    const closed = await evaluate(BOX)
    await press("document.querySelector('.nav-toggle')", "메뉴 펴기")
    await waitFor("document.querySelector('.app-header').getBoundingClientRect().width > 300")
    await sleep(300)
    return { open, closed, again: await evaluate(BOX) }
  }
  for (const [width, height] of [WIDE, [2042, 1013], [1920, 960]]) {
    await resize(width, height)
    await open("/")
    const f = await fold()
    check(
      `${width}px 창에서 메뉴를 접으면 접은 만큼 내용 영역이 넓어져 창을 채운다(메뉴 ${OPEN}px에서 ${CLOSED}px로). 펴면 처음과 같다`,
      fills(f.open, OPEN) &&
        fills(f.closed, CLOSED) &&
        fills(f.again, OPEN) &&
        f.again.main.w === f.open.main.w,
      `펴짐 ${say(f.open)} | 접힘 ${say(f.closed)} | 다시 ${say(f.again)}`,
    )
  }

  // 4. 알림 창, 모달, 토스트의 위치
  const gaps = []
  for (const [width, height] of [WIDE, [1920, 960]]) {
    await resize(width, height)
    await open("/")
    await press(alertsButton, "알림")
    await waitFor("!!document.querySelector('.header-panel')")
    await sleep(300)
    gaps.push(
      await evaluate(
        `(() => { const p = document.querySelector('.header-panel'), n = document.querySelector('.app-header'); return p ? { vw: innerWidth, gap: Math.round(p.getBoundingClientRect().left - n.getBoundingClientRect().right) } : { vw: innerWidth, gap: null } })()`,
      ),
    )
    await press(alertsButton, "알림 닫기")
    await sleep(200)
  }
  check(
    "알림 창은 사이드바 바로 옆에서 열린다(틈 10px)",
    gaps.every((g) => g.gap === 10),
    gaps.map((g) => `창 ${g.vw}: 틈 ${g.gap}px`).join(", "),
  )
  await resize(...WIDE)
  await open("/")
  const middle = `(() => { const m = document.querySelector('.app-main').getBoundingClientRect(); return m.left + m.width / 2 })()`
  // 토스트는 떠 있을 때만 폭이 있어 하나를 넣고 잰다
  const toastAt =
    await evaluate(`(() => { const t = document.querySelector('.toasts'); if (!t) return null
    const box = document.createElement('div'); box.className = 'toast'; box.innerHTML = '<span class="toast-text">12월 14일 일정에 넣었습니다.</span>'; t.appendChild(box)
    const r = box.getBoundingClientRect(), at = r.width > 100 ? Math.round(r.left + r.width / 2 - ${middle}) : null
    box.remove(); return at })()`)
  await press(
    `[...document.querySelectorAll('.app-main button')].find((el) => el.innerText.trim() === '상담일지 추가')`,
    "상담일지 추가",
  )
  await waitFor("!!document.querySelector('.modal-backdrop .modal')")
  await sleep(400)
  const modalAt = await evaluate(
    `(() => { const box = document.querySelector('.modal-backdrop .modal'); if (!box) return null; const r = box.getBoundingClientRect(); return Math.round(r.left + r.width / 2 - ${middle}) })()`,
  )
  check(
    "창은 내용 영역의 가운데에 뜬다",
    modalAt !== null && Math.abs(modalAt) <= 1,
    `가운데에서 ${modalAt}px 어긋남`,
  )
  check(
    "잠깐 뜨는 알림도 내용 영역의 가운데에 뜬다(알림 상자의 가운데를 잰다)",
    toastAt !== null && Math.abs(toastAt) <= 1,
    toastAt === null
      ? "알림 자리가 없거나 넣은 상자에 폭이 없음"
      : `가운데에서 ${toastAt}px 어긋남`,
  )
  await open("/")
} catch (err) {
  fail(err)
} finally {
  await finish(browser)
}
