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
  const { loginWithSession } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const queryParams = new URLSearchParams(location.search);
  const redirectPath = queryParams.get('redirect') || null;

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [unverifiedNotice, setUnverifiedNotice] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setUnverifiedNotice(false);
    setLoading(true);

    try {
      const res = await apiRequest('/auth/portal-login/', {
        method: 'POST',
        body: JSON.stringify({
          username,
          password,
          device_id: getDeviceId(),
          device_name: getDeviceName(),
        }),
      });
      const data = await res.json().catch(() => ({}));

      if (!res.ok) {
        if (res.status === 403 && (data.waiting_for_approval || (data.detail && data.detail.includes('verification')))) {
          setUnverifiedNotice(true);
        } else {
          setError(data.detail || 'Authentication failed. Please verify credentials.');
        }
        setLoading(false);
        return;
      }

      if (data.auth_flow === 'doctor_step1') {
        sessionStorage.setItem('face_pending_token', data.pending_token);
        sessionStorage.setItem('face_doctor_name', `${data.first_name} ${data.last_name}`);
        if (data.challenge_nonce) {
          sessionStorage.setItem('face_challenge_nonce', data.challenge_nonce);
        }
        if (data.challenge_type || data.challenge) {
          sessionStorage.setItem('face_challenge', data.challenge_type || data.challenge);
        }
        if (data.challenge_prompt) {
          sessionStorage.setItem('face_challenge_prompt', data.challenge_prompt);
        }
        if (redirectPath) {
          sessionStorage.setItem('doctor_redirect_after_login', redirectPath);
        }

        navigate(data.face_enrolled ? '/doctor-face-verify' : '/doctor-face-enroll');
        return;
      }

      const loggedUser = loginWithSession(data);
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

      navigate(roleAllowedRedirect ? redirectPath : roleHome);
    } catch {
      setError('Network error while signing in. Please try again.');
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
