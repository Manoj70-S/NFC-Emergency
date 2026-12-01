import React, { useState } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { apiRequest } from '../api/client';
import {
  Lock,
  Stethoscope,
  AlertCircle,
  ShieldAlert,
  ArrowRight,
  UserCheck,
  FileText,
  ShieldCheck,
  ExternalLink,
  Shield,
  Building2,
} from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

export default function DoctorLogin() {
  const { login } = useAuth();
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
      // Step 1: Check if this user is a doctor
      const docRes = await apiRequest('/doctor/login/', {
        method: 'POST',
        body: JSON.stringify({ doctor_id: username, password }),
      });
      const docData = await docRes.json();

      if (docRes.ok) {
        // Doctor account authenticated in Step 1! Store scoped token & single-use challenge nonce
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

        if (!docData.face_enrolled) {
          // Initial login: Ask doctor to set face authorization
          navigate('/doctor-face-enroll');
        } else {
          // When doctor enters again: Ask for face verification
          navigate('/doctor-face-verify');
        }
        return;
      }

      // Handle doctor-specific error states
      if (docRes.status === 403) {
        if (docData.detail && docData.detail.includes('locked')) {
          setError(docData.detail);
          setLoading(false);
          return;
        }
        if (docData.waiting_for_approval || (docData.detail && docData.detail.includes('verification'))) {
          setUnverifiedNotice(true);
          setLoading(false);
          return;
        }
      }
    } catch {
      // Non-doctor or network fallback
    }

    // Step 2: Non-doctor accounts (Patient, Receptionist, Claims Officer, Admin)
    try {
      const loggedUser = await login(username, password);

      if (loggedUser.role === 'doctor') {
        // STRICT SECURITY: Doctors cannot bypass face authentication!
        setError('Doctor accounts require Two-Step Face Biometric Authentication. Please sign in via the face verification flow.');
        setLoading(false);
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

      navigate(roleAllowedRedirect ? redirectPath : roleHome);
    } catch (err) {
      setError(err.message || 'Authentication failed. Please verify credentials.');
    } finally {
      setLoading(false);
    }
  };

  const fillQuickCredentials = (u, p) => {
    setUsername(u);
    setPassword(p);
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
                placeholder="e.g. doctor_verified or patient_ramesh"
                autoComplete="username"
              />

              <Input
                label="Password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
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

            {/* Predefined Quick Demo Accounts (2x2 grid) */}
            <div className="auth-card__quick-dev" style={{ marginTop: '16px', paddingTop: '16px', borderTop: '1px solid var(--color-border)' }}>
              <span className="auth-card__quick-title" style={{ display: 'block', marginBottom: '10px' }}>
                Quick Demo Accounts (Click to Autofill):
              </span>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
                  gap: '10px',
                }}
              >
                {[
                  {
                    label: 'Doctor (Dr. Chen)',
                    hint: 'Two-step face check',
                    u: 'doctor_verified',
                    p: 'Doctor123!',
                    icon: Stethoscope,
                    cls: 'text-success',
                  },
                  {
                    label: 'Patient Ramesh',
                    hint: 'NFC ID, bills & consent',
                    u: 'patient_ramesh',
                    p: 'Patient123!',
                    icon: UserCheck,
                    cls: 'text-primary',
                  },
                  {
                    label: 'Receptionist Riya',
                    hint: 'Beds & billing queue',
                    u: 'receptionist_riya',
                    p: 'Reception123!',
                    icon: Building2,
                    cls: 'text-primary',
                  },
                  {
                    label: 'Insurance Reviewer',
                    hint: 'NIM AI & claim review',
                    u: 'insurer_demo',
                    p: 'InsurerDemo123!',
                    icon: ShieldCheck,
                    cls: 'text-warning',
                  },
                ].map((acc) => {
                  const Icon = acc.icon;
                  return (
                    <button
                      key={acc.u}
                      type="button"
                      className="ui-btn ui-btn--outline ui-btn--sm"
                      style={{
                        justifyContent: 'flex-start',
                        textAlign: 'left',
                        padding: '10px 12px',
                        height: 'auto',
                        width: '100%',
                      }}
                      onClick={() => fillQuickCredentials(acc.u, acc.p)}
                    >
                      <Icon size={16} className={acc.cls} aria-hidden="true" />
                      <div style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.25 }}>
                        <span style={{ fontWeight: 600 }}>{acc.label}</span>
                        <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', fontWeight: 400 }}>
                          {acc.hint}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
