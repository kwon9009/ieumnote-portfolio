import { Link, useParams } from "react-router"

import DrawingSheet from "../components/DrawingSheet"
import { isDrawingKind } from "../drawing"

// 그림검사 기록지를 주소로 바로 열 때의 화면. 개인 검사 화면에서는 그 자리에서 인쇄한다
function DrawingFormPage() {
  const { kind } = useParams()
  if (!isDrawingKind(kind)) {
    return (
      <section className="drawing-form">
        <p>없는 기록지입니다.</p>
        <Link to="/assess">개인 검사로</Link>
      </section>
    )
  }
  return (
    <DrawingSheet
      kind={kind}
      actions={
        <div className="drawing-form-actions">
          <Link to="/assess" className="link-button">
            ← 개인 검사로
          </Link>
          <button type="button" className="fill-button" onClick={() => window.print()}>
            인쇄
          </button>
        </div>
      }
    />
  )
}

export default DrawingFormPage
