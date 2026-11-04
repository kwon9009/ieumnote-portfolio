import { useSearchParams } from "react-router"

import CertificateExport from "../components/CertificateExport"
import LedgerExport from "../components/LedgerExport"
import NeisExport from "../components/NeisExport"
import RecordExport from "../components/RecordExport"
import ResultsExport from "../components/ResultsExport"
import SummaryExport from "../components/SummaryExport"

// 실적 내보내기 (F9-b · F9-c, 결정 56 · 81): '관리' 창에서 연다. 탭 여섯 — 나이스 업로드 파일(①) · 상담관리대장(②) · 학생별 상담기록 · 상담 사실 확인서(③) · 검사 결과 · 실적 집계(F9-c).
// 위기 학생 명단은 공식 양식이 없어 뺐다(결정 75) — 정서행동특성검사 관리 매뉴얼의 관심군 관리 양식을 구한 뒤 다시.
// 탭은 주소(?tab=ledger)에 — 뒤로 가기 · 새로고침에 남는다. 인쇄는 장(대장 · 기록 · 확인서)만 찍힌다(index.css @media print)
const TABS = [["neis", "나이스 업로드 파일"], ["ledger", "상담관리대장"], ["record", "학생별 상담기록"], ["certificate", "상담 사실 확인서"], ["results", "검사 결과"], ["summary", "실적 집계"]] as const
type Tab = (typeof TABS)[number][0]

function ExportsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const wanted = searchParams.get("tab")
  const tab: Tab = TABS.some(([key]) => key === wanted) ? (wanted as Tab) : "neis"

  // 탭을 바꿔도 고른 학생(?student=)은 기록 · 확인서 사이에서 그대로 — 나이스 · 대장 탭엔 학생이 없으니 뗀다 (F9-b-④에서 고침)
  function open(key: Tab) {
    const next = new URLSearchParams(searchParams)
    if (key === "neis") next.delete("tab")
    else next.set("tab", key)
    if (key !== "record" && key !== "certificate") next.delete("student")
    setSearchParams(next)
  }

  return (
    <section className="exports" data-tab={tab}>
      <div className="exports-head">
        <h2>실적 내보내기</h2>
      </div>
      <div className="export-tabs">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" className="chip" aria-pressed={tab === key} onClick={() => open(key)}>{label}</button>
        ))}
      </div>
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
