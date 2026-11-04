import { useEffect, useState } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, getRegistry } from "../api"
import { REGISTRY_STATUS_LABEL, REGISTRY_VISIBILITY_LABEL } from "../labels"
import type { RegistryList } from "../types"

// 검사 관리 (F11, 결정 79 — 시안 ⑤ 검사 라이브러리): '관리' 창의 '검사 관리' → 이 화면. 위는 기본 제공 검사(data/assessments — 여기서 고칠 수 없다),
// 아래는 우리 학교에서 등록한 검사(초안 · 사용 중지 포함, 등록자 · 공개 범위 · 상태 · 실시 수). 줄을 누르면 등록기(남의 검사는 보기만). '검사 등록'은 새 양식
function AssessmentsPage() {
  const navigate = useNavigate()
  const [list, setList] = useState<RegistryList | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    getRegistry().then(setList).catch((err) => setError(err instanceof ApiError ? err.message : "서버에 연결할 수 없습니다."))
  }, [])

  return (
    <section className="registry-list">
      <div className="exports-head">
        <h2>검사 관리</h2>
        <button type="button" className="fill-button" onClick={() => navigate("/assessments/new")}>검사 등록</button>
      </div>
      {error && <p className="form-error">{error}</p>}
      {list === null && !error && <p className="muted">불러오는 중…</p>}
      {list !== null && (
        <>
          <h3>기본 제공 검사</h3>
          <table className="student-table registry-table registry-builtin">
            <thead>
              <tr><th>검사명</th><th>측정</th><th>문항</th><th>대상</th><th>비고</th></tr>
            </thead>
            <tbody>
              {list.builtin.map((one) => (
                <tr key={one.id}>
                  <td>{one.name}{one.full_name && <span className="muted registry-full"> {one.full_name}</span>}</td>
                  <td>{one.topic ?? ""}</td>
                  <td className="num">{one.item_count}</td>
                  <td>{one.target ?? ""}</td>
                  <td>{[one.has_crisis_item && "위기 문항 포함", one.printable && "검사지 인쇄"].filter(Boolean).join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>우리 학교에서 등록한 검사</h3>
          {list.registered.length === 0 ? (
            <p className="muted">등록한 검사가 없습니다.</p>
          ) : (
            <table className="student-table registry-table registry-registered">
              <thead>
                <tr><th>검사명</th><th>측정</th><th>문항</th><th>등록자</th><th>공개 범위</th><th>상태</th><th>실시</th></tr>
              </thead>
              <tbody>
                {list.registered.map((one) => (
                  <tr key={one.id} data-status={one.status} data-mine={one.mine}>
                    <td><Link to={`/assessments/${one.id}`}>{one.name}</Link>{one.has_crisis_item && <span className="badge-crisis">위기 문항 포함</span>}</td>
                    <td>{one.topic ?? ""}</td>
                    <td className="num">{one.item_count}</td>
                    <td>{one.owner_name ?? ""}</td>
                    <td>{REGISTRY_VISIBILITY_LABEL[one.visibility] ?? one.visibility}</td>
                    <td><span className="registry-status" data-status={one.status}>{REGISTRY_STATUS_LABEL[one.status] ?? one.status}</span></td>
                    <td className="num">{one.run_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="muted registry-note">등록 검사의 사용권 확인 책임은 등록자에게 있습니다. 일부 상업 검사는 문항의 전산 등록이 금지되어 있으니 출판사 약관을 확인하세요.</p>
        </>
      )}
    </section>
  )
}

export default AssessmentsPage
