// 화면 검사에서 함께 쓰는 함수. Edge를 띄우고 원격 디버깅 프로토콜(CDP)로 다룬다
import { spawn } from "node:child_process"
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"

const EDGE = process.env.EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"

export const BASE = process.env.BASE || "http://localhost:5173"
export const OUT = resolve(process.env.OUT || "e2e/out")
export const PASSWORD = process.env.DEMO_PASSWORD || "maum1234!" // seed 계정의 비밀번호

const quote = JSON.stringify

export const sleep = (ms) => new Promise((done) => setTimeout(done, ms))

// 글자가 text인 요소를 찾는 코드. evaluate나 press에 넘긴다
export const byText = (selector, text) =>
  `[...document.querySelectorAll(${quote(selector)})].find((el) => el.innerText.trim() === ${quote(text)})`

export const isLocal = ["127.0.0.1", "localhost"].includes(new URL(BASE).hostname)

// 데이터를 남기는 검사는 이 PC의 개발 서버에서만 돌린다
export function localOnly(reason) {
  if (isLocal) return
  console.log(`이 PC의 개발 서버에서만 돌립니다(${reason}). BASE: ${BASE}`)
  process.exit(1)
}

let total = 0
let passed = 0

export function check(name, ok, detail = "") {
  total++
  if (ok) passed++
  console.log(`${ok ? "PASS" : "FAIL"} ${name}`)
  if (ok || detail === "") return
  const lines = Array.isArray(detail) ? detail.slice(0, 12) : [detail]
  for (const line of lines) console.log(`     ${typeof line === "string" ? line : quote(line)}`)
}

export function fail(err) {
  console.error(`ERROR ${err?.message ?? err}`)
  process.exitCode = 1
}

// 결과를 출력하고 브라우저를 닫는다. 실패한 것이 있으면 종료 코드 1로 끝난다
export async function finish(browser) {
  if (total > 0) console.log(`\n${passed}/${total} checks passed`)
  if (passed !== total) process.exitCode = 1
  await browser.close()
  process.exit()
}

async function connect(url) {
  const socket = new WebSocket(url)
  await new Promise((done, stop) => {
    socket.addEventListener("open", done)
    socket.addEventListener("error", () =>
      stop(new Error(`브라우저에 연결하지 못했습니다: ${url}`)),
    )
  })
  let id = 0
  const waiting = new Map()
  const handlers = new Map()
  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data)
    waiting.get(message.id)?.(message)
    waiting.delete(message.id)
    handlers.get(message.method)?.(message.params)
  })
  socket.addEventListener("close", () => waiting.forEach((done) => done({})))
  return {
    on: (method, handler) => handlers.set(method, handler),
    send: (method, params = {}) =>
      new Promise((done) => {
        waiting.set(++id, done)
        socket.send(quote({ id, method, params }))
      }),
  }
}

async function openPage(url, base) {
  const { on, send } = await connect(url)
  const errors = [] // 화면에서 난 오류
  const dialogs = [] // 브라우저가 띄운 확인 창의 글. 모두 '확인'으로 답한다
  on("Runtime.exceptionThrown", ({ exceptionDetails }) =>
    errors.push(quote(exceptionDetails).slice(0, 200)),
  )
  on("Page.javascriptDialogOpening", ({ message }) => {
    dialogs.push(message)
    send("Page.handleJavaScriptDialog", { accept: true })
  })
  await send("Page.enable")
  await send("Runtime.enable")

  async function evaluate(expression) {
    const { result } = await send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    })
    return result?.result?.value
  }

  async function waitFor(expression, timeout = 8000) {
    for (let waited = 0; waited < timeout; waited += 50) {
      if (await evaluate(expression)) return true
      await sleep(50)
    }
    return false
  }

  async function go(path) {
    await send("Page.navigate", { url: new URL(path, base).href })
    await sleep(300)
    await waitFor("document.readyState === 'complete'")
    await sleep(500)
  }

  // React가 값의 변화를 알아채도록 원래의 setter로 넣고 이벤트를 보낸다
  const setValue = (selector, value, event) =>
    evaluate(`(() => {
      const el = document.querySelector(${quote(selector)})
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, ${quote(String(value))})
      el.dispatchEvent(new Event("${event}", { bubbles: true }))
    })()`)
  const fill = (selector, value) => setValue(selector, value, "input")
  const choose = (selector, value) => setValue(selector, value, "change")

  async function press(finder, label) {
    const pressed = await evaluate(`(() => {
      const el = ${finder}
      if (!el || el.disabled) return false
      el.click()
      return true
    })()`)
    if (!pressed) throw new Error(`누를 것을 찾지 못했습니다: ${label}`)
  }

  // 요소의 글을 한 줄로 잇는다
  const lines = (selector) =>
    evaluate(`document.querySelector(${quote(selector)})?.innerText
      .split("\\n").map((line) => line.trim()).filter(Boolean).join(" / ") ?? null`)

  // 로그인한 상담사로 API를 부른다
  const api = (method, path, body) =>
    evaluate(`fetch(${quote(path)}, {
      method: ${quote(method)},
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + localStorage.getItem("ieumnote.token") },
      body: ${body === undefined ? "undefined" : quote(quote(body))},
    }).then(async (res) => ({ status: res.status, body: await res.json().catch(() => null) }))`)

  async function resize(width, height, { touch = false, phone = false } = {}) {
    await send(
      "Emulation.setTouchEmulationEnabled",
      touch || phone ? { enabled: true, maxTouchPoints: 5 } : { enabled: false },
    )
    await send("Emulation.setDeviceMetricsOverride", {
      width,
      height,
      deviceScaleFactor: phone ? 2 : 1,
      mobile: phone,
    })
    await sleep(350)
  }

  async function printing(on) {
    await send("Emulation.setEmulatedMedia", { media: on ? "print" : "" })
    await sleep(250)
  }

  async function shot(name) {
    const { result } = await send("Page.captureScreenshot", { format: "png" })
    mkdirSync(OUT, { recursive: true })
    writeFileSync(join(OUT, name), Buffer.from(result.data, "base64"))
  }

  async function login(email = "seoyeon@school.kr") {
    await go("/login")
    await waitFor("!!document.querySelector('input[type=email]')")
    await fill("input[type=email]", email)
    await fill("input[type=password]", PASSWORD)
    await press("document.querySelector('button[type=submit]')", "로그인")
    if (
      !(await waitFor("location.pathname === '/' && !!document.querySelector('.dash-columns')"))
    ) {
      throw new Error(
        "로그인하지 못했습니다. 서버 둘이 켜져 있는지, seed 계정의 비밀번호가 맞는지 확인하세요",
      )
    }
    await sleep(500)
  }

  await resize(1280, 900)
  return {
    on,
    send,
    evaluate,
    waitFor,
    go,
    fill,
    choose,
    press,
    lines,
    api,
    resize,
    printing,
    shot,
    login,
    errors,
    dialogs,
  }
}

// Edge는 포트를 스스로 골라 프로필 폴더의 DevToolsActivePort에 적는다
async function debuggingPort(profile) {
  const file = join(profile, "DevToolsActivePort")
  for (let i = 0; i < 120; i++) {
    const port = existsSync(file) ? Number(readFileSync(file, "utf8").split("\n")[0]) : 0
    if (port) return port
    await sleep(125)
  }
  throw new Error(`Edge를 띄우지 못했습니다. EDGE를 확인하세요: ${EDGE}`)
}

export async function launch({ base = BASE } = {}) {
  const profile = mkdtempSync(join(tmpdir(), "ieumnote-e2e-"))
  const flags = ["--headless=new", "--disable-gpu", "--no-first-run", "--remote-debugging-port=0"]
  const edge = spawn(EDGE, [...flags, `--user-data-dir=${profile}`, "about:blank"], {
    stdio: "ignore",
  })
  const closed = new Promise((done) => edge.once("exit", done))

  const host = `127.0.0.1:${await debuggingPort(profile)}`
  const json = async (path) => (await fetch(`http://${host}${path}`)).json()
  const { send } = await connect((await json("/json/version")).webSocketDebuggerUrl)

  return {
    async firstPage() {
      const tab = (await json("/json")).find((one) => one.type === "page")
      return openPage(tab.webSocketDebuggerUrl, base)
    },
    // isolated를 주면 저장소와 쿠키를 다른 창과 공유하지 않는다
    async newPage({ isolated = false } = {}) {
      const context = isolated
        ? (await send("Target.createBrowserContext")).result.browserContextId
        : undefined
      const target = await send("Target.createTarget", {
        url: "about:blank",
        browserContextId: context,
      })
      return openPage(`ws://${host}/devtools/page/${target.result.targetId}`, base)
    },
    async close() {
      await send("Browser.close")
      await Promise.race([closed, sleep(3000)])
      try {
        rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
      } catch {
        // Edge가 아직 파일을 잡고 있으면 임시 폴더에 남겨 둔다
      }
    },
  }
}
