// useState : 상태를 관리하는 React 훅 / useEffect : 화면을 그린 뒤에 할 일을 맡기는 React 훅 (끝의 []가 비어 있으면 처음 한 번만 실행)
import { useState, useEffect } from "react"

// 서버 상태를 나타내는 타입과, 서버 상태 확인 API의 응답 타입
type ServerStatus = "checking" | "ok" | "down"
type HealthResponse = { status: string; service: string }

// 상태별 화면 문구 - 셋 중 하나라도 빠지면 TypeScript가 알려줌
const STATUS_LABEL: Record<ServerStatus, string> = {
  checking: "서버 상태 확인 중...",
  ok: "서버가 연결되었습니다.",
  down: "서버가 연결되지 않았습니다.",
}

// 서버 상태를 확인하고, 화면에 표시하는 컴포넌트
function App() {
  // 서버 상태를 나타내는 상태값을 관리
  const [serverStatus, setServerStatus] = useState<ServerStatus>("checking")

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

  return (
    <main>
      <h1 className="brand">이음노트</h1>
      {/* 서버 상태에 따라 다른 문구를 화면에 표시 */}
      <p className="server-status" data-status={serverStatus}>
        {STATUS_LABEL[serverStatus]}
      </p>
    </main>
  )
}

export default App
