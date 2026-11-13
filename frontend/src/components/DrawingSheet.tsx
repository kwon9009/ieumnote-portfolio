import type { ReactNode } from "react"

import { KIND_FULL, KIND_LABEL } from "../drawing"
import type { DrawingKind } from "../types"

// 그림검사 기록지 (F18-c, F18-f, F18-h, 결정 89, 92, 94): 종이로 실시하며 손으로 적는 자체 양식. 설명과 질문 목록은 두지 않는다(상담사는 절차를 안다, 2026-11-10 리뷰).
// 그림 대상마다 네모 칸 하나(물은 것과 답을 상담사 재량으로 적는다), 그 위에 관찰 칸, 아래에 소견 칸. A4 한 장(여백 10mm, @page form)에 맞춘 높이(mm).
// 두 곳이 쓴다: 검사 시작 화면(화면에선 숨겨 두고 인쇄 창에서만 찍는다 — 새 탭을 열지 않는다, F18-h)과 기록지 주소(/forms/drawing/:kind, DrawingFormPage).
// 적은 것은 기록 양식(DrawingRecordForm)에 옮기고 그림 사진을 붙인다. AI는 그림을 해석하지 않는다.
const BOXES: Record<DrawingKind, { label: string; height: number }[]> = {
  htp: [{ label: "집", height: 54 }, { label: "나무", height: 54 }, { label: "사람", height: 54 }],
  kfd: [{ label: "가족", height: 160 }],
}

function Box({ label, height }: { label: string; height: number }) {
  return <div className="drawing-box" style={{ height: `${height}mm` }}><span>{label}</span></div>
}

function DrawingSheet({ kind, actions }: {
  kind: DrawingKind
  actions?: ReactNode // 기록지 주소의 맨 위 줄(← 검사 시작 · 인쇄) — 인쇄엔 찍히지 않는다. 검사 시작 화면은 주지 않는다
}) {
  return (
    <section className="drawing-form">
      {actions}
      <h2>{KIND_LABEL[kind]} 그림검사 기록지 <span className="muted">{KIND_FULL[kind]}</span></h2>
      <div className="drawing-form-meta">
        {/* 손으로 적는 빈칸과 표시 칸은 mm로 그린다 (F22-e): 밑줄 글자와 네모 글자로 두면 글꼴에 따라 폭이 달라진다(인쇄 글꼴을 바꾸자 빈칸이 3분의 2로 줄었다) */}
        <span>학생 <span className="form-blank" style={{ width: "53mm" }} /></span>
        <span>실시일 <span className="form-blank" style={{ width: "10mm" }} />년 <span className="form-blank" style={{ width: "10mm" }} />월 <span className="form-blank" style={{ width: "10mm" }} />일</span>
        <span>걸린 시간 <span className="form-blank" style={{ width: "15mm" }} />분</span>
        {kind === "htp" && <><span><span className="form-box" />통합형(한 장)</span><span><span className="form-box" />개별형(장마다)</span></>}
      </div>
      <Box label="관찰" height={30} />
      {BOXES[kind].map((box) => <Box key={box.label} label={box.label} height={box.height} />)}
      <Box label="소견" height={34} />
    </section>
  )
}

export default DrawingSheet
