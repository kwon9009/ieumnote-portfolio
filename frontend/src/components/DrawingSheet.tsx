import type { ReactNode } from "react"

import DocTitle from "./DocTitle"
import { KIND_FULL, KIND_LABEL } from "../drawing"
import type { DrawingKind } from "../types"

// 그림검사 기록지 (F18-c, F18-f, F18-h, 결정 89, 92, 94): 종이로 실시하며 손으로 적는 자체 양식. 설명과 질문 목록은 두지 않는다(상담사는 절차를 안다, 2026-11-10 리뷰).
// 그림 대상마다 네모 칸 하나(물은 것과 답을 상담사 재량으로 적는다), 그 위에 관찰 칸, 아래에 소견 칸. A4 한 장(@page doc)에 맞춘 높이(mm).
// 모양은 다른 서류와 같다 (F22-j): 제목은 상자 안 가운데, 적는 칸은 표의 줄 하나씩이고 왼쪽에 이름 칸이 있다(교육부 Wee 가이드 [서식 4]의 호소내용, 개입내용 칸과 같은 꼴).
// 서명 줄은 두지 않는다(요구 사항 2026-11-15: 검사지와 검사 기록지에는 넣지 않는다. 제출하는 행정 서류와 상담 서류에만 둔다).
// 두 곳이 쓴다: 검사 시작 화면(화면에선 숨겨 두고 인쇄 창에서만 찍는다 — 새 탭을 열지 않는다, F18-h)과 기록지 주소(/forms/drawing/:kind, DrawingFormPage).
// 적은 것은 기록 양식(DrawingRecordForm)에 옮기고 그림 사진을 붙인다. AI는 그림을 해석하지 않는다.
const BOXES: Record<DrawingKind, { label: string; height: number }[]> = {
  htp: [{ label: "집", height: 52 }, { label: "나무", height: 52 }, { label: "사람", height: 52 }],
  kfd: [{ label: "가족", height: 156 }],
}

function Box({ label, height }: { label: string; height: number }) {
  return <tr style={{ height: `${height}mm` }}><th>{label}</th><td /></tr>
}

function DrawingSheet({ kind, actions }: {
  kind: DrawingKind
  actions?: ReactNode // 기록지 주소의 맨 위 줄(← 검사 시작 · 인쇄) — 인쇄엔 찍히지 않는다. 검사 시작 화면은 주지 않는다
}) {
  return (
    <section className="drawing-form">
      {actions}
      <DocTitle><h2>{KIND_LABEL[kind]} 그림검사 기록지 <span className="muted">{KIND_FULL[kind]}</span></h2></DocTitle>
      <table className="form-table drawing-meta">
        <tbody>
          {/* 손으로 적는 빈칸과 표시 칸은 mm로 그린다 (F22-e): 밑줄 글자와 네모 글자로 두면 글꼴에 따라 폭이 달라진다(인쇄 글꼴을 바꾸자 빈칸이 3분의 2로 줄었다) */}
          <tr>
            <th>학생</th><td />
            <th>실시일</th><td><span className="form-blank" style={{ width: "10mm" }} />년 <span className="form-blank" style={{ width: "10mm" }} />월 <span className="form-blank" style={{ width: "10mm" }} />일</td>
          </tr>
          <tr>
            <th>걸린 시간</th><td colSpan={kind === "htp" ? undefined : 3}><span className="form-blank" style={{ width: "15mm" }} />분</td>
            {kind === "htp" && <><th>그림 방식</th><td><span className="form-box" />통합형(한 장) <span className="form-box drawing-meta-next" />개별형(장마다)</td></>}
          </tr>
        </tbody>
      </table>
      <table className="form-table drawing-boxes">
        <tbody>
          <Box label="관찰" height={30} />
          {BOXES[kind].map((box) => <Box key={box.label} label={box.label} height={box.height} />)}
          <Box label="소견" height={34} />
        </tbody>
      </table>
    </section>
  )
}

export default DrawingSheet
