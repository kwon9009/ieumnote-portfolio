import { useSearchParams } from "react-router"

import LedgerExport from "../components/LedgerExport"
import NeisExport from "../components/NeisExport"

// 실적 내보내기 (F9-b, 결정 56): '관리' 창에서 연다. 탭 둘 — 나이스 업로드 파일(①) · 상담관리대장(②). 학생별 상담기록 · 상담확인서는 ③.
// 위기 학생 명단은 공식 양식이 없어 뺐다(결정 75) — 정서행동특성검사 관리 매뉴얼의 관심군 관리 양식을 구한 뒤 다시.
// 탭은 주소(?tab=ledger)에 — 뒤로 가기 · 새로고침에 남는다. 인쇄는 대장 · 명단 장만 찍힌다(index.css @media print)
const TABS = [["neis", "나이스 업로드 파일"], ["ledger", "상담관리대장"]] as const
type Tab = (typeof TABS)[number][0]

function ExportsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const wanted = searchParams.get("tab")
  const tab: Tab = TABS.some(([key]) => key === wanted) ? (wanted as Tab) : "neis"

  return (
    <section className="exports" data-tab={tab}>
      <div className="exports-head">
        <h2>실적 내보내기</h2>
      </div>
      <div className="export-tabs">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" className="chip" aria-pressed={tab === key} onClick={() => setSearchParams(key === "neis" ? {} : { tab: key })}>{label}</button>
        ))}
      </div>
      {tab === "neis" && <NeisExport />}
      {tab === "ledger" && <LedgerExport />}
    </section>
  )
}

export default ExportsPage
