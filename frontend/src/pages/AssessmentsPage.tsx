import { Fragment, useEffect, useState } from "react"
import { Link, useNavigate } from "react-router"

import { ApiError, getRegistry } from "../api"
import { REGISTRY_STATUS_LABEL, REGISTRY_VISIBILITY_LABEL } from "../labels"
import type { RegistryList } from "../types"

// 검사 관리 (F11, 결정 79 — 시안 ⑤ 검사 라이브러리): '관리' 창의 '검사 관리' → 이 화면. 위는 기본 제공 검사(data/assessments — 여기서 고칠 수 없다),
// 아래는 우리 학교에서 등록한 검사(초안 · 사용 중지 포함, 등록자 · 공개 범위 · 상태 · 실시 수). 줄을 누르면 등록기(남의 검사는 보기만). '검사 등록'은 새 양식.
// 맨 위 한 줄(결정 80): 등록할 수 있는 검사 셋(자체 제작 · 공개 척도 · 서면 허락)과 출판사 검사는 등록 불가 — 교육청 심사 · 저작권 때문에 화면에서 선을 긋는다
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
      <p className="registry-rule">등록할 수 있는 검사는 학교 자체 설문, 사용 조건을 확인한 공개 척도, 저자나 출판사의 서면 허락을 받은 척도입니다. 출판사에서 판매하는 검사(MMPI, TCI 등)는 문항을 등록할 수 없고, 결과는 학생 화면의 검사 이력에 '외부 검사 결과 기록'으로 적습니다.</p>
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
                  {/* 비고: 구절마다 한 덩어리라 좁은 화면에서도 구절 안에서는 줄이 바뀌지 않는다 (F23-b) */}
                  <td>
                    {[one.has_crisis_item && "위기 문항 포함", one.printable && "검사지 인쇄", one.interview_sheet && "면담 기록지 인쇄"]
                      .filter((remark): remark is string => typeof remark === "string")
                      .map((remark, index) => <Fragment key={remark}>{index > 0 && ", "}<span className="registry-remark">{remark}</span></Fragment>)}
                  </td>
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
        </>
      )}
    </section>
  )
}

export default AssessmentsPage
