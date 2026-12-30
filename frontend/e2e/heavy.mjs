// 화면이 쓰는 API로 자료를 한꺼번에 많이 넣는다. 긴 이름, 긴 글, 긴 목록이 화면을 밀어내지 않는지 볼 때 쓴다
// 자료가 많이 남으므로 이 PC의 서버와 HEAVY_OK=1일 때만 돈다
const BASE = process.env.BASE || "http://127.0.0.1:5173"
const host = new URL(BASE).hostname
if (host !== "127.0.0.1" && host !== "localhost") {
  console.log("이 PC의 개발 서버에만 넣습니다. BASE:", BASE)
  process.exit(1)
}
if (process.env.HEAVY_OK !== "1") {
  console.log(
    "개발 DB에 자료를 많이 넣습니다. 넣으려면 HEAVY_OK=1을 주세요. 끝나면 seed를 다시 하세요.",
  )
  process.exit(1)
}

const fails = []
let token = ""
async function call(method, path, body, form) {
  const headers = token ? { Authorization: `Bearer ${token}` } : {}
  let payload
  if (form) payload = new URLSearchParams(form)
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json"
    payload = JSON.stringify(body)
  }
  const res = await fetch(BASE + path, { method, headers, body: payload })
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!res.ok) {
    fails.push(`${method} ${path} ${res.status} ${String(text).slice(0, 220)}`)
    return null
  }
  return data
}
const get = (path) => call("GET", path)
const post = (path, body) => call("POST", path, body)
const patch = (path, body) => call("PATCH", path, body)
const put = (path, body) => call("PUT", path, body)

// 보통 문장, 띄어쓰기 없는 글, 날짜
const SENTENCES = [
  "요즘 잠드는 시간이 늦어지고 아침에 일어나기 힘들다고 했다.",
  "친구 관계에서 서운한 일이 있었지만 스스로 풀어 보려 노력하고 있다.",
  "수업 시간에 집중이 잘 되지 않아 과제를 미루는 일이 늘었다.",
  "보호자와의 대화가 줄었고 집에서는 방에 혼자 있는 시간이 많다.",
  "지난주에 정한 생활 계획표를 절반쯤 지켰고 본인도 뿌듯해했다.",
  "시험을 앞두고 불안이 커져 손에 땀이 나고 배가 아프다고 했다.",
  "좋아하는 그림 이야기를 할 때는 표정이 밝아지고 말수가 늘었다.",
  "담임 선생님과 협의해 조퇴와 지각 기록을 함께 살펴보기로 했다.",
]
const para = (length, seed = 0) => {
  let s = ""
  for (let i = seed; s.length < length; i++) s += SENTENCES[i % SENTENCES.length] + " "
  return s.slice(0, length).trim()
}
const solid = (length) =>
  "가나다라마바사아자차카타파하".repeat(Math.ceil(length / 14)).slice(0, length)
const two = (n) => String(n).padStart(2, "0")
const day = (offset) => {
  const d = new Date()
  d.setDate(d.getDate() + offset)
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
}
const at = (offset, hour, minute = 0) => `${day(offset)}T${two(hour)}:${two(minute)}`
const weekday = (offset) => {
  const d = new Date()
  d.setDate(d.getDate() + offset)
  return d.getDay()
}

const logged = await call("POST", "/api/auth/login", undefined, {
  username: process.env.DEMO_EMAIL || "seoyeon@school.kr",
  password: process.env.DEMO_PASSWORD || "maum1234!",
})
if (!logged) {
  console.log("로그인 실패", fails)
  process.exit(1)
}
token = logged.access_token
const students = await get("/api/students")
const haru = students.find((s) => s.display_code === "2-1-07")
const loose =
  students.find((s) => s.latest_case === null && s.display_code === "2-3-11") ??
  students.find((s) => s.latest_case === null)
if (!haru?.latest_case) {
  console.log("seed의 강하루 2-1-07(진행 중 케이스)가 없습니다. seed를 새로 한 뒤 돌리세요.")
  process.exit(1)
}
const others = students.filter((s) => s.latest_case && s.id !== haru.id).slice(0, 60)
const assessments = await get("/api/assessments")
const byName = (name) => assessments.find((a) => a.name === name)
console.log(
  "학생",
  students.length,
  "| 케이스 있는 학생",
  others.length,
  "| 검사",
  assessments.map((a) => a.name).join(", "),
)

// 칸을 끝까지 채운 학생
const GUARDIANS = ["어머니", "아버지", "할머니", "외할아버지", "위탁가정보호자"].map(
  (relation, i) => ({
    relation,
    name: i === 4 ? "남궁" + solid(28) : `보호자${i + 1}`,
    phone: `010-0000-11${two(i)}`,
  }),
)
const AGENCY_KINDS = [
  "wee_center",
  "mental_health",
  "youth_center",
  "hospital",
  "protection",
  "other",
]
const AGENCIES = Array.from({ length: 20 }, (_, i) => ({
  kind: AGENCY_KINDS[i % 6],
  name:
    i % 5 === 0
      ? `○○광역시교육청 학생정신건강지원센터 부설 위기지원 통합사례관리팀 ${i + 1}`.slice(0, 60)
      : `△△기관 ${i + 1}`,
  contact: `담당 ${i + 1}`,
  phone: `02-000-00${two(i)}`,
  referred_on: day(-i * 9 - 3),
  note: i % 4 === 0 ? para(200, i) : "월 1회 연계",
}))
const FULL = {
  guardians: GUARDIANS,
  agencies: AGENCIES,
  memo: para(1000, 3),
  phone: "010-0000-0107",
  recording_consent_note: para(200, 5),
}
await patch(`/api/students/${haru.id}`, FULL)
const year = students[0].school_year ?? new Date().getFullYear()
const LONG_NAMES = [
  "알렉산드라이바노브나콘스탄티노프스카야김",
  "Maximilian Alexander Schmidt",
  "남궁" + solid(28),
  "황보 제갈 선우 독고 사공 서문",
  "김 하늘빛나라사랑이가득한우리반친구",
]
for (const [i, name] of LONG_NAMES.entries()) {
  await post("/api/students", {
    name: name.slice(0, 30),
    grade: 3,
    class_no: 21,
    number: 31 + i,
    school_year: year,
    concern_group: i % 2 ? "priority" : "general",
    suicide_risk: i === 0,
    gender: i % 2 ? "M" : "F",
    consent_at: day(-30),
    consent_by: "guardian",
    ...FULL,
  })
}
await patch(`/api/cases/${haru.latest_case.id}`, {
  summary: para(500, 1),
  formulation: {
    personal: para(1900, 0),
    route: para(1900, 1),
    presenting: para(1900, 2),
    prior: para(1900, 3),
    family: para(1900, 4),
    impression: para(1900, 5),
    tests: para(1900, 6),
    strengths: para(1900, 7),
    goals: para(1900, 0) + " " + solid(60),
  },
})

// 상담일지
const KIND = ["student", "student", "student", "guardian", "teacher", "other"]
const METHOD = ["in_person", "in_person", "phone", "online"]
for (let i = 0; i < 60; i++) {
  const length = i % 10 === 0 ? 4000 : i % 4 === 0 ? 900 : i % 3 === 0 ? 40 : 260
  await post(`/api/cases/${haru.latest_case.id}/notes`, {
    held_at: at(-(i * 3 + 1), 9 + (i % 7), (i % 4) * 10),
    kind: KIND[i % 6],
    content: i === 7 ? solid(600) : para(length, i),
    next_plan: i % 5 === 0 ? para(500, i + 2) : i % 2 ? "다음 회기에 수면 기록 확인" : null,
    method: METHOD[i % 4],
    minutes: [10, 20, 30, 45, 50, 60, 90][i % 7],
  })
}
if (loose)
  for (let i = 0; i < 40; i++)
    await post(`/api/students/${loose.id}/notes`, {
      held_at: at(-(i * 2 + 1), 10 + (i % 5)),
      kind: ["teacher", "guardian", "other"][i % 3],
      content: i % 6 === 0 ? para(1500, i) : `담임: ${para(120, i)}`,
      method: METHOD[i % 4],
      minutes: 10,
    })

// 일정
const TITLES = [
  "1학년 정서 예방 교육",
  "또래관계 향상 프로그램 3회기",
  "교직원 상담 연수",
  "Wee센터 연계 사례 회의",
  "학부모 대상 자녀 이해 교육과 사춘기 대화법 연수 그리고 진로 진학 상담 안내를 겸한 통합 설명회 2부".slice(
    0,
    100,
  ),
  solid(90),
]
let made = 0
const plan = async (offset, hour, minute, i) => {
  const kind = i % 4 === 0 ? "program" : i % 7 === 0 ? "admin" : i % 9 === 0 ? "other" : "student"
  const body = {
    kind,
    starts_at: at(offset, hour, minute),
    minutes: [30, 45, 50][i % 3],
    note: i % 3 === 0 ? para(200, i) : i % 5 === 0 ? solid(120) : null,
  }
  if (kind === "student") {
    body.student_id = others[i % others.length].id
    body.relation = ["student", "student", "guardian", "teacher"][i % 4]
    if (i % 6 === 0) body.assessment_id = byName("PHQ-A")?.id
  } else body.title = TITLES[i % TITLES.length]
  if (await post("/api/schedule", body)) made++
}
for (let i = 0; i < 14; i++) await plan(0, 8 + Math.floor(i / 2), (i % 2) * 30, i)
for (let offset = -45, n = 0; offset < 0; offset++) {
  if (weekday(offset) === 0) continue
  const count = offset > -8 ? 4 : 1
  for (let k = 0; k < count; k++) await plan(offset, 9 + k * 2, 0, n++)
}
for (let offset = 1, n = 100; offset <= 40; offset++) {
  if (weekday(offset) === 0) continue
  const count = offset % 5 === 0 ? 9 : offset % 2 ? 3 : 1
  for (let k = 0; k < count; k++) await plan(offset, 9 + k, 0, n++)
}
console.log("일정", made)

// 메모와 상담사 계정
for (let i = 0; i < 45; i++)
  await post("/api/memos", {
    content:
      i % 9 === 0 ? para(500, i) : i % 7 === 0 ? solid(200) : `${i + 1}번째 메모: ${para(60, i)}`,
  })
for (let i = 0; i < 12; i++)
  await post("/api/counselors", {
    email:
      i % 4 === 0
        ? `very.long.counselor.address.number.${i}@elementary-and-middle-school.example.kr`
        : `c${i}@school.kr`,
    name: i % 4 === 0 ? `전문상담교사 ${solid(40)}`.slice(0, 50) : `상담사 ${i + 1}`,
    role: i % 5 === 0 ? "admin" : "counselor",
    password: "heavy-pass-1234",
  })

// 검사 등록
const scale = (count, long) =>
  Array.from({ length: count }, (_, v) => ({
    value: v,
    label: long
      ? `보기 이름이 아주 긴 경우 ${v} 번 ${solid(22)}`.slice(0, 40)
      : ["전혀 아니다", "가끔 그렇다", "자주 그렇다", "거의 항상"][v % 4],
  }))
const registry = (name, items, options, extra = {}) => {
  const top = items * (options - 1)
  const cuts = [0, Math.floor(top * 0.25), Math.floor(top * 0.5), Math.floor(top * 0.75)]
  return {
    name,
    full_name: extra.full ?? null,
    topic: "학교 적응",
    target: "중학생",
    minutes: 10,
    instruction: para(extra.long ? 300 : 60, 2),
    scale: scale(options, extra.long),
    items: Array.from({ length: items }, (_, i) => ({
      text: extra.long ? para(300, i) : `문항 ${i + 1}: ${para(40, i)}`,
      reverse: i % 7 === 3,
      crisis_min: i === items - 1 ? 1 : null,
    })),
    bands: cuts.map((min, i) => ({
      min,
      max: i === 3 ? top : cuts[i + 1] - 1,
      label: extra.long
        ? `수준 이름이 긴 경우 ${i + 1} ${solid(20)}`.slice(0, 40)
        : ["정상", "경미", "중간", "심함"][i],
      guidance: extra.long ? para(120, i) : "관찰",
    })),
    cutoff: cuts[2],
    cutoff_note: extra.long ? para(200, 1) : "학교 자체 기준",
    missing: { method: "none", source: "" },
    license: { source: "own", basis: "학교 자체 제작 설문", confirmed: true },
    visibility: extra.shared ? "shared" : "private",
    status: extra.status ?? "active",
  }
}
const huge = await post(
  "/api/assessments/registry",
  registry("모든 칸을 끝까지 채운 검사 " + solid(80), 100, 10, { long: true, full: para(200, 4) }),
)
for (let i = 0; i < 17; i++)
  await post(
    "/api/assessments/registry",
    registry(
      i % 3 === 0
        ? `학교생활 적응과 또래 관계 그리고 학업 스트레스를 함께 살펴보는 우리 학교 자체 제작 설문 ${i + 1}차 개정판`.slice(
            0,
            100,
          )
        : `자체 설문 ${i + 1}`,
      5 + i * 2,
      4,
      { status: ["active", "active", "draft", "retired"][i % 4], shared: i % 2 === 0 },
    ),
  )

// 검사 결과, 외부 검사 결과, 그림검사 기록
const finish = async (studentId, assessment, valueOf, daysAgo) => {
  const run = await post("/api/runs", {
    student_id: studentId,
    assessment_id: assessment.id,
    mode: "paper",
    administered_on: day(-daysAgo),
  })
  if (!run) return null
  const detail = await get(`/api/runs/${run.id}`)
  for (const item of detail?.items ?? []) {
    const value = valueOf(item.no, detail.items.length)
    await put(
      `/api/runs/${run.id}/answers/${item.no}`,
      value === null ? { value: null, skipped: true } : { value, skipped: false },
    )
  }
  await post(`/api/runs/${run.id}/submit`)
  return run
}
const phqa = byName("PHQ-A")
const gad = byName("GAD-7")
const phq9 = byName("PHQ-9")
const pcl = byName("PC-PTSD-5")
for (let i = 0; i < 40; i++)
  await finish(
    others[i % others.length].id,
    i % 3 ? phqa : phq9,
    (no, count) => (no === count ? (i % 3 === 0 ? 1 + (i % 3) : null) : (no + i) % 4),
    1 + (i % 6),
  )
for (let i = 0; i < 30; i++) {
  const a = [phqa, gad, phq9, pcl][i % 4]
  await finish(
    haru.id,
    a,
    (no) => (a === pcl ? (no + i) % 2 : (no + i) % 4 === 3 && no === 9 ? 0 : (no + i) % 4),
    4 + i * 5,
  )
}
if (huge) await finish(haru.id, { id: huge.id }, (no) => no % 10, 2)
for (let i = 0; i < 8; i++)
  await post(`/api/students/${haru.id}/external-results`, {
    test_name:
      i % 3 === 0
        ? `다면적 인성검사 청소년용 재구성판과 기질 및 성격검사를 함께 실시한 종합 심리평가 ${i + 1}차`.slice(
            0,
            100,
          )
        : `MMPI-A ${i + 1}차`,
    administered_on: day(-(i * 20 + 5)),
    agency: i % 2 ? "○○ Wee센터" : "△△대학교병원 소아청소년정신건강의학과 임상심리실 부설 검사센터",
    scores: Array.from({ length: i % 3 === 0 ? 40 : 6 }, (_, k) => ({
      scale: `척도${k + 1}`,
      value: String(40 + ((k * 7 + i) % 45)),
    })),
    summary: para(i % 2 ? 300 : 3800, i),
  })
for (let i = 0; i < 6; i++)
  await post(`/api/students/${haru.id}/drawing-records`, {
    kind: i % 2 ? "kfd" : "htp",
    tested_on: day(-(i * 15 + 2)),
    minutes: 20 + i,
    layout: i % 2 ? "single" : i % 4 ? "separate" : "combined",
    inquiry: {},
    observation: para(3500, i),
    opinion: para(i % 2 ? 200 : 3900, i + 1),
  })

// 학급 검사와 긴 축어록
const session = await post("/api/class-sessions", { assessment_id: phqa.id, grade: 1, class_no: 1 })
const joinFails = fails.length
if (session?.code)
  for (let n = 1; n <= 18; n++) await call("POST", `/api/class/${session.code}/join`, { number: n })
fails.length = joinFails // 명단에 없는 번호는 들어올 수 없으므로 실패로 세지 않는다
const detail = await get(`/api/cases/${haru.latest_case.id}`)
const target = detail?.notes?.find((n) => n.kind === "student" && !n.pre_intake)
if (target)
  await post(`/api/notes/${target.id}/transcript/typed`, {
    text: Array.from(
      { length: 240 },
      (_, i) => `${i % 2 ? "학생" : "상담사"}: ${para(i % 9 === 0 ? 600 : 70, i)}`,
    ).join(String.fromCharCode(10)),
  })

const pending = await get("/api/alerts/pending")
console.log(
  "끝 | 미확인 알림",
  pending?.unacked,
  "(위기 응답",
  pending?.crisis_unacked + ") | 케이스의 상담일지",
  detail?.notes?.length,
  "| 실패",
  fails.length,
)
for (const line of [...new Set(fails.map((f) => f.replace(/[0-9]+/g, "N")))].slice(0, 20))
  console.log("  실패", line.slice(0, 260))
process.exit(fails.length === 0 ? 0 : 1)
