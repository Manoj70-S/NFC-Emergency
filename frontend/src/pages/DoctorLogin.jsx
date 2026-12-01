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
      <div className="auth-page__container">
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <Lock size={26} aria-hidden="true" />
            </div>
            <CardTitle as="h1" className="auth-card__title">
              Sign In to Medical Portal
            </CardTitle>
            <CardSubtitle className="auth-card__subtitle">
              {redirectPath && redirectPath.includes('/records/')
                ? 'Physician credentials required to access full medical history.'
                : 'Access clinical charts, hospital reception desk, claims, or patient self-management.'}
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
                placeholder="e.g. doctor_verified or patient_alice"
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

            {/* Quick Test Demo Credentials */}
            <div className="auth-card__quick-dev">
              <span className="auth-card__quick-title">Quick Demo Personas:</span>
              <div className="auth-card__quick-buttons">
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('doctor_verified', 'Doctor123!')}
                >
                  <Stethoscope size={13} className="text-success" aria-hidden="true" /> Verified Doctor
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('doctor_pending', 'Doctor123!')}
                >
                  <ShieldAlert size={13} className="text-warning" aria-hidden="true" /> Pending Doctor
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('receptionist_riya', 'Reception123!')}
                >
                  <Building2 size={13} className="text-primary" aria-hidden="true" /> Receptionist Riya
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('officer_karan', 'Claims123!')}
                >
                  <ShieldCheck size={13} className="text-warning" aria-hidden="true" /> Claims Officer
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('insurer_demo', 'InsurerDemo123!')}
                >
                  <ShieldCheck size={13} className="text-primary" aria-hidden="true" /> Insurer Reviewer (Demo)
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('patient_ramesh', 'Patient123!')}
                >
                  <UserCheck size={13} aria-hidden="true" /> Patient Ramesh
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('patient_suresh', 'Patient123!')}
                >
                  <UserCheck size={13} aria-hidden="true" /> Patient Suresh
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('patient_yashwanth', 'Patient123!')}
                >
                  <UserCheck size={13} aria-hidden="true" /> Patient Yashwanth
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('patient_alice', 'Patient123!')}
                >
                  <UserCheck size={13} aria-hidden="true" /> Patient Alice
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('patient_bhagyamma', 'Patient123!')}
                >
                  <UserCheck size={13} aria-hidden="true" /> Patient Bhagyamma
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('patient_prabhakar', 'Patient123!')}
                >
                  <UserCheck size={13} aria-hidden="true" /> Patient Prabhakar
                </button>
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => fillQuickCredentials('patient_shankar', 'Patient123!')}
                >
                  <UserCheck size={13} aria-hidden="true" /> Patient Shankar
                </button>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
