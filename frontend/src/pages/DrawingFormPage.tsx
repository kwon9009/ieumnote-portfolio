import { Link, useParams } from "react-router"

import { KIND_FULL, KIND_LABEL, isDrawingKind } from "../drawing"
import type { DrawingKind } from "../types"

// 그림검사 기록지 인쇄 (F18-c, F18-f, 결정 89, 92): 종이로 실시하며 손으로 적는 자체 양식. 설명과 질문 목록은 두지 않는다(상담사는 절차를 안다, 2026-11-10 리뷰).
// 그림 대상마다 네모 칸 하나(물은 것과 답을 상담사 재량으로 적는다), 그 위에 관찰 칸, 아래에 소견 칸. A4 한 장(여백 10mm)에 맞춘 높이(mm).
// 적은 것은 검사 시작의 '그림검사 기록'에 옮기고 그림 사진을 붙인다. AI는 그림을 해석하지 않는다.
const BOXES: Record<DrawingKind, { label: string; height: number }[]> = {
  htp: [{ label: "집", height: 54 }, { label: "나무", height: 54 }, { label: "사람", height: 54 }],
  kfd: [{ label: "가족", height: 160 }],
}

function Box({ label, height }: { label: string; height: number }) {
  return <div className="drawing-box" style={{ height: `${height}mm` }}><span>{label}</span></div>
}

function DrawingFormPage() {
  const { kind } = useParams()
  if (!isDrawingKind(kind)) {
    return <section className="drawing-form"><p>없는 기록지입니다.</p><Link to="/assess">검사 시작으로</Link></section>
  }
  return (
    <section className="drawing-form">
      <div className="drawing-form-actions">
        <Link to="/assess" className="link-button">← 검사 시작</Link>
        <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
      </div>
      <h2>{KIND_LABEL[kind]} 그림검사 기록지 <span className="muted">{KIND_FULL[kind]}</span></h2>
      <div className="drawing-form-meta">
        <span>학생 ______________________</span>
        <span>실시일 ____년 ____월 ____일</span>
        <span>걸린 시간 ______분</span>
        {kind === "htp" && <span>□ 통합형(한 장) □ 개별형(장마다)</span>}
      </div>
      <Box label="관찰" height={30} />
      {BOXES[kind].map((box) => <Box key={box.label} label={box.label} height={box.height} />)}
      <Box label="소견" height={34} />
    </section>
  )
}

export default DrawingFormPage
