import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router"
import "./index.css"
import App from "./App.tsx"
import ErrorBoundary, { AppTrouble } from "./components/ErrorBoundary.tsx"
import { TRIAL } from "./trial.ts"
import { carryVisitorData } from "./visitor.ts"

if (TRIAL) {
  carryVisitorData() // 체험판 빌드에만 들어간다(visitor.ts)
}

// 뒤로 가기로 bfcache의 화면이 되살아나면 새로 불러온다
// 그사이 로그아웃했거나 다른 상담사가 로그인했을 수 있다
window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    window.location.reload()
  }
})

// 되살아난 뒤 새로 불러올 때까지 이전 화면이 보이지 않도록 가려 둔다
window.addEventListener("pagehide", (event) => {
  if (event.persisted) {
    document.body.style.visibility = "hidden"
  }
})

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <ErrorBoundary fallback={<AppTrouble />}>
        <App />
      </ErrorBoundary>
    </BrowserRouter>
  </StrictMode>,
)
