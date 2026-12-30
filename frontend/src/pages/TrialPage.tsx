import { useEffect } from "react"
import { useNavigate } from "react-router"

import { enterTrial, wakeServer } from "../api"
import TrialDoor from "../components/TrialDoor"

// 체험판의 로그인 화면(/login). 이메일과 비밀번호 대신 버튼으로 들어간다
function TrialPage() {
  const navigate = useNavigate()

  // 글을 읽는 동안 서버가 켜지도록 미리 요청한다
  useEffect(() => {
    wakeServer()
  }, [])

  async function enter() {
    await enterTrial()
    navigate("/", { replace: true })
  }

  return (
    <main className="login-page">
      <h1 className="brand">이음노트</h1>
      <section className="login trial-intro">
        <h2>체험판</h2>
        <p>학교 상담사가 학생 상담과 심리검사를 기록하고 관리하는 웹 앱입니다.</p>
        <p className="muted">
          가상의 학교와 학생으로 채워 두었습니다. 입력한 내용은 다른 방문자에게 보이지 않고 하루가
          지나면 처음으로 돌아가니 자유롭게 써 보세요. 실제 학생 정보는 입력하지 마세요.
        </p>
        <TrialDoor label="체험하기" enter={enter} />
      </section>
    </main>
  )
}

export default TrialPage
