// useState : 상태를 관리하는 React 훅 / useEffect : 화면을 그린 뒤에 할 일을 맡기는 React 훅 (끝의 []가 비어 있으면 처음 한 번만 실행)
import { useState, useEffect } from "react"

import { TRIAL } from "../trial"

// 서버 상태를 나타내는 타입과, 서버 상태 확인 API의 응답 타입
type ServerStatus = "checking" | "ok" | "down"
type HealthResponse = { status: string; service: string; env?: string }  // env: dev | demo | prod (서버 설정 APP_ENV)

// 서버 상태를 확인하는 컴포넌트 (머리말 · 로그인 화면). 정상일 땐 아무것도 그리지 않는다 — 상담사가 할 일이 없는 글은 띄우지 않는다 (4-2-d)
// notice: 로그인 화면만 준다. 시연 서버에서 표시 아래에 '실제 학생 정보는 입력하지 마세요.' 한 줄을 함께 보인다 (F25-a, 결정 140)
function ServerCheck({ notice = false }: { notice?: boolean }) {
  // 서버 상태를 나타내는 상태값을 관리
  const [serverStatus, setServerStatus] = useState<ServerStatus>("checking")
  const [env, setEnv] = useState("") // 시연 서버(demo)면 '베타 테스트' 표시를 띄운다

  // 화면이 처음 렌더링될 때 서버 상태를 확인
  useEffect(() => {
    async function checkServerHealth() {
      try {
        const res = await fetch("/api/health")

        // 백엔드가 꺼져 있어도 Vite가 502로 응답을 반환하기 때문에, 200번대가 아닌 경우는 모두 서버 다운으로 간주
        if (!res.ok) {
          setServerStatus("down")
          return
        }

        // 응답이 200번대인 경우, JSON을 파싱하고 상태를 확인
        const data: HealthResponse = await res.json()
        if (data.status === "ok") {
          setServerStatus("ok")
          setEnv(data.env ?? "")
        } else {
          setServerStatus("down")
        }
      } catch {
        // 답 자체가 없거나, 본문이 JSON이 아닌 경우도 서버 다운으로 간주
        setServerStatus("down")
      }
    }
    checkServerHealth()
  }, [])

  if (serverStatus === "down") {
    return <span className="server-status" data-status="down">서버에 연결되지 않았습니다</span>
  }
  if (env === "demo") {
    // 시연 서버의 표시 (F25-a, 결정 140): 전에는 '시연용, 가상 데이터'였다. 이 서버에는 여전히 가상 자료만 넣는다(실제 학생 자료는 정식 배포 뒤에만).
    // 표시에서 그 말이 빠졌으므로, 써 보는 사람이 실제 학생 정보를 넣지 않게 로그인 화면에 한 줄을 둔다
    return (
      <>
        <span className="server-status" data-status="demo">{TRIAL ? "체험판" : "베타 테스트"}</span>
        {notice && <p className="server-note">실제 학생 정보는 입력하지 마세요.</p>}
      </>
    )
  }
  return null // 확인 중 · 정상: 글 없음
}

export default ServerCheck
