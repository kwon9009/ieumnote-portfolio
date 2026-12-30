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

function App() {
  usePageTitle()
  return (
    <Routes>
      <Route path="/login" element={TRIAL ? <TrialPage /> : <LoginPage />} />
      {/* 상담사가 한 명도 없을 때 로그인 화면에서 보낸다 */}
      <Route path="/setup" element={<SetupPage />} />
      <Route path="/restore" element={<RestorePage />} />
      {/* 학생 기기. 로그인 대신 실시 토큰을 쓰고, 오류가 나면 학생용 안내를 보여 준다 */}
      <Route
        path="/go"
        element={
          <ErrorBoundary fallback={<TakeTrouble device />}>
            <GoPage />
          </ErrorBoundary>
        }
      />
      <Route
        path="/take"
        element={
          <ErrorBoundary fallback={<TakeTrouble device />}>
            <AssessTakePage device />
          </ErrorBoundary>
        }
      />
      <Route element={<RequireLogin />}>
        {/* 검사 모드인 탭에서는 실시 중인 검사 화면만 연다 */}
        <Route element={<TestModeGuard />}>
          {/* 상담사 메뉴가 보이지 않도록 AppLayout 밖에 둔다 */}
          <Route
            path="/runs/:runId/take"
            element={
              <ErrorBoundary fallback={<TakeTrouble />}>
                <AssessTakePage />
              </ErrorBoundary>
            }
          />
          <Route element={<AppLayout />}>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/schedule" element={<SchedulePage />} />
            <Route path="/students" element={<StudentsPage />} />
            <Route path="/students/new" element={<StudentRegisterPage />} />
            <Route path="/students/:studentId" element={<StudentPage />} />
            <Route path="/cases/:caseId" element={<CasePage />} />
            <Route path="/assess" element={<AssessStartPage />} />
            <Route path="/assess/class" element={<ClassStartPage />} />
            <Route path="/external" element={<ExternalResultsPage />} />
            <Route path="/forms/drawing/:kind" element={<DrawingFormPage />} />
            <Route path="/class/:sessionId" element={<ClassSessionPage />} />
            <Route path="/runs/:runId" element={<RunResultPage />} />
            <Route path="/runs/:runId/code" element={<RunCodePage />} />
            <Route path="/runs/:runId/paper" element={<PaperEntryPage />} />
            <Route path="/notes/:noteId/transcript" element={<TranscriptPage />} />
            <Route path="/exports" element={<ExportsPage />} />
            <Route path="/settings" element={<SettingsPage scope="school" />} />
            <Route path="/me" element={<SettingsPage scope="me" />} />
            <Route path="/assessments" element={<AssessmentsPage />} />
            <Route path="/assessments/new" element={<AssessmentEditPage />} />
            <Route path="/assessments/:assessmentId" element={<AssessmentEditPage />} />
            <Route path="/planned" element={<PlannedPage />} />
            <Route
              path="*"
              element={
                <p>
                  없는 주소입니다. <Link to="/">← 홈으로</Link>
                </p>
              }
            />
          </Route>
        </Route>
      </Route>
    </Routes>
  )
}

export default App
