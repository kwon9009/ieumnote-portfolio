import type { DrawingKind, DrawingLayout, DrawingPart } from "./types"

// 그림검사(HTP · KFD) 공통 정의 (F18-d, 결정 90): 종류 · 그림 방식 · 그림 자리 · 예시 질문 · 실시 안내.
// 기록 양식(components/DrawingRecordForm)과 인쇄용 기록지(pages/DrawingFormPage)가 같이 쓴다 — 서버(schemas/drawing.py)의 목록과 같아야 한다.
// 질문은 예시일 뿐이다 — 무엇을 물을지는 상담사 재량(다른 상담 도구의 HTP 화면과 같은 방식). 해석 매뉴얼(Buck · Burns & Kaufman)의 문장은 옮기지 않았다.
export const KIND_LABEL: Record<DrawingKind, string> = { htp: "HTP", kfd: "KFD" }
export const KIND_FULL: Record<DrawingKind, string> = { htp: "집 · 나무 · 사람", kfd: "동적 가족화" }
export const LAYOUT_LABEL: Record<DrawingLayout, string> = { combined: "통합형 (한 장에 셋)", separate: "개별형 (장마다)", single: "한 장" }
export const PART_LABEL: Record<DrawingPart, string> = { combined: "집 · 나무 · 사람", house: "집", tree: "나무", person1: "사람(1)", person2: "사람(2)", family: "가족" }

export const LAYOUTS: Record<DrawingKind, DrawingLayout[]> = { htp: ["combined", "separate"], kfd: ["single"] }
export const INQUIRY_PARTS: Record<DrawingKind, DrawingPart[]> = { htp: ["house", "tree", "person1", "person2"], kfd: ["family"] }   // 사후질문은 종이 수와 상관없이 그림 대상마다
export const IMAGE_PARTS: Record<DrawingLayout, DrawingPart[]> = { combined: ["combined"], separate: ["house", "tree", "person1", "person2"], single: ["family"] }   // 그림 이미지는 종이마다 한 장
export const OPTIONAL_PARTS: DrawingPart[] = ["person2"]   // 반대 성별의 사람 — 그리게 했을 때만

const PERSON = ["이 사람은 누구인가요? 몇 살인가요?", "지금 무엇을 하고 있나요?", "기분은 어떤가요?", "가장 바라는 것은 무엇인가요?"]
export const EXAMPLE_QUESTIONS: Record<DrawingPart, string[]> = {
  combined: [],
  house: ["이 집에는 누가 살고 있나요?", "집 안 분위기는 어떤가요?", "가장 마음에 드는 방은 어디인가요?", "이 집에 더 있었으면 하는 것은?"],
  tree: ["무슨 나무인가요? 몇 살쯤 되었나요?", "살아 있나요, 튼튼한가요?", "이 나무에 가장 필요한 것은?", "나무 주변에는 무엇이 있나요?"],
  person1: PERSON,
  person2: PERSON,
  family: ["그림 속 사람은 각각 누구인가요? (왼쪽부터)", "각 사람은 지금 무엇을 하고 있나요?", "나는 어디에 있나요? 무엇을 하고 있나요?", "이 가족의 분위기는 어떤가요?", "가장 가깝게 느끼는 사람은 누구인가요?", "그림에 없는 가족이 있나요?", "이 가족에게 바라는 것이 있다면?"],
}

export const HOW_TO: Record<DrawingKind, { prepare: string; steps: string[] }> = {
  htp: {
    prepare: "A4 용지, 연필, 지우개를 준비합니다. 그림 솜씨는 상관없다고 미리 말해 줍니다. 통합형은 한 장에 셋을, 개별형은 종이를 바꿔 가며 하나씩 그립니다.",
    steps: ["\"집을 그려 주세요.\"", "\"나무를 그려 주세요.\"", "\"사람을 그려 주세요.\" (다 그리면 반대 성별의 사람을 한 명 더 그리게 할 수 있습니다)"],
  },
  kfd: {
    prepare: "A4 용지, 연필, 지우개를 준비합니다. 그림 솜씨는 상관없다고 미리 말해 줍니다.",
    steps: ["\"가족 모두가 무언가를 하고 있는 그림을 그려 주세요. 만화나 막대 사람이 아니라 온전한 사람으로요.\"", "다 그리면 인물마다 누구이고 무엇을 하고 있는지 묻습니다."],
  },
}

export function isDrawingKind(value: string | undefined): value is DrawingKind {
  return value === "htp" || value === "kfd"
}

// 이력 표의 한 줄 요약: "그림 2장 · 사후질문 3 · 소견"
export function drawingSummary(record: { images: unknown[]; inquiry: Partial<Record<DrawingPart, string>>; opinion: string | null }): string {
  const parts = [`그림 ${record.images.length}장`]
  const asked = Object.values(record.inquiry).filter((text) => text && text.trim() !== "").length
  if (asked > 0) {
    parts.push(`사후질문 ${asked}`)
  }
  if (record.opinion) {
    parts.push("소견")
  }
  return parts.join(" · ")
}
