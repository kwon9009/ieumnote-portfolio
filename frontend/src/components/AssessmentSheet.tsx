import { Fragment } from "react"

import type { SheetLayout } from "../types"

// 인쇄용 검사지. 서버가 준 배치표(mm)대로 A4 한 장을 그린다
// 서버가 같은 배치표로 사진을 읽으므로 화면에서 위치나 크기를 바꾸면 안 된다
export type SheetWho = { name: string; seat: string; date: string }
type Props = { layout: SheetLayout; who: SheetWho | null }

function AssessmentSheet({ layout, who }: Props) {
  const r = layout.bubble_radius

  return (
    <div
      className="sheet"
      style={{ width: `${layout.page_width}mm`, height: `${layout.page_height}mm` }}
    >
      {layout.markers.map((marker) => (
        <svg
          key={marker.id}
          className="sheet-marker"
          style={{
            left: `${marker.x}mm`,
            top: `${marker.y}mm`,
            width: `${marker.size}mm`,
            height: `${marker.size}mm`,
          }}
          viewBox="0 0 6 6"
          shapeRendering="crispEdges"
          aria-hidden="true"
        >
          {marker.bits.flatMap((row, y) =>
            row.map((bit, x) =>
              bit === 1 ? <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" /> : null,
            ),
          )}
        </svg>
      ))}
      <h1 className="sheet-title">{layout.title}</h1>
      <p className="sheet-who">
        이름 {who ? <b>{who.name}</b> : "______________"}　　학년/반{" "}
        {who ? <b>{who.seat}</b> : "________"}　　날짜 {who ? <b>{who.date}</b> : "______________"}
      </p>
      {/* 서버가 이 문구의 줄 수를 세어 첫 문항의 위치를 정한다 */}
      <p className="sheet-instruction">{layout.instruction}</p>
      {layout.options.map((option) => (
        <span
          key={option.value}
          className="sheet-option"
          style={{
            left: `${option.x - 8.5}mm`,
            top: `${layout.header_top}mm`,
            height: `${layout.header_height}mm`, // 서버가 가장 긴 보기 이름에 맞춰 계산한다
          }}
        >
          <b>{option.value}</b>
          {option.label}
        </span>
      ))}
      {layout.items.map((item) => (
        <Fragment key={item.no}>
          <span
            className="sheet-item"
            style={{
              left: `${layout.text_x}mm`,
              top: `${item.y - layout.row_height / 2}mm`,
              width: `${layout.text_width}mm`,
              height: `${layout.row_height}mm`,
            }}
          >
            {item.no}. {item.text}
          </span>
          {layout.options.map((option) => (
            <span
              key={option.value}
              className="sheet-bubble"
              data-no={item.no}
              data-value={option.value}
              style={{
                left: `${option.x - r}mm`,
                top: `${item.y - r}mm`,
                width: `${r * 2}mm`,
                height: `${r * 2}mm`,
              }}
            />
          ))}
        </Fragment>
      ))}
      <p className="sheet-footer">{layout.footer}</p>
    </div>
  )
}

export default AssessmentSheet
