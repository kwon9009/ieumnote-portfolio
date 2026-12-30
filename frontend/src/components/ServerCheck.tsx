import { useState, useEffect } from "react"

import { TRIAL } from "../trial"

type ServerStatus = "checking" | "ok" | "down"
type HealthResponse = { status: string; service: string; env?: string } // dev | demo | prod (서버의 APP_ENV)

// 서버 상태 표시. 정상이면 아무것도 그리지 않는다
// notice를 주면 시연 서버에서 실제 학생 정보를 넣지 말라는 안내도 보여 준다(로그인 화면)
function ServerCheck({ notice = false }: { notice?: boolean }) {
  const [serverStatus, setServerStatus] = useState<ServerStatus>("checking")
  const [env, setEnv] = useState("")

  useEffect(() => {
    async function checkServerHealth() {
      try {
        const res = await fetch("/api/health")

        // 백엔드가 꺼져 있으면 Vite가 502로 응답한다
        if (!res.ok) {
          setServerStatus("down")
          return
        }

        const data: HealthResponse = await res.json()
        if (data.status === "ok") {
          setServerStatus("ok")
          setEnv(data.env ?? "")
        } else {
          setServerStatus("down")
        }
      } catch {
        // 응답이 없거나 본문이 JSON이 아닌 경우
        setServerStatus("down")
      }
    }
    checkServerHealth()
  }, [])

  if (serverStatus === "down") {
    return (
      <span className="server-status" data-status="down">
        서버에 연결되지 않았습니다
      </span>
    )
  }
  if (env === "demo") {
    return (
      <>
        <span className="server-status" data-status="demo">
          {TRIAL ? "체험판" : "베타 테스트"}
        </span>
        {notice && <p className="server-note">실제 학생 정보는 입력하지 마세요.</p>}
      </>
    )
  }
  return null // 확인 중이거나 정상
}

export default ServerCheck
