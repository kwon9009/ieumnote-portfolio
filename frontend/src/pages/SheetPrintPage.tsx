import { Fragment, useEffect, useState } from "react"
import { Link, useParams } from "react-router"

import { ApiError, getSheet } from "../api"
import type { SheetLayout } from "../types"

// 인쇄용 검사지 (F8, 결정 29): 서버의 배치표(mm) 그대로 A4 한 장을 그린다 — 서버가 찍은 사진을 이 표대로 읽으므로 화면은 숫자를 바꾸지 않는다.
// 학생 자리는 없다(한 장을 복사해 반 전체에 쓴다). 귀퉁이 네 표식은 6×6 격자(검정 = 1)를 그대로 그린다.
function SheetPrintPage() {
  const { assessmentId = "" } = useParams()
  const [layout, setLayout] = useState<SheetLayout | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    getSheet(assessmentId)
      .then(setLayout)
      .catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [assessmentId])

  if (error) {
    return (
      <section>
        <p className="form-error">{error}</p>
        <Link to="/assess">← 검사 시작으로</Link>
      </section>
    )
  }
  if (layout === null) {
    return <p className="muted">불러오는 중…</p>
  }

  const r = layout.bubble_radius
  const headY = layout.items[0].y - layout.row_height / 2 - 9 // 보기 이름 줄: 첫 문항 줄 바로 위

  return (
    <section className="sheet-page">
      {/* 화면에서만 보이는 줄 — 인쇄엔 검사지만 */}
      <div className="sheet-tools">
        <Link to="/assess">← 검사 시작으로</Link>
        <span className="muted">A4 세로, 배율 100%(실제 크기)로 인쇄하세요. 한 장을 복사해 여러 학생에게 써도 됩니다.</span>
        <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
      </div>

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
        <p className="sheet-who">이름 ______________　　학년 · 반 ________　　날짜 ______________</p>
        <p className="sheet-instruction">{layout.instruction} 해당하는 동그라미를 칠하거나 ✓ 표시하세요.</p>

        {layout.options.map((option) => (
          <span key={option.value} className="sheet-option" style={{ left: `${option.x - 8.5}mm`, top: `${headY}mm` }}>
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
    </section>
  )
}

export default SheetPrintPage
