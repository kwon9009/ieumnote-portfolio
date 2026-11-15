import type { ReactNode } from "react"

import { useSettings } from "../settings"

// 서류의 제목 상자 (F22-j): 제목을 상자 안 가운데에 두고 학교 이름을 그 오른쪽 아래에 적는다.
// 교육부 「위(Wee) 클래스 및 센터 운영 가이드」(2025)의 서식 1부터 9가 모두 이 꼴이다. 학교 서식(서식 1, 서식 2)은 상자 안 오른쪽 아래에 '00학교'를 적는다.
// school을 false로 주면 학교 이름을 적지 않는다(상담 사실 확인서는 맨 아래에 학교장 이름으로 낸다)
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
