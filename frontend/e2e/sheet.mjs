// 화면이 인쇄하는 검사지와 그것을 판독하는 서버(backend/app/services/paper.py)가 실제로 맞는지 검사한다
import { readFileSync, statSync, writeFileSync } from "node:fs"
import { resolve } from "node:path"
import { OUT, byText, check, fail, finish, launch, localOnly, sleep } from "./browser.mjs"

const STUDENT = "류한결 3-3-21" // 다른 검사 스크립트가 쓰지 않는 학생
const READ = "GAD-7"
const MARKS = { 1: [1], 2: [2], 3: [0], 4: [3], 5: [1], 6: [0], 7: [2] } // 문항마다 칠할 보기. 더하면 9점
const DOUBT = { ...MARKS, 3: [], 4: [3, 1] } // 3번은 비우고 4번은 둘을 칠한다

localOnly("실시 하나를 남깁니다")

const browser = await launch()
const page = await browser.firstPage()
const { send, evaluate, waitFor, go, fill, press, api, printing, errors } = page

const SHEET = "document.querySelector('.assess-sheet-print .sheet')"

async function choose(name, title) {
  await press(
    `${byText(".assess-start-columns .choice-name", name)}?.closest('.choice').querySelector('input')`,
    name,
  )
  await press(
    "[...document.querySelectorAll('.choice-mode')].find((row) => row.innerText.includes('종이'))?.querySelector('input')",
    "종이 실시",
  )
  if (
    !(await waitFor(
      `${SHEET}?.querySelector('.sheet-title')?.textContent === ${JSON.stringify(title)}`,
    ))
  )
    throw new Error(`${name}: 검사지가 화면에 들어오지 않음`)
}

// 인쇄용 CSS로 보이는 검사지의 위치를 mm로 재서 배치표와 비교한다
const measure = (layout) => `(() => {
  const L = ${JSON.stringify({ ...layout, markers: layout.markers.map(({ id, x, y, size }) => ({ id, x, y, size })) })}
  const sheet = ${SHEET}, page = sheet.getBoundingClientRect(), mm = page.width / L.page_width
  const toMm = (q) => ({ left: (q.left - page.left) / mm, top: (q.top - page.top) / mm, right: (q.right - page.left) / mm, bottom: (q.bottom - page.top) / mm })
  const box = (el) => toMm(el.getBoundingClientRect()) // 그 요소의 칸
  const text = (el) => { const range = document.createRange(); range.selectNodeContents(el); return toMm(range.getBoundingClientRect()) } // 그 안의 글이 실제로 차지한 자리
  const lines = (el) => { const range = document.createRange(); range.selectNodeContents(el); return new Set([...range.getClientRects()].map((q) => Math.round(q.top))).size }
  const near = (a, b) => Math.abs(a - b) <= 0.2
  const off = [] // 배치표와 어긋난 표식과 동그라미
  const markers = [...sheet.querySelectorAll('.sheet-marker')]
  L.markers.forEach((want, index) => { const got = markers[index] && box(markers[index]); if (!got || !near(got.left, want.x) || !near(got.top, want.y) || !near(got.right - got.left, want.size) || !near(got.bottom - got.top, want.size)) off.push('표식 ' + want.id) })
  if (markers.length !== L.markers.length) off.push('표식이 ' + markers.length + '개')
  for (const item of L.items) for (const option of L.options) {
    const el = sheet.querySelector('.sheet-bubble[data-no="' + item.no + '"][data-value="' + option.value + '"]'), got = el && box(el)
    if (!got || !near((got.left + got.right) / 2, option.x) || !near((got.top + got.bottom) / 2, item.y) || !near(got.right - got.left, L.bubble_radius * 2)) off.push(item.no + '번의 보기 ' + option.value)
  }
  if (sheet.querySelectorAll('.sheet-bubble').length !== L.items.length * L.options.length) off.push('동그라미가 ' + sheet.querySelectorAll('.sheet-bubble').length + '개')
  const out = [] // 제 칸을 벗어났거나 다른 것에 닿은 글
  const items = [...sheet.querySelectorAll('.sheet-item')], options = [...sheet.querySelectorAll('.sheet-option')]
  for (const el of items) { const cell = box(el), words = text(el); if (words.top < cell.top - 0.2 || words.bottom > cell.bottom + 0.2 || words.right > cell.right + 0.2) out.push('문항 글이 제 줄을 벗어남: ' + el.textContent.slice(0, 14)) }
  const firstTop = Math.min(...items.map((el) => box(el).top)), lastBottom = Math.max(...items.map((el) => box(el).bottom))
  for (const el of options) { const cell = box(el), words = text(el)
    if (words.bottom > firstTop + 0.2) out.push('보기 이름이 첫 문항에 닿음: ' + el.textContent.slice(0, 10))
    if (words.left < cell.left - 0.2 || words.right > cell.right + 0.2) out.push('보기 이름이 제 칸보다 넓음: ' + el.textContent.slice(0, 10)) }
  const title = sheet.querySelector('.sheet-title'), who = sheet.querySelector('.sheet-who'), instruction = sheet.querySelector('.sheet-instruction'), footer = sheet.querySelector('.sheet-footer')
  if (lines(title) !== 1) out.push('제목이 ' + lines(title) + '줄')
  if (lines(who) !== 1) out.push('이름 줄이 ' + lines(who) + '줄')
  if (text(title).bottom > text(who).top + 0.2) out.push('제목이 이름 줄에 닿음')
  if (text(who).bottom > text(instruction).top + 0.2) out.push('이름 줄이 지시문에 닿음')
  if (text(instruction).bottom > Math.min(...options.map((el) => text(el).top)) + 0.2) out.push('지시문이 보기 이름에 닿음')
  if (text(footer).top < lastBottom - 0.2) out.push('바닥글이 마지막 문항에 닿음')
  if (text(footer).bottom > L.page_height + 0.2) out.push('바닥글이 종이 밖으로 나감')
  for (const [name, el] of [['제목', title], ['이름 줄', who], ['지시문', instruction], ['바닥글', footer]]) { const words = text(el)
    for (const marker of L.markers) if (words.left < marker.x + marker.size && words.right > marker.x && words.top < marker.y + marker.size && words.bottom > marker.y) out.push(name + '의 글이 표식 ' + marker.id + '을 덮음') }
  const words = text(title), style = getComputedStyle(title)
  const others = [...document.body.querySelectorAll('*')].filter((el) => !sheet.contains(el) && !el.contains(sheet) && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden').length
  return { width: Math.round(page.width / mm * 10) / 10, height: Math.round(page.height / mm * 10) / 10, off, out, others,
    title: { center: Math.round((words.left + words.right) / 2 * 10) / 10, pt: Math.round(parseFloat(style.fontSize) * 72 / 96 * 10) / 10, weight: style.fontWeight } }
})()`

async function pdfPage() {
  const data = Buffer.from(
    (await send("Page.printToPDF", { printBackground: false, preferCSSPageSize: true })).result
      .data,
    "base64",
  ).toString("latin1")
  const size = (data.match(/MediaBox ?\[([^\]]*)\]/)?.[1] ?? "").trim().split(/ +/).map(Number)
  return {
    pages: data.split("/Type /Page").length - data.split("/Type /Pages").length,
    width: Math.round(size[2] ?? 0),
    height: Math.round(size[3] ?? 0),
  }
}

// 인쇄된 동그라미가 있는 자리에 표시를 얹어 그림으로 남긴다. 배치표로 계산하면 인쇄와 판독이 어긋나도 알 수 없다
// tilt를 주면 비스듬히 찍은 사진처럼 만든다
async function picture(name, marks, tilt = false) {
  await evaluate(`(() => { const sheet = ${SHEET}
    for (const [no, values] of Object.entries(${JSON.stringify(marks)})) for (const value of values) {
      const bubble = sheet.querySelector('.sheet-bubble[data-no="' + no + '"][data-value="' + value + '"]'), dot = document.createElement('span')
      dot.className = 'e2e-mark'; dot.style.cssText = bubble.style.cssText + ';background:#1a1a1a;border-radius:50%;transform:scale(0.82)'; sheet.appendChild(dot) }
    if (${tilt}) { sheet.style.transform = 'perspective(1800px) rotateX(9deg) rotateY(-6deg) rotate(4deg) scale(0.86)'; document.body.style.background = '#8a8478' }
    return true })()`)
  await sleep(250)
  const pad = tilt ? 60 : 0
  const clip = await evaluate(
    `(() => { const r = ${SHEET}.getBoundingClientRect(); return { x: Math.max(0, r.left + scrollX - ${pad}), y: Math.max(0, r.top + scrollY - ${pad}), width: r.width + ${pad * 2}, height: r.height + ${pad * 2} } })()`,
  )
  const shot = await send("Page.captureScreenshot", {
    format: "png",
    clip: { ...clip, scale: 2 },
    captureBeyondViewport: true,
  })
  const file = resolve(OUT, `sheet-${name}.png`)
  writeFileSync(file, Buffer.from(shot.result.data, "base64"))
  await evaluate(
    `(() => { document.querySelectorAll('.e2e-mark').forEach((el) => el.remove()); const sheet = ${SHEET}; sheet.style.transform = ''; document.body.style.background = ''; return true })()`,
  )
  return file
}

// 휴대폰 사진만큼 큰 JPEG(4MB 이상)를 만든다. 화면이 줄여서 올리는지(src/image.ts) 확인할 때 쓴다
const LIMIT = 4 * 1024 * 1024
async function enlarge(name, file) {
  const data = await evaluate(`(async () => {
    const image = new Image(); image.src = 'data:image/png;base64,${readFileSync(file).toString("base64")}'; await image.decode()
    const canvas = document.createElement('canvas'); canvas.width = 3024; canvas.height = Math.round(3024 * image.height / image.width)
    const context = canvas.getContext('2d'); context.drawImage(image, 0, 0, canvas.width, canvas.height)
    const shot = context.getImageData(0, 0, canvas.width, canvas.height), dots = shot.data
    for (let i = 0; i < dots.length; i += 4) { const noise = Math.random() * 24 - 12; dots[i] += noise; dots[i + 1] += noise; dots[i + 2] += noise }
    context.putImageData(shot, 0, 0)
    return canvas.toDataURL('image/jpeg', 0.95).split(',')[1]
  })()`)
  const large = resolve(OUT, `sheet-${name}.jpg`)
  writeFileSync(large, Buffer.from(data, "base64"))
  return large
}

const STATE = `(() => { const rows = [...document.querySelectorAll('.paper-row:not(.paper-row-head)')]
  return { summary: document.querySelector('.paper-scan-summary')?.innerText.trim() ?? null, error: document.querySelector('.paper-scan .form-error')?.innerText.trim() ?? null,
    picked: rows.map((row) => [...row.querySelectorAll('input[type=radio]')].findIndex((el) => el.checked)), flags: rows.map((row) => row.querySelector('.paper-flag')?.innerText.trim() ?? ''),
    photo: !!document.querySelector('.paper-photo img'), missing: document.querySelector('.paper > p.form-error')?.innerText.trim() ?? null } })()`

async function upload(file) {
  const before = await evaluate("window.__scans")
  const input = await send("Runtime.evaluate", {
    expression: "document.querySelector('.paper-scan input[type=file]')",
  })
  await send("DOM.setFileInputFiles", { files: [file], objectId: input.result.result.objectId })
  if (!(await waitFor(`window.__scans > ${before}`, 20000)))
    throw new Error("사진을 올렸는데 읽기 요청이 끝나지 않음")
  await waitFor("document.querySelector('.paper-scan button')?.innerText.trim() !== '읽는 중…'")
  await sleep(300)
  return evaluate(STATE)
}
const pickRow = (row, index) =>
  press(
    `document.querySelectorAll('.paper-row:not(.paper-row-head)')[${row}]?.querySelectorAll('input[type=radio]')[${index}]`,
    `${row + 1}번 문항의 보기`,
  )

try {
  await page.login()

  const sheets = []
  for (const one of (await api("GET", "/api/assessments")).body) {
    const answer = await api("GET", `/api/assessments/${one.id}/sheet`)
    if (answer.status === 200) sheets.push({ name: one.name, layout: answer.body })
  }
  if (!sheets.some((one) => one.name === READ))
    throw new Error(
      `${READ}의 검사지가 없음. 검사지가 있는 검사: ${sheets.map((one) => one.name).join(", ")}`,
    )

  await go("/assess")
  await waitFor("!!document.querySelector('.assess-start .student-search')")
  await fill(".assess-start .student-search", STUDENT.split(" ")[0])
  await waitFor(`!!${byText(".student-pick-list .choice-name", STUDENT)}`)
  await press(byText(".student-pick-list .choice-name", STUDENT), "학생 고르기")
  await waitFor("!!document.querySelector('.picked-student')")

  // 1. 인쇄
  const looks = []
  let other = null
  for (const one of sheets) {
    await choose(one.name, one.layout.title)
    await printing(true)
    await evaluate("document.fonts.ready.then(() => true)")
    looks.push({ name: one.name, ...(await evaluate(measure(one.layout))), pdf: await pdfPage() })
    if (other === null && one.name !== READ)
      other = { name: one.name, file: await picture("other", {}) }
    await printing(false)
  }
  const names = looks.map((one) => one.name).join(", ")
  const list = (wrong) => wrong.map((one) => `${one.name}: ${JSON.stringify(one.why)}`).join(" | ")
  const paper = looks.filter(
    (one) =>
      one.pdf.pages !== 1 ||
      Math.abs(one.pdf.width - 595) > 1 ||
      Math.abs(one.pdf.height - 842) > 1 ||
      Math.abs(one.width - 210) > 0.2 ||
      Math.abs(one.height - 297) > 0.2 ||
      one.others > 0,
  )
  check(
    `검사지가 있는 검사 ${looks.length}가지(${names})를 인쇄하면 모두 A4 한 장이고 검사지 말고는 아무것도 찍히지 않는다`,
    looks.length > 0 && paper.length === 0,
    list(
      paper.map((one) => ({
        name: one.name,
        why: { pdf: one.pdf, mm: [one.width, one.height], others: one.others },
      })),
    ),
  )
  const moved = looks.filter((one) => one.off.length > 0)
  check(
    "표식 넷과 동그라미가 서버의 배치표 자리에 찍힌다(0.2mm 안)",
    moved.length === 0,
    list(moved.map((one) => ({ name: one.name, why: one.off.slice(0, 6) }))),
  )
  const spilled = looks.filter((one) => one.out.length > 0)
  check(
    "검사지의 글이 제 칸 안에 있다(문항은 제 줄, 보기 이름은 머리 띠, 지시문은 그 위, 제목과 이름 줄은 한 줄, 바닥글은 마지막 문항 아래, 어느 글도 표식을 덮지 않는다)",
    spilled.length === 0,
    list(spilled.map((one) => ({ name: one.name, why: one.out.slice(0, 6) }))),
  )
  const titles = looks.filter(
    (one) =>
      Math.abs(one.title.center - 105) > 1 ||
      Math.abs(one.title.pt - 17) > 0.3 ||
      one.title.weight !== "700",
  )
  check(
    "제목은 위쪽 표식 둘 사이의 가운데에 17pt 굵은 글자로 찍힌다",
    titles.length === 0,
    list(titles.map((one) => ({ name: one.name, why: one.title }))),
  )

  // 2. 판독
  await choose(READ, sheets.find((one) => one.name === READ).layout.title)
  await printing(true)
  await evaluate("document.fonts.ready.then(() => true)")
  const flat = await picture("flat", MARKS)
  const tilted = await picture("tilted", MARKS, true)
  const doubt = await picture("doubt", DOUBT)
  await printing(false)
  await press("document.querySelector('.assess-start button[type=submit]')", "검사 시작")
  if (
    !(await waitFor(
      "location.pathname.endsWith('/paper') && !!document.querySelector('.paper-scan') && document.querySelectorAll('.paper-row:not(.paper-row-head)').length === 7",
    ))
  )
    throw new Error("응답 입력 화면이 열리지 않음")
  await sleep(400)
  await evaluate(
    "(() => { const real = window.fetch; window.__scans = 0; window.fetch = (...args) => { const url = typeof args[0] === 'string' ? args[0] : args[0].url, scan = url.endsWith('/scan'); if (scan) window.__sent = args[1].body.get('file').size; return real(...args).finally(() => { if (scan) window.__scans++ }) }; return true })()",
  )
  const want = Object.values(MARKS).map((values) => values[0])
  const first = await upload(flat)
  check(
    "평면으로 찍은 검사지: 표시한 그대로 일곱 문항을 읽어 입력 칸에 채우고, 편 사진을 보여 준다",
    first.picked.join() === want.join() &&
      (first.summary ?? "").startsWith("사진에서 7문항을 읽었습니다") &&
      first.flags.every((flag) => flag === "") &&
      first.photo &&
      first.error === null,
    first,
  )
  const second = await upload(tilted)
  check(
    "기울여 찍은 검사지도 표시한 그대로 읽는다",
    second.picked.join() === want.join() &&
      (second.summary ?? "").startsWith("사진에서 7문항을 읽었습니다") &&
      second.flags.every((flag) => flag === ""),
    second,
  )
  const large = await enlarge("large", tilted)
  const fifth = await upload(large)
  const sizes = { file: statSync(large).size, sent: await evaluate("window.__sent") }
  check(
    "휴대폰으로 찍은 큰 사진(4MB 초과)은 4MB 안으로 줄여 올리고, 그래도 표시한 그대로 읽는다",
    sizes.file > LIMIT &&
      sizes.sent <= LIMIT &&
      fifth.picked.join() === want.join() &&
      (fifth.summary ?? "").startsWith("사진에서 7문항을 읽었습니다") &&
      fifth.flags.every((flag) => flag === ""),
    { sizes, fifth },
  )
  const third = await upload(doubt)
  check(
    "한 줄을 비우고 한 줄에 둘을 표시한 검사지: 그 두 줄은 비워 두고 '사진에 표시 없음', '둘 이상 표시'로 알린다",
    third.picked.join() === [1, 2, -1, -1, 1, 0, 2].join() &&
      third.flags.join("/") === "//사진에 표시 없음/둘 이상 표시///" &&
      (third.summary ?? "").includes("확인할 문항 2"),
    third,
  )
  if (other === null)
    check(
      "다른 검사의 검사지를 올리면 그 검사의 이름을 알리며 받지 않고, 앞서 읽은 답은 그대로 둔다",
      false,
      "검사지가 있는 다른 검사가 없어 해 보지 못함",
    )
  else {
    const fourth = await upload(other.file)
    check(
      "다른 검사의 검사지를 올리면 그 검사의 이름을 알리며 받지 않고, 앞서 읽은 답은 그대로 둔다",
      fourth.error ===
        `이 사진은 ${other.name} 검사지입니다. 지금 입력하는 검사는 ${READ}입니다.` &&
        fourth.picked.join() === third.picked.join(),
      fourth,
    )
  }
  await press(byText(".paper-actions .paper-submit", "채점"), "채점")
  await sleep(300)
  const asked = (await evaluate(STATE)).missing
  await pickRow(2, 0)
  await sleep(200)
  const one = (await evaluate(STATE)).missing
  await pickRow(3, 3)
  await sleep(200)
  const none = (await evaluate(STATE)).missing
  check(
    "'채점'을 누르면 빠진 문항을 알리고, 채우는 대로 그 줄이 줄어들다가 사라진다",
    asked === "아직 입력하지 않은 문항: 3번, 4번" &&
      one === "아직 입력하지 않은 문항: 4번" &&
      none === null,
    { asked, one, none },
  )
  await press(byText(".paper-actions .paper-submit", "채점"), "채점")
  const scored = await waitFor(
    "!location.pathname.endsWith('/paper') && !!document.querySelector('.result-total-number')",
    10000,
  )
  const result = {
    scored,
    total: await evaluate("document.querySelector('.result-total-number')?.innerText ?? null"),
    head: await evaluate(
      "document.querySelector('.app-main')?.innerText.includes('종이 실시') ?? false",
    ),
  }
  check(
    "읽은 답과 채운 답으로 채점하면 결과의 총점이 표시의 합이다(종이 실시로 남는다)",
    scored && result.total === String(want.reduce((sum, value) => sum + value, 0)) && result.head,
    result,
  )
  check("화면 오류가 없다", errors.length === 0, errors.slice(0, 3))
} catch (err) {
  fail(err)
} finally {
  await finish(browser)
}
