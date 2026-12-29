import { Link, Route, Routes } from "react-router"

import AppLayout from "./components/AppLayout"
import ErrorBoundary from "./components/ErrorBoundary"
import RequireLogin from "./components/RequireLogin"
import TestModeGuard from "./components/TestModeGuard"
import { usePageTitle } from "./pageTitle"
import AssessStartPage from "./pages/AssessStartPage"
import DrawingFormPage from "./pages/DrawingFormPage"
import ExternalResultsPage from "./pages/ExternalResultsPage"
import AssessmentEditPage from "./pages/AssessmentEditPage"
import AssessmentsPage from "./pages/AssessmentsPage"
import AssessTakePage, { TakeTrouble } from "./pages/AssessTakePage"
import CasePage from "./pages/CasePage"
import ClassSessionPage from "./pages/ClassSessionPage"
import ExportsPage from "./pages/ExportsPage"
import ClassStartPage from "./pages/ClassStartPage"
import DashboardPage from "./pages/DashboardPage"
import GoPage from "./pages/GoPage"
import LoginPage from "./pages/LoginPage"
import PaperEntryPage from "./pages/PaperEntryPage"
import PlannedPage from "./pages/PlannedPage"
import RunCodePage from "./pages/RunCodePage"
import RunResultPage from "./pages/RunResultPage"
import StudentPage from "./pages/StudentPage"
import StudentsPage from "./pages/StudentsPage"
import StudentRegisterPage from "./pages/StudentRegisterPage"
import TranscriptPage from "./pages/TranscriptPage"
import SchedulePage from "./pages/SchedulePage"
import SettingsPage from "./pages/SettingsPage"
import RestorePage from "./pages/RestorePage"
import SetupPage from "./pages/SetupPage"
import TrialPage from "./pages/TrialPage"
import { TRIAL } from "./trial"

// 주소 ↔ 화면 표. 로그인 화면은 누구나, 나머지는 문지기(RequireLogin)를 지나야 들어간다
function App() {
  usePageTitle() // 주소가 바뀌면 브라우저 탭의 제목을 그 화면의 이름으로 바꾼다 (F23-f)
  return (
    <Routes>
      <Route path="/login" element={TRIAL ? <TrialPage /> : <LoginPage />} />  {/* 체험판은 비밀번호 없이 버튼 하나로 (trial.ts) */}
      <Route path="/setup" element={<SetupPage />} />
      <Route path="/restore" element={<RestorePage />} />  {/* 백업 파일에서 복원 (F16-c): 설치 직후 첫 등록 대신 */}  {/* 첫 등록 (F16): 상담사가 하나도 없을 때만 — 로그인 화면이 보낸다 */}
      {/* 학생 기기의 입구와 검사 화면 (F6): 로그인 없이 — 코드로 받은 실시 토큰만 쓴다 */}
      {/* 학생이 보는 화면은 그리다 오류가 나면 화면째로 학생용 안내를 보인다 (F23-j). 전에는 화면이 통째로 비었다 */}
      <Route path="/go" element={<ErrorBoundary fallback={<TakeTrouble device />}><GoPage /></ErrorBoundary>} />
      <Route path="/take" element={<ErrorBoundary fallback={<TakeTrouble device />}><AssessTakePage device /></ErrorBoundary>} />

      {/* path 없는 Route: 주소를 차지하지 않고, 안쪽 화면들을 바깥에서 감싸기만 한다 */}
      <Route element={<RequireLogin />}>
        {/* 이 탭이 검사 중이면 문지기(TestModeGuard)가 그 검사 화면 말고는 열지 않는다 — 상담사 화면도, 다른 실시의 검사 화면도 */}
        <Route element={<TestModeGuard />}>
          {/* 학생 검사 화면(⑦): 상담사 틀(AppLayout) 밖에 둔다 — 머리말의 메뉴 · 이름 · 로그아웃이 보이지 않는다 */}
          <Route path="/runs/:runId/take" element={<ErrorBoundary fallback={<TakeTrouble />}><AssessTakePage /></ErrorBoundary>} />
          <Route element={<AppLayout />}>
            <Route path="/" element={<DashboardPage />} />  {/* 홈 = 대시보드 (P4 4-1): 로그인하면 오늘 먼저 볼 것 */}
            <Route path="/schedule" element={<SchedulePage />} />  {/* 월간 일정 (4-11) */}
            <Route path="/students" element={<StudentsPage />} />
            <Route path="/students/new" element={<StudentRegisterPage />} />  {/* 학생 등록 (4-9-c) — :studentId 보다 먼저 */}
            <Route path="/students/:studentId" element={<StudentPage />} />
            <Route path="/cases/:caseId" element={<CasePage />} />
            <Route path="/assess" element={<AssessStartPage />} />
            <Route path="/assess/class" element={<ClassStartPage />} />  {/* 학급 검사: 학급 실시를 여는 화면 (F7) */}
            <Route path="/external" element={<ExternalResultsPage />} />  {/* 외부 검사 결과 (F25-g): 메뉴에서 열어 학생을 찾아 적는다 */}
            <Route path="/forms/drawing/:kind" element={<DrawingFormPage />} />  {/* 그림검사 기록지 인쇄 (F18-c) — 외부 검사 결과 기록의 링크 */}
            <Route path="/class/:sessionId" element={<ClassSessionPage />} />  {/* 학급 실시 진행 현황 (F7) */}
            <Route path="/runs/:runId" element={<RunResultPage />} />
            <Route path="/runs/:runId/code" element={<RunCodePage />} />  {/* 다른 기기에서 실시: 코드 화면 (F6) */}
            <Route path="/runs/:runId/paper" element={<PaperEntryPage />} />
            <Route path="/notes/:noteId/transcript" element={<TranscriptPage />} />  {/* 축어록 (F12) — 케이스 화면 일지 줄의 링크 */}
            <Route path="/exports" element={<ExportsPage />} />  {/* 서류 (F9-b, F25-w): 왼쪽 메뉴의 서류 묶음이 연다. 고른 서류는 주소의 ?tab= 에 있다 */}
            <Route path="/settings" element={<SettingsPage scope="school" />} />  {/* 설정 (F14-a, F22-e): 학교 전체의 설정. 왼쪽 메뉴 */}
            <Route path="/me" element={<SettingsPage scope="me" />} />  {/* 내 정보 (F22-e): 내 나이스 값, 비밀번호, 잠금 PIN. 이름 버튼의 창에서 연다 */}
            <Route path="/assessments" element={<AssessmentsPage />} />  {/* 검사 관리 (F11) — '관리' 창의 링크 */}
            <Route path="/assessments/new" element={<AssessmentEditPage />} />  {/* 검사 등록기: 새 검사 — :assessmentId 보다 먼저 */}
            <Route path="/assessments/:assessmentId" element={<AssessmentEditPage />} />
            <Route path="/planned" element={<PlannedPage />} />  {/* 준비 중인 기능 (F1, 결정 27) — 메뉴가 아니라 머리말 이름 옆 링크 */}
            <Route path="*" element={<p>없는 주소입니다. <Link to="/">← 홈으로</Link></p>} />
          </Route>
        </Route>
      </Route>
    </Routes>
  )
}

export default App
