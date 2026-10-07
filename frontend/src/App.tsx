// useState : 상태를 관리하는 React 훅 / useEffect : 화면을 그린 뒤에 할 일을 맡기는 React 훅 (끝의 []가 비어 있으면 처음 한 번만 실행)
import { useState, useEffect } from "react"

type ServerStatus = "checking" | "ok" | "down"
type HealthResponse = { status: string; service: string }

// 상태별 화면 문구 - 셋 중 하나라도 빠지면 TypeScript가 알려줌
const STATUS_LABEL: Record<ServerStatus, string> = {
  checking: "서버 상태 확인 중...",
  ok: "서버가 연결되었습니다.",
  down: "서버가 연결되지 않았습니다.",
}

function App() {
  const [serverStatus, setServerStatus] = useState<ServerStatus>("checking")

  useEffect(() => {
    async function checkServerHealth() {
      try {
        const res = await fetch("/api/health")

        // 백엔드가 꺼져 있어도 Vite가 502로 응답을 반환하기 때문에, 200번대가 아닌 경우는 모두 서버 다운으로 간주
        if (!res.ok) {
          setServerStatus("down")
          return
        }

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
      <h1>이음노트</h1>
      <p>{STATUS_LABEL[serverStatus]}</p>
    </main>
  )
}

export default App
