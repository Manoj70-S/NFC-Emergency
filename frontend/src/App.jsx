import React, { Suspense, lazy, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { warmBackend } from './api/client';
import Navbar from './components/Navbar';
import ProtectedRoute from './components/ProtectedRoute';

import HomePage from './pages/HomePage';
import PublicTagPage from './pages/PublicTagPage';
import DoctorLogin from './pages/DoctorLogin';

const RegisterPage = lazy(() => import('./pages/RegisterPage'));
const ForgotPasswordPage = lazy(() => import('./pages/ForgotPasswordPage'));
const VerifyEmailPage = lazy(() => import('./pages/VerifyEmailPage'));
const DoctorRecordView = lazy(() => import('./pages/DoctorRecordView'));
const PatientDashboard = lazy(() => import('./pages/PatientDashboard'));
const AccessLogPage = lazy(() => import('./pages/AccessLogPage'));
const ReceptionistDashboard = lazy(() => import('./pages/ReceptionistDashboard'));
const ClaimsDashboard = lazy(() => import('./pages/ClaimsDashboard'));
const InsurerDashboard = lazy(() => import('./pages/InsurerDashboard'));
const DoctorPasswordLogin = lazy(() => import('./pages/DoctorPasswordLogin'));
const DoctorDashboard = lazy(() => import('./pages/DoctorDashboard'));
const FaceVerify = lazy(() => import('./pages/FaceVerify'));
const FaceEnroll = lazy(() => import('./pages/FaceEnroll'));

export default function App() {
  useEffect(() => {
    warmBackend();
  }, []);

  return (
    <AuthProvider>
      <Router>
        <div className="app-layout">
          <Navbar />
          <main className="main-content">
            <Suspense fallback={<div style={{ padding: '32px', textAlign: 'center', color: 'var(--color-text-muted)' }}>Loading...</div>}>
            <Routes>
              {/* Home & General */}
              <Route path="/" element={<HomePage />} />
              <Route path="/login" element={<DoctorLogin />} />
              <Route path="/doctor-login" element={<DoctorPasswordLogin />} />
              <Route path="/doctor-face-verify" element={<FaceVerify />} />
              <Route path="/doctor-face-enroll" element={<FaceEnroll />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/forgot-password" element={<ForgotPasswordPage />} />
              <Route
                path="/verify-email"
                element={
                  <ProtectedRoute allowUnverifiedEmail={true}>
                    <VerifyEmailPage />
                  </ProtectedRoute>
                }
              />

              {/* Public NFC Tag Endpoint (mobile-first, open to all) */}
              <Route path="/t/:token" element={<PublicTagPage />} />

              {/* Doctor-Only Full Clinical Record (requires verified doctor) */}
              <Route
                path="/doctor"
                element={
                  <ProtectedRoute requireRole="doctor" requireVerified={true}>
                    <DoctorDashboard />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/doctor/patients/:token"
                element={
                  <ProtectedRoute requireRole="doctor" requireVerified={true}>
                    <DoctorDashboard />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/records/:token"
                element={
                  <ProtectedRoute requireRole="doctor" requireVerified={true}>
                    <DoctorRecordView />
                  </ProtectedRoute>
                }
              />

              {/* Patient Self-Service Dashboard */}
              <Route
                path="/patient"
                element={
                  <ProtectedRoute requireRole="patient">
                    <PatientDashboard />
                  </ProtectedRoute>
                }
              />

              {/* Patient Audit Access Log */}
              <Route
                path="/patient/access-log"
                element={
                  <ProtectedRoute requireRole="patient">
                    <AccessLogPage />
                  </ProtectedRoute>
                }
              />

              {/* Hospital Reception & Billing Desk */}
              <Route
                path="/receptionist"
                element={
                  <ProtectedRoute requireRole="receptionist">
                    <ReceptionistDashboard />
                  </ProtectedRoute>
                }
              />

              {/* Insurance Claims Adjudication Portal */}
              <Route
                path="/claims"
                element={
                  <ProtectedRoute requireRole="claims_officer">
                    <ClaimsDashboard />
                  </ProtectedRoute>
                }
              />

              {/* Simulated Insurer Demo Review (demo-only role: insurer_reviewer) */}
              <Route
                path="/insurer"
                element={
                  <ProtectedRoute requireRole="insurer_reviewer">
                    <InsurerDashboard />
                  </ProtectedRoute>
                }
              />

              {/* Catch-all */}
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
            </Suspense>
          </main>
        </div>
      </Router>
    </AuthProvider>
  );
}
