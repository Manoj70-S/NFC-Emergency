import React, { useState } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { apiRequest, getDeviceId, getDeviceName } from '../api/client';
import {
  Lock,
  AlertCircle,
  ShieldAlert,
  ArrowRight,
  FileText,
  ExternalLink,
  Shield,
} from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

export default function DoctorLogin() {
  const { login, loginWithSession } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const queryParams = new URLSearchParams(location.search);
  const redirectPath = queryParams.get('redirect') || null;

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [unverifiedNotice, setUnverifiedNotice] = useState(false);

  const navigateDoctorStep1 = (docData) => {
    sessionStorage.setItem('face_pending_token', docData.pending_token);
    sessionStorage.setItem('face_doctor_name', `${docData.first_name} ${docData.last_name}`);
    if (docData.challenge_nonce) {
      sessionStorage.setItem('face_challenge_nonce', docData.challenge_nonce);
    }
    if (docData.challenge_type || docData.challenge) {
      sessionStorage.setItem('face_challenge', docData.challenge_type || docData.challenge);
    }
    if (docData.challenge_prompt) {
      sessionStorage.setItem('face_challenge_prompt', docData.challenge_prompt);
    }
    if (redirectPath) {
      sessionStorage.setItem('doctor_redirect_after_login', redirectPath);
    }
    navigate(docData.face_enrolled ? '/doctor-face-verify' : '/doctor-face-enroll');
  };

  const navigateForRole = (loggedUser) => {
    if (loggedUser.role === 'doctor') {
      setError('Doctor accounts require Two-Step Face Biometric Authentication. Please sign in via the face verification flow.');
      return;
    }
    const roleHome = {
      patient: '/patient',
      receptionist: '/receptionist',
      claims_officer: '/claims',
      insurer_reviewer: '/insurer',
      doctor: '/doctor',
    }[loggedUser.role] || '/';

    const roleAllowedRedirect =
      redirectPath &&
      ((loggedUser.role === 'patient' && redirectPath.startsWith('/patient')) ||
        (loggedUser.role === 'receptionist' && redirectPath.startsWith('/receptionist')) ||
        (loggedUser.role === 'claims_officer' && redirectPath.startsWith('/claims')) ||
        (loggedUser.role === 'insurer_reviewer' && redirectPath.startsWith('/insurer')) ||
        (loggedUser.role === 'doctor' && (redirectPath.startsWith('/doctor') || redirectPath.startsWith('/records'))) ||
        redirectPath.startsWith('/t/'));

    if (loggedUser.email_verification_required) {
      navigate(
        redirectPath
          ? `/verify-email?redirect=${encodeURIComponent(redirectPath)}`
          : '/verify-email'
      );
      return;
    }

    navigate(roleAllowedRedirect ? redirectPath : roleHome);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setUnverifiedNotice(false);
    setLoading(true);

    try {
      let res = await apiRequest('/auth/portal-login/', {
        method: 'POST',
        body: JSON.stringify({
          username,
          password,
          device_id: getDeviceId(),
          device_name: getDeviceName(),
        }),
      });

      // Fallback if frontend deploys ahead of backend /auth/portal-login/ rollout (HTTP 404)
      if (res.status === 404) {
        const docRes = await apiRequest('/doctor/login/', {
          method: 'POST',
          body: JSON.stringify({ doctor_id: username, password }),
        });
        const docData = await docRes.json().catch(() => ({}));
        if (docRes.ok) {
          navigateDoctorStep1(docData);
          return;
        }
        if (docRes.status === 403) {
          if (docData.detail && docData.detail.includes('locked')) {
            setError(docData.detail);
            return;
          }
          if (docData.waiting_for_approval || (docData.detail && docData.detail.includes('verification'))) {
            setUnverifiedNotice(true);
            return;
          }
        }
        const loggedUser = await login(username, password);
        navigateForRole(loggedUser);
        return;
      }

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 403 && (data.waiting_for_approval || (data.detail && data.detail.includes('verification')))) {
          setUnverifiedNotice(true);
        } else {
          setError(data.detail || 'Authentication failed. Please verify credentials.');
        }
        return;
      }

      if (data.auth_flow === 'doctor_step1') {
        navigateDoctorStep1(data);
        return;
      }

      navigateForRole(loginWithSession(data));
    } catch (err) {
      setError(err.message || 'Network error while signing in. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-page" role="main">
      <div className="auth-page__container" style={{ maxWidth: '680px', width: '100%' }}>
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <Lock size={26} aria-hidden="true" />
            </div>
            <CardTitle as="h1" className="auth-card__title">
              Sign In to HealthTag Portal
            </CardTitle>
            <CardSubtitle className="auth-card__subtitle">
              {redirectPath && redirectPath.includes('/records/')
                ? 'Doctor credentials and face verification required to view full clinical history.'
                : 'Sign in as Patient, Doctor, Receptionist, or Insurer Reviewer.'}
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            {error && (
              <Alert variant="danger" onClose={() => setError(null)} className="auth-card__alert">
                {error}
              </Alert>
            )}

            {unverifiedNotice && (
              <Alert
                variant="warning"
                title="Waiting for Admin Approval"
                icon={ShieldAlert}
                className="auth-card__alert"
              >
                Your doctor account and medical licence are waiting for administrator approval. Full clinical histories remain locked until both account approval and licence verification are marked complete.
              </Alert>
            )}

            <form onSubmit={handleSubmit} className="auth-card__form">
              <Input
                label="Username"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
              />

              <Input
                label="Password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />

              <Button
                type="submit"
                variant="primary"
                size="lg"
                fullWidth
                loading={loading}
                icon={ArrowRight}
                iconPosition="right"
              >
                Sign In
              </Button>
            </form>

            <div style={{ marginTop: '12px', textAlign: 'right' }}>
              <Link to="/forgot-password" className="auth-card__link" style={{ fontSize: '13px' }}>
                Forgot password? Reset via Email OTP
              </Link>
            </div>

            <div className="auth-card__footer">
              <span>New patient or medical practitioner? </span>
              <Link to="/register" className="auth-card__link">
                Create an account
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
