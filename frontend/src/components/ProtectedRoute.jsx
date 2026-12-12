import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export default function ProtectedRoute({
  children,
  requireRole,
  requireVerified = false,
  allowUnverifiedEmail = false,
}) {
  const { user, isAuthenticated, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="loading-screen">
        <div className="spinner"></div>
        <p>Loading secure session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to={`/login?redirect=${encodeURIComponent(location.pathname)}`} replace />;
  }

  if (requireRole && user.role !== requireRole) {
    if (user.role === 'doctor') {
      return <Navigate to={user.face_verified ? '/doctor' : '/doctor-face-verify'} replace />;
    }
    const roleHome = {
      patient: '/patient',
      receptionist: '/receptionist',
      claims_officer: '/claims',
      insurer_reviewer: '/insurer',
    }[user.role];
    if (roleHome) {
      return <Navigate to={roleHome} replace />;
    }
    // Wrong role
    return (
      <div className="page-container">
        <div className="alert-card alert-danger">
          <h3>Access Denied</h3>
          <p>This section is restricted to accounts with the <strong>{requireRole}</strong> role.</p>
        </div>
      </div>
    );
  }

  if (requireRole === 'doctor' && requireVerified && !user.is_verified) {
    return (
      <div className="page-container">
        <div className="alert-card alert-warning">
          <h3>Verification Required</h3>
          <p>
            Your doctor account is currently <strong>Pending Admin Verification</strong>.
          </p>
          <p>
            To protect patient privacy, full medical records are restricted until hospital
            administrators verify your medical license number.
          </p>
        </div>
      </div>
    );
  }

  if (requireRole === 'doctor' && requireVerified && !user.face_verified) {
    return <Navigate to={`/doctor-face-verify?redirect=${encodeURIComponent(location.pathname)}`} replace />;
  }

  if (
    !allowUnverifiedEmail &&
    (user.role === 'patient' || user.role === 'doctor') &&
    user.email_verification_required
  ) {
    return <Navigate to={`/verify-email?redirect=${encodeURIComponent(location.pathname)}`} replace />;
  }

  return children;
}
