import { Navigate, Route, Routes } from "react-router"

import ServerCheck from "./components/ServerCheck"
import CasePage from "./pages/CasePage"
import LoginPage from "./pages/LoginPage"
import StudentsPage from "./pages/StudentsPage"

// 화면의 뼈대: 위쪽 머리말은 늘 그대로, 아래 내용은 주소에 따라 바뀐다
function App() {
  return (
    <>
      <header className="app-header">
        <span className="brand">이음노트</span>
        <ServerCheck />
      </header>

      <main className="app-main">
        {/* 주소 ↔ 화면 표. 지금 주소와 맞는 줄의 화면을 그린다 */}
        <Routes>
          <Route path="/" element={<Navigate to="/students" replace />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/students" element={<StudentsPage />} />
          <Route path="/cases/:caseId" element={<CasePage />} />
          <Route path="*" element={<p>없는 주소입니다.</p>} />
        </Routes>
      </main>
    </>
  )
}

export default App
