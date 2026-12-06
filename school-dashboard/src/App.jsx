// src/App.jsx
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import { AuthProvider, useAuth } from './lib/auth'
import AppLayout from './components/layout/AppLayout'
import StagingBanner from './components/StagingBanner'
import { allowedNav, homeRoute } from './lib/permissions'

import Login           from './pages/Login'
import Dashboard       from './pages/Dashboard'
import Students        from './pages/Students'
import Invoices        from './pages/Invoices'
import Subscriptions   from './pages/Subscriptions'
import Payments        from './pages/Payments'
import Debtors         from './pages/Debtors'
import Approvals       from './pages/Approvals'
import Users           from './pages/Users'
import PayPage         from './pages/PayPage'
import Setup           from './pages/Setup'
import FeeStructure    from './pages/FeeStructure'
import Promote         from './pages/Promote'
import DailyCollection from './pages/DailyCollection'
import Reports         from './pages/Reports'
import Settings        from './pages/Settings'
import Terms           from './pages/Terms'
import Privacy         from './pages/Privacy'
import ChangePassword  from './pages/ChangePassword'
import ForgotPassword  from './pages/ForgotPassword'
import ResetPassword   from './pages/ResetPassword'
import Modules         from './pages/Modules'
import ReportCardErrorBoundary from './components/ReportCardErrorBoundary'
import ReportCardsSetup from './pages/ReportCardsSetup'
import ScoreEntry       from './pages/ScoreEntry'
import ReportSettings   from './pages/ReportSettings'
import GradeScale       from './pages/GradeScale'
import ReportRemarks    from './pages/ReportRemarks'
import ClassResults     from './pages/ClassResults'
import PublicReportCard from './pages/PublicReportCard'

// Requires login. Redirects to the role's home if not allowed.
function Protected({ children }) {
  const { user, loading, mustChangePassword } = useAuth()
  if (loading) return null
  if (!user) return <Navigate to="/login" replace />
  if (mustChangePassword) return <Navigate to="/change-password" replace />
  return <AppLayout>{children}</AppLayout>
}

// Requires login + nav permission for routeId.
// If the role doesn't have access, redirects to their home route.
function RoleGuard({ routeId, children }) {
  const { user, loading, mustChangePassword } = useAuth()
  if (loading) return null
  if (!user) return <Navigate to="/login" replace />
  if (mustChangePassword) return <Navigate to="/change-password" replace />
  if (!allowedNav(user.role).includes(routeId)) {
    return <Navigate to={homeRoute(user.role)} replace />
  }
  return <AppLayout>{children}</AppLayout>
}

// Requires login but does not enforce role or layout.
function AuthOnly({ children }) {
  const { user, loading } = useAuth()
  if (loading) return null
  if (!user) return <Navigate to="/login" replace />
  return children
}

// Used for the root / and * fallback — sends each role to their correct home.
function HomeRedirect() {
  const { user, loading, mustChangePassword } = useAuth()
  if (loading) return null
  if (!user) return <Navigate to="/login" replace />
  if (mustChangePassword) return <Navigate to="/change-password" replace />
  return <Navigate to={homeRoute(user.role)} replace />
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <StagingBanner />
        <Routes>
          {/* Public */}
          <Route path="/login"               element={<Login />} />
          <Route path="/forgot-password"     element={<ForgotPassword />} />
          <Route path="/reset-password"      element={<ResetPassword />} />
          <Route path="/pay/:token"          element={<PayPage />} />
          <Route path="/pay/:token/callback" element={<PayPage />} />
          <Route path="/report/:token" element={<PublicReportCard />} />
          <Route path="/terms"               element={<Terms />} />
          <Route path="/privacy"             element={<Privacy />} />
          <Route path="/change-password"     element={<AuthOnly><ChangePassword /></AuthOnly>} />

          {/* Dashboard — guarded: teachers get redirected to /students */}
          <Route path="/dashboard" element={
            <RoleGuard routeId="dashboard"><Dashboard /></RoleGuard>
          } />

          {/* Role-guarded routes */}
          <Route path="/students"        element={<RoleGuard routeId="students"><Students /></RoleGuard>} />
          <Route path="/invoices"        element={<RoleGuard routeId="invoices"><Invoices /></RoleGuard>} />
          <Route path="/subscriptions"  element={<RoleGuard routeId="subscriptions"><Subscriptions /></RoleGuard>} />
          <Route path="/payments"        element={<RoleGuard routeId="payments"><Payments /></RoleGuard>} />
          <Route path="/debtors"         element={<RoleGuard routeId="debtors"><Debtors /></RoleGuard>} />
          <Route path="/approvals"       element={<RoleGuard routeId="approvals"><Approvals /></RoleGuard>} />
          <Route path="/users"           element={<RoleGuard routeId="users"><Users /></RoleGuard>} />
          <Route path="/setup"           element={<RoleGuard routeId="setup"><Setup /></RoleGuard>} />
          <Route path="/fee-structure"   element={<RoleGuard routeId="fee-structure"><FeeStructure /></RoleGuard>} />
          <Route path="/promote"         element={<RoleGuard routeId="promote"><Promote /></RoleGuard>} />
          <Route path="/settings"        element={<RoleGuard routeId="settings"><Settings /></RoleGuard>} />
          <Route path="/daily-collection"element={<RoleGuard routeId="daily-collection"><DailyCollection /></RoleGuard>} />
          <Route path="/reports"         element={<RoleGuard routeId="reports"><Reports /></RoleGuard>} />
          <Route path="/modules"         element={<RoleGuard routeId="modules"><Modules /></RoleGuard>} />
          <Route path="/report-cards/setup" element={<ReportCardErrorBoundary><RoleGuard routeId="report-cards-setup"><ReportCardsSetup /></RoleGuard></ReportCardErrorBoundary>} />
          <Route path="/report-cards/scores" element={<ReportCardErrorBoundary><RoleGuard routeId="score-entry"><ScoreEntry /></RoleGuard></ReportCardErrorBoundary>} />
          <Route path="/report-cards/settings" element={<ReportCardErrorBoundary><RoleGuard routeId="report-card-settings"><ReportSettings /></RoleGuard></ReportCardErrorBoundary>} />
          <Route path="/report-cards/grades" element={<ReportCardErrorBoundary><RoleGuard routeId="grade-scale"><GradeScale /></RoleGuard></ReportCardErrorBoundary>} />
          <Route path="/report-cards/remarks" element={<ReportCardErrorBoundary><RoleGuard routeId="report-remarks"><ReportRemarks /></RoleGuard></ReportCardErrorBoundary>} />
          <Route path="/report-cards/results" element={<ReportCardErrorBoundary><RoleGuard routeId="class-results"><ClassResults /></RoleGuard></ReportCardErrorBoundary>} />

          {/* Default — each role goes to their correct home */}
          <Route path="/"  element={<HomeRedirect />} />
          <Route path="*"  element={<HomeRedirect />} />
        </Routes>
      </BrowserRouter>

      <Toaster
        position="top-right"
        toastOptions={{
          style: {
            background: '#1a2a4a', color: '#f0f4f8',
            border: '1px solid rgba(255,255,255,0.08)',
            fontFamily: "'DM Sans', sans-serif", fontSize: '14px',
          },
          success: { iconTheme: { primary: '#22c55e', secondary: '#0d1526' } },
          error:   { iconTheme: { primary: '#ef4444', secondary: '#0d1526' } },
        }}
      />
    </AuthProvider>
  )
}
