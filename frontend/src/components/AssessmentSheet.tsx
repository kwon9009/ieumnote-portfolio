import { Fragment } from "react"

import type { SheetLayout } from "../types"

// 인쇄용 검사지 (F8, 결정 29): 서버의 배치표(mm) 그대로 A4 한 장을 그린다 — 서버가 찍은 사진을 이 표대로 읽으므로 화면은 숫자를 바꾸지 않는다.
// 귀퉁이 네 표식은 6×6 격자(검정 = 1)를 그대로 그린다. 검사 시작 화면이 인쇄에만 보이게 품고 있다(2026-11-04 리뷰: 새 탭 없이 바로 인쇄).
// 학생을 고른 채 인쇄하면 이름 · 학년/반 · 날짜(실시일)가 채워지고, 안 골랐으면 빈칸(한 장을 복사해 반 전체에 쓴다). 머리글은 사진 인식과 무관하다(동그라미 · 표식만 읽는다)
export type SheetWho = { name: string; seat: string; date: string }
type Props = { layout: SheetLayout; who: SheetWho | null }

function AssessmentSheet({ layout, who }: Props) {
  const r = layout.bubble_radius

  return (
    <div className="sheet" style={{ width: `${layout.page_width}mm`, height: `${layout.page_height}mm` }}>
      {layout.markers.map((marker) => (
        <svg
          key={marker.id}
          className="sheet-marker"
          style={{ left: `${marker.x}mm`, top: `${marker.y}mm`, width: `${marker.size}mm`, height: `${marker.size}mm` }}
          viewBox="0 0 6 6"
          shapeRendering="crispEdges"
          aria-hidden="true"
        >
          {marker.bits.flatMap((row, y) => row.map((bit, x) => (bit === 1 ? <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" /> : null)))}
        </svg>
      ))}

      <h1 className="sheet-title">{layout.title}</h1>
      <p className="sheet-who">
        이름 {who ? <b>{who.name}</b> : "______________"}　　학년/반 {who ? <b>{who.seat}</b> : "________"}　　날짜 {who ? <b>{who.date}</b> : "______________"}
      </p>
      <p className="sheet-instruction">{layout.instruction}</p>  {/* 표시 방법 한 문장까지 서버가 붙여 준다 — 줄 수를 서버가 세어 첫 문항 줄을 정하므로 (F18-d) */}

      {layout.options.map((option) => (
        <span key={option.value} className="sheet-option" style={{ left: `${option.x - 8.5}mm`, top: `${layout.header_top}mm`, height: `${layout.header_height}mm` }}>  {/* 높이는 서버가 가장 긴 보기 이름으로 잰다 (F18-e) */}
          <b>{option.value}</b>
          {option.label}
        </span>
      ))}

      {layout.items.map((item) => (
        <Fragment key={item.no}>
          <span
            className="sheet-item"
            style={{ left: `${layout.text_x}mm`, top: `${item.y - layout.row_height / 2}mm`, width: `${layout.text_width}mm`, height: `${layout.row_height}mm` }}
          >
            {item.no}. {item.text}
          </span>
          {layout.options.map((option) => (
            <span
              key={option.value}
              className="sheet-bubble"
              data-no={item.no}
              data-value={option.value}
              style={{ left: `${option.x - r}mm`, top: `${item.y - r}mm`, width: `${r * 2}mm`, height: `${r * 2}mm` }}
            />
          ))}
        </Fragment>
      ))}

      <p className="sheet-footer">{layout.footer}</p>
    </div>
  )
}

export default AssessmentSheet
