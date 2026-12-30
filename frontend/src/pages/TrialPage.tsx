import { useEffect } from "react"
import { useNavigate } from "react-router"

import { enterTrial, wakeServer } from "../api"
import TrialDoor from "../components/TrialDoor"

// 체험판의 첫 화면 (trial.ts): 이메일과 비밀번호 대신 버튼 하나로 들어간다. 주소는 로그인 화면과 같다(/login)
function TrialPage() {
  const navigate = useNavigate()

  // 화면이 열리자마자 서버를 깨운다: 글을 읽는 동안 켜지므로 버튼을 누른 뒤 기다리는 시간이 짧아진다
  useEffect(() => { wakeServer() }, [])

  async function enter() {
    await enterTrial()
    navigate("/", { replace: true }) // 뒤로 가기로 이 화면에 돌아오지 않게
  }

  return (
    <main className="login-page">
      <h1 className="brand">이음노트</h1>
      <section className="login trial-intro">
        <h2>체험판</h2>
        <p>학교 상담사가 학생 상담과 심리검사를 기록하고 관리하는 웹 앱입니다.</p>
        <p className="muted">가상의 학교와 학생으로 채워 두었습니다. 입력한 내용은 다른 방문자에게 보이지 않고 하루가 지나면 처음으로 돌아가니 자유롭게 써 보세요. 실제 학생 정보는 입력하지 마세요.</p>
        <TrialDoor label="체험하기" enter={enter} />
      </section>
    </main>
  )
}

export default TrialPage
