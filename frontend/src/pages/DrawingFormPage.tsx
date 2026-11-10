import { Link, useParams } from "react-router"

import DrawingSheet from "../components/DrawingSheet"
import { isDrawingKind } from "../drawing"

// 그림검사 기록지 주소 (F18-c): 기록지(components/DrawingSheet)를 한 장으로 보여 주고 인쇄한다.
// 검사 시작 화면은 같은 기록지를 품고 있다가 그 자리에서 인쇄하므로(F18-h, 결정 94 — 새 탭을 열지 않는다) 이 주소는 바로 열었을 때(즐겨찾기 · 주소 입력)를 위해 남겨 둔다.
function DrawingFormPage() {
  const { kind } = useParams()
  if (!isDrawingKind(kind)) {
    return <section className="drawing-form"><p>없는 기록지입니다.</p><Link to="/assess">검사 시작으로</Link></section>
  }
  return (
    <DrawingSheet
      kind={kind}
      actions={(
        <div className="drawing-form-actions">
          <Link to="/assess" className="link-button">← 검사 시작</Link>
          <button type="button" className="fill-button" onClick={() => window.print()}>인쇄</button>
        </div>
      )}
    />
  )
}

export default DrawingFormPage
