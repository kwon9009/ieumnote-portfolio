import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* 주소창을 지켜보다가, 주소가 바뀌면 그에 맞는 화면을 다시 그리게 하는 장치 */}
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
