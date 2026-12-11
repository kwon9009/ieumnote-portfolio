import { useSearchParams } from "react-router"

import CertificateExport from "../components/CertificateExport"
import LedgerExport from "../components/LedgerExport"
import NeisExport from "../components/NeisExport"
import RecordExport from "../components/RecordExport"
import ResultsExport from "../components/ResultsExport"
import SummaryExport from "../components/SummaryExport"

// 서류 화면 (F9-b, F9-c, F25-w): 왼쪽 메뉴의 서류 묶음이 여는 화면들이다. 주소는 하나(/exports)이고 고른 서류는 ?tab= 에 있다(뒤로 가기와 새로고침에 남는다).
// 제목은 누른 메뉴의 이름과 같다(결정 161). F25-w 전에는 어느 서류를 열어도 제목이 '실적 내보내기'였고, 그 아래에 메뉴와 같은 서류들을 다시 늘어놓은 탭 줄이 있었다.
// 서류가 둘인 '상담기록과 확인서'에만 둘 사이를 고르는 버튼 줄이 있다. 인쇄에는 서류만 찍힌다(index.css @media print).
// 위기 학생 명단은 공식 양식이 없어 뺐다(결정 75): 정서행동특성검사 관리 매뉴얼의 관심군 관리 양식을 구한 뒤 다시 넣는다.
// 서류마다 [주소의 값, 화면 제목]. 제목은 components/NavMenu.tsx에 적은 메뉴의 이름과 같아야 한다(backend/tests/test_screen_names.py와 e2e/icons.mjs가 견준다)
const DOCS = [["neis", "나이스 업로드"], ["ledger", "상담관리대장"], ["record", "상담기록과 확인서"], ["certificate", "상담기록과 확인서"], ["results", "검사 결과"], ["summary", "실적 집계"]] as const
// '상담기록과 확인서'의 서류 둘: [주소의 값, 버튼의 글]. 버튼의 글은 그 서류의 이름이다(브라우저 탭의 제목 pageTitle.ts와 같다. 인쇄한 서류의 제목은 학교가 '양식 수정'에서 정하는 것이라 다를 수 있다)
const PAIR = [["record", "학생별 상담기록"], ["certificate", "상담 사실 확인서"]] as const

function ExportsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const wanted = searchParams.get("tab")
  const [tab, title] = DOCS.find(([key]) => key === wanted) ?? DOCS[0] // 값이 없거나 모르는 값이면 나이스 업로드

  // 기록과 확인서 사이를 오갈 때 고른 학생(?student=)은 그대로 간다 (F9-b-④에서 고침)
  function open(key: (typeof PAIR)[number][0]) {
    const next = new URLSearchParams(searchParams)
    next.set("tab", key)
    setSearchParams(next)
  }

  return (
    <section className="exports" data-tab={tab}>
      <div className="exports-head">
        <h2>{title}</h2>
      </div>
      {(tab === "record" || tab === "certificate") && (
        <div className="export-tabs" role="group" aria-label="서류">
          {PAIR.map(([key, label]) => (
            <button key={key} type="button" className="chip" aria-pressed={tab === key} onClick={() => open(key)}>{label}</button>
          ))}
        </div>
      )}
      {tab === "neis" && <NeisExport />}
      {tab === "ledger" && <LedgerExport />}
      {tab === "record" && <RecordExport />}
      {tab === "certificate" && <CertificateExport />}
      {tab === "results" && <ResultsExport />}
      {tab === "summary" && <SummaryExport />}
    </section>
  )
}

export default ExportsPage
