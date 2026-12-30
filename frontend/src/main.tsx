import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import './index.css'
import App from './App.tsx'
import ErrorBoundary, { AppTrouble } from './components/ErrorBoundary.tsx'
import { TRIAL } from './trial.ts'
import { carryVisitorData } from './visitor.ts'

if (TRIAL) {
  carryVisitorData()  // 체험판의 서버는 여러 대라, 방문자의 자료를 브라우저가 들고 다닌다. 다른 판의 빌드에는 이 코드가 들어가지 않는다
}

// 뒤로 가기로 '얼려 둔 페이지'(bfcache)가 되살아나면 새로 불러온다.
// 그사이 로그아웃했거나 다른 선생님이 로그인했을 수 있어서, 옛 화면을 그대로 보여 주면 안 된다
window.addEventListener('pageshow', (event) => {  // pageshow: bfcache에서 살아나거나, 새로고침했을 때 발생 / 대상요소.addEventListener('이벤트종류', 실행할함수)
  if (event.persisted) {
    window.location.reload()
  }
})

// 얼려 두는 순간(pagehide)에 화면을 가려 둔다 — 되살아난 뒤 위에서 새로 불러오기 전까지, 옛 화면이 잠깐이라도 보이지 않게
// (예: 검사 중인 탭에서 뒤로 가기로 예전 상담사 화면까지 갔을 때, 로그아웃한 뒤 뒤로 가기를 눌렀을 때)
window.addEventListener('pagehide', (event) => {  // pagehide: 다른 페이지로 떠날 때 발생. persisted = 얼려 둘 수도 있음
  if (event.persisted) {
    document.body.style.visibility = 'hidden'
  }
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* 주소창을 지켜보다가, 주소가 바뀌면 그에 맞는 화면을 다시 그리게 하는 장치 */}
    <BrowserRouter>
      {/* 맨 바깥의 오류 경계 (F23-j): 로그인 화면이나 틀 자체를 그리지 못할 때의 마지막 안내. 화면마다의 경계는 App과 AppLayout에 있다 */}
      <ErrorBoundary fallback={<AppTrouble />}>
        <App />
      </ErrorBoundary>
    </BrowserRouter>
  </StrictMode>,
)
