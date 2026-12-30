// 설정에 올린 직인이 서류의 학교장 줄에 규칙대로 놓이는지 검사한다
// 한 변 2.4cm, 끝 글자가 인영의 가운데(「국립 각급 학교 관인규칙」 제6조와 별표)
import { writeFileSync } from "node:fs"
import { resolve } from "node:path"
import { OUT, check, fail, finish, launch, localOnly, sleep } from "./browser.mjs"

const SIDE = (2.4 * 96) / 2.54 // 2.4cm를 px로 바꾼 값
const SHEET = "상담 및 검사 기록"
const RULE = "직인을 넣어 인쇄할 때는 학교의 관인 규정(학교장 승인, 관인 관리대장 기록)을 따릅니다."
const UNREADABLE = "그림 파일을 읽을 수 없습니다. PNG, JPG, WEBP 파일을 골라 주세요."
const TABS = [
  ["ledger", "상담관리대장"],
  ["results", "검사 결과"],
  ["summary", "실적 집계"],
  ["record", "학생별 상담기록"],
  ["certificate", "상담 사실 확인서"],
]

localOnly("학교 설정에 시험용 직인 그림을 올립니다")

const browser = await launch()
const page = await browser.firstPage()
const { send, evaluate, waitFor, go, press, api, resize, printing, shot } = page
let loggedIn = false

const near = (a, b, by = 0.75) =>
  typeof a === "number" && typeof b === "number" && Math.abs(a - b) <= by
const arm = (on) =>
  evaluate(`document.documentElement.classList.${on ? "add" : "remove"}('seal-armed')`)
// 파일 선택 칸에 파일을 넣는다
async function setFile(selector, path) {
  const found = await send("Runtime.evaluate", {
    expression: `document.querySelector(${JSON.stringify(selector)})`,
  })
  const objectId = found.result?.result?.objectId
  if (!objectId) throw new Error(`파일 칸을 못 찾음: ${selector}`)
  const done = await send("DOM.setFileInputFiles", { files: [path], objectId })
  if (done.error) throw new Error(`파일을 넣지 못함: ${JSON.stringify(done.error)}`)
  await evaluate(
    `(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (el && el.files.length > 0) el.dispatchEvent(new Event('change', { bubbles: true })) })()`,
  )
}

const CLOSING = `(() => { const on = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 }
  const box = [...document.querySelectorAll('.doc-closing')].filter(on).pop(); if (!box) return null
  const rect = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height, cx: r.left + r.width / 2, cy: r.top + r.height / 2 } }
  const head = box.querySelector('.doc-head'), seal = box.querySelector('.doc-seal'), anchor = box.querySelector('.doc-seal-anchor'), mark = head ? head.querySelector('.doc-sign-mark') : null
  const style = head ? getComputedStyle(head) : null, shown = (el) => !!el && getComputedStyle(el).display !== 'none'
  return { headClass: head ? head.className : null, text: head ? head.textContent : null, seal: shown(seal) ? rect(seal) : null, loaded: seal ? seal.complete && seal.naturalWidth > 0 : null,
    blend: seal ? getComputedStyle(seal).mixBlendMode : null, anchor: rect(anchor), last: anchor ? anchor.textContent : null, mark: shown(mark), lines: rect(box.querySelector('.doc-sign-lines')), box: rect(box), head: rect(head),
    space: style ? [style.marginTop, style.marginBottom, style.paddingTop, style.paddingBottom] : null, armed: document.documentElement.classList.contains('seal-armed') } })()`
const ACTIONS = `(() => { const row = document.querySelector('.export-actions'); if (!row) return null
  const choice = row.querySelector('.seal-choice'), box = choice ? choice.querySelector('input') : null, print = [...row.querySelectorAll('button')].find((one) => one.innerText.trim() === '인쇄')
  const c = choice ? choice.getBoundingClientRect() : null, p = print ? print.getBoundingClientRect() : null, next = print ? print.nextElementSibling : null
  return { choice: !!choice, label: choice ? choice.innerText.trim() : null, checked: box ? box.checked : null, print: !!print, next: next === choice,
    level: c && p ? Math.abs((c.top + c.height / 2) - (p.top + p.height / 2)) <= 2 && c.left >= p.right - 1 : null, height: c ? Math.round(c.height) : null,
    error: row.querySelector('.seal-error') ? row.querySelector('.seal-error').innerText.trim() : null, title: document.querySelector('.sheet-title') ? document.querySelector('.sheet-title').innerText.trim() : null } })()`
const RANGE = `(() => { const box = document.querySelector('.print-range'); if (!box) return null
  const labels = [...box.querySelectorAll('.export-options label')], seal = labels.find((one) => one.innerText.trim() === '직인 포함')
  return { labels: labels.map((one) => one.innerText.trim()), checked: seal ? seal.querySelector('input').checked : null, height: seal ? Math.round(seal.getBoundingClientRect().height) : null,
    error: box.querySelector('.form-error') ? box.querySelector('.form-error').innerText.trim() : null } })()`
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
// 인쇄 창을 열지 않고 기록 요청과 인쇄의 순서를 적어 둔다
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
// 직인이 끝 글자의 가운데에 있고 '(직인)' 글자는 숨는지
const placed = (look, headLine) =>
  look !== null &&
  look.seal !== null &&
  look.loaded === true &&
  near(look.seal.width, SIDE) &&
  near(look.seal.height, SIDE) &&
  near(look.seal.cx, look.anchor?.cx, 1) &&
  near(look.seal.cy, look.anchor?.cy, 1) &&
  look.last === "장" &&
  look.mark === false &&
  look.text === headLine &&
  look.seal.top >= look.lines.bottom - 0.5 &&
  look.seal.bottom <= look.box.bottom + 0.5 &&
  look.blend === "multiply"
const plain = (look, headLine) =>
  look !== null && look.seal === null && look.mark === true && look.text === headLine

try {
  await send("DOM.enable")
  await page.login()
  loggedIn = true

  // 이전 실행이 도중에 멈춰 직인이 남아 있으면 지우고 시작한다
  const settings = async () => (await api("GET", "/api/settings")).body
  if ((await settings()).school.seal !== null) await api("DELETE", "/api/settings/seal")
  const me = (await api("GET", "/api/auth/me")).body
  const students = (await api("GET", "/api/students")).body
  const haru = students.find((row) => row.display_code === "2-1-07")
  const loose = students.find((row) => row.display_code === "2-3-11")
  if (!haru?.latest_case || !loose)
    throw new Error("seed의 학생(2-1-07의 케이스, 2-3-11)이 없음. seed 직후의 DB에서 돌린다")
  const headLine = `${(await settings()).school.name} 학교장 (직인)`.trim()
  const tabUrl = (tab) =>
    `/exports?tab=${tab}${tab === "record" || tab === "certificate" ? `&student=${haru.id}` : ""}`
  const openTab = async (tab) => {
    await go(tabUrl(tab))
    if (
      !(await waitFor(
        "!!document.querySelector('.export-actions') && !!document.querySelector('.ledger-sheet .form-table, .doc-sheet .form-table')",
      ))
    )
      throw new Error(`서류가 안 열림: ${tab}`)
    await sleep(400)
  }
  const openSection = async () => {
    await go("/settings?s=seal")
    if (!(await waitFor("!!document.querySelector('.settings-seal')")))
      throw new Error("설정의 직인 구역이 안 열림")
    await sleep(300)
    return evaluate(SECTION)
  }
  const paper = async (armed) => {
    await printing(true)
    await arm(armed)
    await sleep(150)
    const look = await evaluate(CLOSING)
    await arm(false)
    await printing(false)
    return look
  }
  const tick = async (on) => {
    await evaluate(
      `(() => { const box = document.querySelector('.export-actions .seal-choice input'); if (box && box.checked !== ${on}) box.click() })()`,
    )
    await sleep(250)
  }

  // 1. 올리기 전
  const empty = await openSection()
  check(
    "설정에 '직인' 구역이 '학교' 바로 다음에 있다. 올리기 전에는 '직인 그림 등록' 버튼과 관인 규정 안내 한 줄뿐이다(미리 보기 없음, 버튼 위에 가르는 선 없음, 개발 서버에는 베타 테스트 안내도 없음)",
    empty !== null &&
      empty.tabs[0] === "학교" &&
      empty.tabs[1] === "직인" &&
      empty.tab === "직인" &&
      empty.title === "직인" &&
      JSON.stringify(empty.buttons) === JSON.stringify(["직인 그림 등록"]) &&
      empty.preview === false &&
      empty.rule === 0 &&
      JSON.stringify(empty.notes) === JSON.stringify([RULE]) &&
      empty.error === null &&
      empty.overflow === false,
    empty,
  )
  await openTab("ledger")
  const before = {
    actions: await evaluate(ACTIONS),
    screen: await evaluate(CLOSING),
    paper: await paper(false),
  }
  check(
    "직인을 올리지 않은 학교의 서류는 전과 같다: '인쇄' 옆에 '직인 포함'이 없고, 맺음 부분의 학교장 줄은 '(직인)' 글자다(화면과 종이)",
    before.actions?.print === true &&
      before.actions.choice === false &&
      before.paper !== null &&
      before.paper.headClass === "doc-head" &&
      plain(before.paper, headLine),
    before,
  )
  await go(`/cases/${haru.latest_case.id}`)
  await waitFor("!!document.querySelector('.case-head .print-button')")
  await press("document.querySelector('.case-head .print-button')", "케이스의 인쇄")
  await waitFor("!!document.querySelector('.print-range')")
  const rangeBefore = await evaluate(RANGE)
  check(
    "케이스의 인쇄 창에도 '직인 포함'이 없다",
    rangeBefore !== null && !rangeBefore.labels.includes("직인 포함"),
    rangeBefore,
  )

  // 2. 설정에서 올리기. 시험용 그림은 캔버스로 만든다(투명한 배경의 PNG와 흰 바탕의 JPG)
  const draw = (kind) =>
    evaluate(`(() => { const c = document.createElement('canvas'); c.width = 900; c.height = 900; const x = c.getContext('2d')
    if (${JSON.stringify(kind)} === 'image/jpeg') { x.fillStyle = '#fff'; x.fillRect(0, 0, 900, 900) }
    x.strokeStyle = '#d01c1f'; x.lineWidth = 36; x.strokeRect(66, 114, 700, 700); x.fillStyle = '#d01c1f'; x.font = 'bold 270px sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'
    x.fillText('시', 276, 474); x.fillText('험', 556, 474); return c.toDataURL(${JSON.stringify(kind)}, 0.92).split(',')[1] })()`)
  const pngFile = resolve(OUT, "seal_test.png")
  const jpgFile = resolve(OUT, "seal_test.jpg")
  const textFile = resolve(OUT, "seal_test.txt")
  writeFileSync(pngFile, Buffer.from(await draw("image/png"), "base64"))
  writeFileSync(jpgFile, Buffer.from(await draw("image/jpeg"), "base64"))
  writeFileSync(textFile, "그림이 아닌 파일")
  await openSection()
  await setFile(".settings-seal input[type=file]", textFile)
  await waitFor("!!document.querySelector('.settings-seal .form-error')", 4000)
  const refused = await evaluate(SECTION)
  check(
    "그림이 아닌 파일을 고르면 그 자리에서 문구로 알리고 올리지 않는다",
    refused !== null &&
      refused.error === UNREADABLE &&
      refused.preview === false &&
      (await settings()).school.seal === null,
    refused,
  )
  const STORED = `fetch('/api/settings/seal', { headers: { Authorization: 'Bearer ' + localStorage.getItem('ieumnote.token') } }).then(async (r) => { const bitmap = await createImageBitmap(await r.blob())
    const c = document.createElement('canvas'); c.width = bitmap.width; c.height = bitmap.height; const x = c.getContext('2d'); x.drawImage(bitmap, 0, 0)
    const at = (px, py) => [...x.getImageData(Math.round(px), Math.round(py), 1, 1).data]
    return { status: r.status, type: r.headers.get('content-type'), cache: r.headers.get('cache-control'), size: [bitmap.width, bitmap.height],
      corner: at(14, 14), far: at(bitmap.width - 15, bitmap.height - 15), edge: at(14, bitmap.height / 2), inside: at(bitmap.width * 0.1, bitmap.height * 0.1) } })`
  const red = (dot) => dot[0] > 180 && dot[1] < 80 && dot[3] === 255
  const PREVIEW = "document.querySelector('.settings-seal .seal-preview img')"
  const SHOWN = `(() => { const img = ${PREVIEW}; if (!img || !img.complete || !img.naturalWidth) return null
    const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight; const x = c.getContext('2d'); x.drawImage(img, 0, 0)
    return [...x.getImageData(Math.round(c.width * 0.1), Math.round(c.height * 0.1), 1, 1).data] })()`
  const shows = async (alpha, ms = 8000) =>
    (await waitFor(`(() => { const dot = ${SHOWN}; return !!dot && dot[3] === ${alpha} })()`, ms))
      ? evaluate(SHOWN)
      : null
  const put = async (file, before) => {
    await setFile(".settings-seal input[type=file]", file)
    for (let t = 0; t < 8000; t += 40) {
      const seal = (await settings()).school.seal
      if (
        seal !== null &&
        seal.size !== before &&
        (await evaluate("!document.querySelector('.settings-seal button[disabled]')"))
      )
        return seal
      await sleep(40)
    }
    throw new Error("그림이 올라가지 않음")
  }
  const meta = await put(pngFile, -1)
  const previewed = (await shows(0)) !== null
  const filled = await evaluate(SECTION)
  const stored = await evaluate(STORED)
  check(
    "그림을 고르면 바로 올라가 미리 보기가 종이에 찍히는 크기(한 변 2.4cm)로 보인다. 버튼은 '변경'과 '삭제'이고 올린 사람과 때가 적힌다",
    previewed &&
      filled !== null &&
      filled.error === null &&
      JSON.stringify(filled.buttons) === JSON.stringify(["변경", "삭제"]) &&
      filled.image !== null &&
      near(filled.image.width, SIDE) &&
      near(filled.image.height, SIDE) &&
      (filled.updated ?? "").startsWith(`등록: ${me.name} `) &&
      JSON.stringify(filled.notes) === JSON.stringify([RULE]) &&
      filled.overflow === false,
    filled,
  )
  check(
    "저장된 그림은 둘레의 빈 곳이 잘려 직인의 바깥 선이 그림의 가장자리다(한쪽으로 치우친 그림도 네 모서리가 선이다). 긴 변 600px PNG이고 선 안쪽의 투명한 배경은 그대로다. 서버는 캐시에 남기지 않게 보내고, 설정에는 종류와 올린 사람이 적힌다",
    stored.status === 200 &&
      stored.type === "image/png" &&
      stored.cache === "no-store" &&
      JSON.stringify(stored.size) === JSON.stringify([600, 600]) &&
      red(stored.corner) &&
      red(stored.far) &&
      red(stored.edge) &&
      stored.inside[3] === 0 &&
      JSON.stringify(filled?.image?.natural) === JSON.stringify([600, 600]) &&
      meta !== null &&
      meta.content_type === "image/png" &&
      meta.uploaded_by === me.name &&
      meta.size > 0,
    { stored, meta },
  )
  // 같은 초에 두 번 바꿔도 화면의 그림이 새 그림이어야 한다
  let white = null
  let whiteMeta = null
  let whiteShown = null
  let back = null
  let backShown = null
  let tries = 0
  for (
    ;
    tries < 4 &&
    !(whiteMeta !== null && back !== null && whiteMeta.uploaded_at === back.uploaded_at);
    tries++
  ) {
    await evaluate("new Promise((done) => setTimeout(done, 1000 - Date.now() % 1000 + 30))")
    whiteMeta = await put(jpgFile, meta.size)
    whiteShown = await shows(255, 3000)
    if (white === null) white = await evaluate(STORED)
    back = await put(pngFile, whiteMeta.size)
    backShown = await shows(0, 3000)
  }
  check(
    "흰 바탕의 그림(JPG)으로 바꾸면 둘레의 흰 여백이 잘려 직인의 바깥 선이 그림의 가장자리가 되고, PNG로 바뀌어 저장된다(선 안쪽의 흰 바탕은 그대로). 미리 보기도 그 그림으로 바뀐다",
    white !== null &&
      white.status === 200 &&
      white.type === "image/png" &&
      Math.max(...white.size) === 600 &&
      Math.min(...white.size) >= 596 &&
      red(white.corner) &&
      red(white.far) &&
      red(white.edge) &&
      white.inside.every((value) => value >= 240) &&
      whiteMeta.content_type === "image/png" &&
      whiteShown !== null &&
      whiteShown.every((value) => value >= 240),
    { white, whiteMeta, whiteShown },
  )
  check(
    "같은 초 안에 그림을 다시 바꿔도 미리 보기가 새 그림으로 바뀐다(서버가 적는 '올린 때'가 같아도 그림을 다시 받는다)",
    whiteMeta.uploaded_at === back.uploaded_at &&
      backShown !== null &&
      backShown[3] === 0 &&
      back.size === meta.size,
    {
      tries,
      white: whiteMeta.uploaded_at,
      back: back.uploaded_at,
      backShown,
      sizes: [meta.size, whiteMeta.size, back.size],
    },
  )
  await shot("seal_settings.png")

  // 3. 서류 다섯
  for (const [tab, name] of TABS) {
    await openTab(tab)
    const offered = await waitFor("!!document.querySelector('.export-actions .seal-choice')")
    const off = { actions: await evaluate(ACTIONS), paper: await paper(true) }
    check(
      `${name}: '인쇄' 바로 옆에 '직인 포함'이 꺼진 채로 있고, 고르기 전의 서류는 전과 같다('(직인)' 글자)`,
      offered &&
        off.actions.choice &&
        off.actions.label === "직인 포함" &&
        off.actions.checked === false &&
        off.actions.next &&
        off.actions.level &&
        plain(off.paper, headLine) &&
        off.paper.headClass === "doc-head",
      off,
    )
    await tick(true)
    await waitFor("!!document.querySelector('.doc-seal')")
    const sealed = await paper(true)
    const bypass = await paper(false)
    check(
      `${name}: '직인 포함'을 켜면 종이에서 직인이 한 변 2.4cm로 학교장 줄의 끝 글자 한가운데에 놓인다. 위의 서명 줄을 덮지 않고 맺음 부분 안에 있으며 '(직인)' 글자는 숨는다`,
      placed(sealed, headLine),
      sealed,
    )
    check(
      `${name}: '인쇄' 버튼을 거치지 않은 인쇄에는 직인이 빠지고 '(직인)' 글자가 찍힌다. 줄의 여백과 맺음 부분의 높이가 고르기 전과 같다`,
      plain(bypass, headLine) &&
        JSON.stringify(bypass.space) === JSON.stringify(off.paper.space) &&
        near(bypass.box.height, off.paper.box.height, 0.5) &&
        near(bypass.head.height, off.paper.head.height, 0.5),
      { bypass, before: off.paper },
    )
    if (tab === "ledger" || tab === "certificate") {
      await evaluate("document.querySelector('.doc-seal')?.scrollIntoView({ block: 'center' })")
      await shot(`seal_${tab}.png`)
    }
    await evaluate(SPY)
    await press(
      "[...document.querySelectorAll('.export-actions button')].find((one) => one.innerText.trim() === '인쇄')",
      `${name}의 인쇄`,
    )
    await waitFor("window.__seal.prints.length === 1", 5000)
    const first = await spied()
    await afterPrint()
    await sleep(100)
    const disarmed = await evaluate("!document.documentElement.classList.contains('seal-armed')")
    check(
      `${name}: '인쇄'를 누르면 기록(서류 이름)이 먼저 남고 그 뒤에 인쇄 창이 열린다. 인쇄 창이 닫히면 다시 잠긴다`,
      first.calls.length === 1 &&
        first.calls[0].method === "POST" &&
        first.calls[0].status === 204 &&
        first.calls[0].document === off.actions.title &&
        first.prints.length === 1 &&
        first.prints[0].armed === true &&
        first.calls[0].at <= first.prints[0].at &&
        disarmed,
      { first, title: off.actions.title, disarmed },
    )
    if (tab === "ledger") {
      await evaluate("window.__seal.fail = true")
      await press(
        "[...document.querySelectorAll('.export-actions button')].find((one) => one.innerText.trim() === '인쇄')",
        "기록이 안 될 때의 인쇄",
      )
      await waitFor("!!document.querySelector('.export-actions .seal-error')", 5000)
      const failed = {
        spy: await spied(),
        actions: await evaluate(ACTIONS),
        armed: await evaluate("document.documentElement.classList.contains('seal-armed')"),
      }
      check(
        "기록을 남기지 못하면 인쇄 창을 열지 않고 그 자리에서 문구로 알린다(직인도 풀린 채다)",
        failed.spy.prints.length === 1 &&
          failed.spy.calls.length === 1 &&
          failed.armed === false &&
          (failed.actions.error ?? "") !== "",
        failed,
      )
      await evaluate("window.__seal.fail = false")
      await tick(false)
      const back = { actions: await evaluate(ACTIONS), paper: await paper(true) }
      await press(
        "[...document.querySelectorAll('.export-actions button')].find((one) => one.innerText.trim() === '인쇄')",
        "직인 없이 인쇄",
      )
      await sleep(400)
      const loose2 = await spied()
      check(
        "'직인 포함'을 끄면 서류가 전으로 돌아가고, 그때의 인쇄는 기록 없이 바로 열린다",
        back.actions.checked === false &&
          plain(back.paper, headLine) &&
          back.paper.headClass === "doc-head" &&
          loose2.prints.length === 2 &&
          loose2.prints[1].armed === false &&
          loose2.calls.length === 1,
        { back, loose2 },
      )
      await tick(true)
      // 뒤로 가기로 돌아왔을 때. 주소를 새로 열면 처음 값으로 돌아가 확인할 수 없다
      await press("document.querySelector('a[href=\"/\"]')", "홈으로")
      const left = await waitFor(
        "location.pathname === '/' && !!document.querySelector('.dash-columns')",
      )
      await evaluate("history.back()")
      const cameBack = await waitFor(
        "location.pathname === '/exports' && !!document.querySelector('.export-actions .seal-choice')",
      )
      await sleep(300)
      const again = await evaluate(ACTIONS)
      check(
        "켜 둔 채 다른 화면에 갔다 오면 '직인 포함'은 다시 꺼져 있다(서류마다 그때그때 고른다)",
        left && cameBack && again !== null && again.choice && again.checked === false,
        { left, cameBack, again },
      )
    }
  }

  // 4. 케이스와 학생 화면의 인쇄 창
  for (const [path, name] of [
    [`/cases/${haru.latest_case.id}`, "케이스"],
    [`/students/${loose.id}`, "케이스 없는 학생"],
  ]) {
    await go(path)
    await waitFor("!!document.querySelector('.case-head .print-button')")
    await evaluate(SPY)
    const openRange = async () => {
      await press("document.querySelector('.case-head .print-button')", `${name}의 인쇄`)
      await waitFor("!!document.querySelector('.print-range')")
      await waitFor(
        "[...document.querySelectorAll('.print-range .export-options label')].some((one) => one.innerText.trim() === '직인 포함')",
        6000,
      )
      return evaluate(RANGE)
    }
    const sealBox =
      "[...document.querySelectorAll('.print-range .export-options label')].find((one) => one.innerText.trim() === '직인 포함')?.querySelector('input')"
    const opened = await openRange()
    await press(sealBox, "직인 포함")
    await sleep(250)
    const sealed = await paper(true)
    const bypass = await paper(false)
    await press(
      "document.querySelector('.print-range .print-range-actions .fill-button')",
      "인쇄 창의 인쇄",
    )
    await waitFor("window.__seal.prints.length === 1", 5000)
    const first = await spied()
    await afterPrint()
    check(
      `${name} 화면의 인쇄 창: '직인 포함'이 꺼진 채로 있고, 켜면 종이의 '${SHEET}' 맺음 부분에 직인이 규칙대로 놓인다. 버튼을 거치지 않은 인쇄에는 '(직인)' 글자가 찍힌다`,
      opened !== null &&
        opened.labels[opened.labels.length - 1] === "직인 포함" &&
        opened.checked === false &&
        placed(sealed, headLine) &&
        plain(bypass, headLine),
      { opened, sealed, bypass },
    )
    check(
      `${name} 화면의 인쇄 창: '인쇄'를 누르면 서류 이름 '${SHEET}'으로 기록이 먼저 남고 그 뒤에 인쇄 창이 열린다`,
      first.calls.length === 1 &&
        first.calls[0].status === 204 &&
        first.calls[0].document === SHEET &&
        first.prints.length === 1 &&
        first.prints[0].armed === true &&
        first.calls[0].at <= first.prints[0].at,
      first,
    )
    await press(
      "[...document.querySelectorAll('.print-range .line-button')].find((one) => one.innerText.trim() === '닫기')",
      "닫기",
    )
    await waitFor("!document.querySelector('.print-range')")
    const reopened = await openRange()
    check(
      `${name} 화면의 인쇄 창: 닫았다 열면 '직인 포함'은 다시 꺼져 있다`,
      reopened !== null && reopened.checked === false,
      reopened,
    )
    if (name === "케이스") await shot("seal_range.png")
  }

  // 5. 태블릿
  await resize(820, 1180, { touch: true })
  await openTab("ledger")
  await waitFor("!!document.querySelector('.export-actions .seal-choice')")
  const touchActions = await evaluate(ACTIONS)
  await go(`/cases/${haru.latest_case.id}`)
  await waitFor("!!document.querySelector('.case-head .print-button')")
  await press("document.querySelector('.case-head .print-button')", "케이스의 인쇄")
  await waitFor(
    "[...document.querySelectorAll('.print-range .export-options label')].some((one) => one.innerText.trim() === '직인 포함')",
    6000,
  )
  const touchRange = await evaluate(RANGE)
  const touchSection = await openSection()
  await shot("seal_settings_820.png")
  check(
    "태블릿(820, 손가락): '직인 포함'(내보내기와 인쇄 창)과 설정의 '변경', '삭제'가 40px 이상이고 가로로 넘치지 않는다",
    touchActions.height >= 40 &&
      touchRange !== null &&
      touchRange.height >= 40 &&
      touchSection !== null &&
      touchSection.lowest >= 40 &&
      touchSection.overflow === false,
    { touchActions, touchRange, touchSection },
  )
  await resize(1280, 900)

  // 6. 삭제
  await openSection()
  await press(
    "[...document.querySelectorAll('.settings-seal button')].find((one) => one.innerText.trim() === '삭제')",
    "삭제",
  )
  await waitFor("!document.querySelector('.settings-seal .seal-preview')")
  const removed = await evaluate(SECTION)
  await openTab("ledger")
  await sleep(600)
  const after = {
    actions: await evaluate(ACTIONS),
    paper: await paper(true),
    seal: (await settings()).school.seal,
  }
  check(
    "설정에서 삭제하면 미리 보기가 없어지고 '직인 그림 등록'으로 돌아간다. 서류에서도 '직인 포함'이 사라지고 '(직인)' 글자로 돌아간다",
    removed !== null &&
      removed.preview === false &&
      JSON.stringify(removed.buttons) === JSON.stringify(["직인 그림 등록"]) &&
      removed.error === null &&
      after.seal === null &&
      after.actions.choice === false &&
      plain(after.paper, headLine) &&
      after.paper.headClass === "doc-head",
    { removed, after },
  )
} catch (err) {
  fail(err)
} finally {
  if (loggedIn) {
    try {
      await printing(false)
      await api("DELETE", "/api/settings/seal")
    } catch {}
  }
  await finish(browser)
}
