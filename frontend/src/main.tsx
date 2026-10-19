import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import './index.css'
import App from './App.tsx'

// 뒤로 가기로 '얼려 둔 페이지'(bfcache)가 되살아나면 새로 불러온다.
// 그사이 로그아웃했거나 다른 선생님이 로그인했을 수 있어서, 옛 화면을 그대로 보여 주면 안 된다
window.addEventListener('pageshow', (event) => {  // pageshow: bfcache에서 살아나거나, 새로고침했을 때 발생 / 대상요소.addEventListener('이벤트종류', 실행할함수)
  if (event.persisted) {
    window.location.reload()
  }
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* 주소창을 지켜보다가, 주소가 바뀌면 그에 맞는 화면을 다시 그리게 하는 장치 */}
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
