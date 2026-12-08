/**
 * DoctorPasswordLogin.jsx
 * Step 1 of the 2-step doctor login: username + password form.
 * On success, navigates to /doctor-face-verify with the pending_token.
 */
import React, { useState } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { Lock, Stethoscope, ArrowRight, ShieldCheck } from 'lucide-react';
import { apiRequest } from '../api/client';
import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

export default function DoctorPasswordLogin() {
  const navigate = useNavigate();
  const location = useLocation();
  const queryParams = new URLSearchParams(location.search);
  const redirectPath = queryParams.get('redirect') || null;

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [waitingApproval, setWaitingApproval] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setWaitingApproval(false);
    setLoading(true);
    try {
      const res = await apiRequest('/auth/doctor/login/', {
        method: 'POST',
        body: JSON.stringify({ doctor_id: username, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 403 && data.waiting_for_approval) {
          setWaitingApproval(true);
        } else {
          setError(data.detail || `Login failed (HTTP ${res.status}).`);
        }
        setLoading(false);
        return;
      }
      // Store pending token and single-use challenge nonce for step 2
      sessionStorage.setItem('face_pending_token', data.pending_token);
      sessionStorage.setItem('face_doctor_name', `${data.first_name} ${data.last_name}`);
      if (data.challenge_nonce) {
        sessionStorage.setItem('face_challenge_nonce', data.challenge_nonce);
      }
      if (data.challenge_type || data.challenge) {
        sessionStorage.setItem('face_challenge', data.challenge_type || data.challenge);
        sessionStorage.setItem('face_challenge_prompt', data.challenge_prompt || '');
      }
      if (redirectPath) {
        sessionStorage.setItem('doctor_redirect_after_login', redirectPath);
      }

      if (!data.face_enrolled) {
        // Doctor hasn't enrolled face yet → go to enroll
        navigate('/doctor-face-enroll');
      } else {
        navigate('/doctor-face-verify');
      }
    } catch {
      setError('Network error. Please try again.');
      setLoading(false);
    }
  };

  return (
    <main className="auth-page" role="main">
      <div className="auth-page__container">
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <Stethoscope size={32} aria-hidden="true" />
            </div>
            <div>
              <CardTitle as="h1">Doctor Sign-In</CardTitle>
              <CardSubtitle>Step 1 of 2 — Credential Verification</CardSubtitle>
            </div>
          </CardHeader>

          <CardContent>
            {waitingApproval && (
              <Alert variant="warning" title="Waiting for Admin Approval" className="mb-4" style={{ marginBottom: '12px' }}>
                Your doctor account and medical licence are pending administrator approval. Patient data remains locked until approved.
              </Alert>
            )}
            {error && (
              <Alert variant="danger" onClose={() => setError(null)} className="mb-4">
                {error}
              </Alert>
            )}

            <form onSubmit={handleSubmit} className="auth-form">
              <Input
                label="Doctor Username / Email"
                required
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
              <Input
                label="Password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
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
                Continue to Face Verification
              </Button>
            </form>

            <div style={{ marginTop: '12px', textAlign: 'right' }}>
              <Link to="/forgot-password" style={{ fontSize: '13px', color: 'var(--color-primary)', fontWeight: 600 }}>
                Forgot password? Reset via WhatsApp OTP
              </Link>
            </div>

            {/* Quick demo fill */}
            <div className="dev-credentials-box" style={{ marginTop: '16px' }}>
              <span className="dev-credentials-box__label">Demo credentials:</span>
              <div className="dev-credentials-box__buttons">
                <button
                  type="button"
                  className="ui-btn ui-btn--outline ui-btn--sm"
                  onClick={() => { setUsername('doctor_verified'); setPassword('Doctor123!'); }}
                >
                  <ShieldCheck size={14} aria-hidden="true" /> Dr. Emily (Verified)
                </button>
              </div>
            </div>

            <div style={{ marginTop: '20px', textAlign: 'center' }}>
              <Link to="/login" style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>
                Or use the standard login page
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
