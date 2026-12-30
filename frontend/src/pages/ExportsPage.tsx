import { useSearchParams } from "react-router"

import CertificateExport from "../components/CertificateExport"
import LedgerExport from "../components/LedgerExport"
import NeisExport from "../components/NeisExport"
import RecordExport from "../components/RecordExport"
import ResultsExport from "../components/ResultsExport"
import SummaryExport from "../components/SummaryExport"

// [주소의 ?tab= 값, 화면 제목]. 제목은 NavMenu.tsx의 메뉴 이름과 같아야 한다(tests/test_screen_names.py에서 확인한다)
const DOCS = [
  ["neis", "나이스 업로드"],
  ["ledger", "상담관리대장"],
  ["record", "상담기록과 확인서"],
  ["certificate", "상담기록과 확인서"],
  ["results", "검사 결과"],
  ["summary", "실적 집계"],
] as const
// '상담기록과 확인서'에서 고르는 두 서류. [주소의 값, 버튼의 글]
const PAIR = [
  ["record", "학생별 상담기록"],
  ["certificate", "상담 사실 확인서"],
] as const

function ExportsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const wanted = searchParams.get("tab")
  // 값이 없거나 모르는 값이면 나이스 업로드
  const [tab, title] = DOCS.find(([key]) => key === wanted) ?? DOCS[0]

  // 두 서류를 오갈 때 고른 학생(?student=)은 유지한다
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
            <button
              key={key}
              type="button"
              className="chip"
              aria-pressed={tab === key}
              onClick={() => open(key)}
            >
              {label}
            </button>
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
