import type { ReactNode } from "react"

import DocTitle from "./DocTitle"
import { KIND_FULL, KIND_LABEL } from "../drawing"
import type { DrawingKind } from "../types"

const BOXES: Record<DrawingKind, { label: string; height: number }[]> = {
  htp: [
    { label: "집", height: 52 },
    { label: "나무", height: 52 },
    { label: "사람", height: 52 },
  ],
  kfd: [{ label: "가족", height: 156 }],
}

function Box({ label, height }: { label: string; height: number }) {
  return (
    <tr style={{ height: `${height}mm` }}>
      <th>{label}</th>
      <td />
    </tr>
  )
}

// 그림검사 기록지. 종이로 실시하면서 손으로 적는 A4 한 장짜리 양식
function DrawingSheet({
  kind,
  actions,
}: {
  kind: DrawingKind
  actions?: ReactNode // 맨 위의 버튼 줄. 인쇄되지 않는다
}) {
  return (
    <section className="drawing-form">
      {actions}
      <DocTitle>
        <h2>
          {KIND_LABEL[kind]} 그림검사 기록지 <span className="muted">{KIND_FULL[kind]}</span>
        </h2>
      </DocTitle>
      <table className="form-table drawing-meta">
        <tbody>
          {/* 빈칸을 밑줄 글자로 그리면 글꼴에 따라 폭이 달라져 mm로 그린다 */}
          <tr>
            <th>학생</th>
            <td />
            <th>실시일</th>
            <td>
              <span className="form-blank" style={{ width: "10mm" }} />년{" "}
              <span className="form-blank" style={{ width: "10mm" }} />월{" "}
              <span className="form-blank" style={{ width: "10mm" }} />일
            </td>
          </tr>
          <tr>
            <th>걸린 시간</th>
            <td colSpan={kind === "htp" ? undefined : 3}>
              <span className="form-blank" style={{ width: "15mm" }} />분
            </td>
            {kind === "htp" && (
              <>
                <th>그림 방식</th>
                <td>
                  <span className="form-box" />
                  통합형(한 장) <span className="form-box drawing-meta-next" />
                  개별형(장마다)
                </td>
              </>
            )}
          </tr>
        </tbody>
      </table>
      <table className="form-table drawing-boxes">
        <tbody>
          <Box label="관찰" height={30} />
          {BOXES[kind].map((box) => (
            <Box key={box.label} label={box.label} height={box.height} />
          ))}
          <Box label="소견" height={34} />
        </tbody>
      </table>
    </section>
  )
}

export default DrawingSheet
