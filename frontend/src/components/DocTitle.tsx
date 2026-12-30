import type { ReactNode } from "react"

import { useSettings } from "../settings"

// 서류의 제목 상자. 학교 이름은 상자 안 오른쪽 아래에 적는다(교육부 「위(Wee) 클래스 및 센터 운영 가이드」의 서식 1과 2)
function DocTitle({ children, school = true }: { children: ReactNode; school?: boolean }) {
  const name = useSettings()?.school.name ?? ""
  return (
    <div className="doc-title">
      {children}
      {school && name !== "" && <span className="doc-title-school">{name}</span>}
    </div>
  )
}

export default DocTitle
