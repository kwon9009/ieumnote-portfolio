import { Navigate, Route, Routes } from "react-router"

import AppLayout from "./components/AppLayout"
import RequireLogin from "./components/RequireLogin"
import AssessStartPage from "./pages/AssessStartPage"
import CasePage from "./pages/CasePage"
import LoginPage from "./pages/LoginPage"
import StudentsPage from "./pages/StudentsPage"

// 주소 ↔ 화면 표. 로그인 화면은 누구나, 나머지는 문지기(RequireLogin)를 지나야 들어간다
function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      {/* path 없는 Route: 주소를 차지하지 않고, 안쪽 화면들을 바깥에서 감싸기만 한다 */}
      <Route element={<RequireLogin />}>
        <Route element={<AppLayout />}>
          <Route path="/" element={<Navigate to="/students" replace />} />
          <Route path="/students" element={<StudentsPage />} />
          <Route path="/cases/:caseId" element={<CasePage />} />
          <Route path="/cases/:caseId/assess" element={<AssessStartPage />} />
          <Route path="*" element={<p>없는 주소입니다.</p>} />
        </Route>
      </Route>
    </Routes>
  )
}

export default App
