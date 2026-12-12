import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiRequest } from '../api/client';
import { KeyRound, Mail, ArrowRight, CheckCircle2 } from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

export default function ForgotPasswordPage() {
  const [identifier, setIdentifier] = useState('');
  const [otp, setOtp] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [step, setStep] = useState('request'); // 'request' | 'confirm' | 'done'
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [infoMsg, setInfoMsg] = useState(null);
  const [devOtp, setDevOtp] = useState('');

  const handleRequestOtp = async (e) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setDevOtp('');
    if (!identifier.trim()) {
      setError('Enter your username or verified email address.');
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest('/auth/password-reset/request/', {
        method: 'POST',
        body: JSON.stringify({ identifier: identifier.trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || 'Could not send reset OTP email.');
        return;
      }
      setInfoMsg(data.detail || 'If a verified Patient or Doctor account matches, a 6-digit OTP was emailed.');
      if (data.dev_otp) setDevOtp(data.dev_otp);
      setStep('confirm');
    } catch {
      setError('Network error requesting email reset OTP.');
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmReset = async (e) => {
    e.preventDefault();
    setError(null);
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters long.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest('/auth/password-reset/confirm/', {
        method: 'POST',
        body: JSON.stringify({
          identifier: identifier.trim(),
          otp: otp.trim(),
          new_password: newPassword,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || 'Invalid or expired reset OTP.');
        return;
      }
      setInfoMsg(data.detail || 'Password updated successfully.');
      setStep('done');
    } catch {
      setError('Network error resetting password.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-page" role="main">
      <div className="auth-page__container" style={{ maxWidth: '500px', width: '100%' }}>
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <KeyRound size={26} aria-hidden="true" />
            </div>
            <CardTitle as="h1" className="auth-card__title">
              Reset Password via Email OTP
            </CardTitle>
            <CardSubtitle className="auth-card__subtitle">
              For Patient &amp; Doctor accounts with a verified email ID.
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            {error && (
              <Alert variant="danger" onClose={() => setError(null)} className="auth-card__alert">
                {error}
              </Alert>
            )}
            {infoMsg && (
              <Alert variant="info" className="auth-card__alert">
                {infoMsg}
              </Alert>
            )}
            {devOtp && (
              <Alert variant="warning" className="auth-card__alert">
                Localhost Dev Email OTP: <strong>{devOtp}</strong>
              </Alert>
            )}

            {step === 'done' ? (
              <div style={{ textAlign: 'center', padding: '12px 0' }}>
                <CheckCircle2 size={36} color="#059669" style={{ marginBottom: '8px' }} />
                <p style={{ marginBottom: '16px', color: 'var(--color-text-secondary)' }}>
                  Your password has been updated.
                </p>
                <Link to="/login">
                  <Button variant="primary" size="lg" fullWidth>
                    Return to Sign In
                  </Button>
                </Link>
              </div>
            ) : step === 'request' ? (
              <form onSubmit={handleRequestOtp} className="auth-card__form">
                <Input
                  label="Username or Verified Email ID"
                  name="identifier"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="e.g. Srujanss or name@gmail.com"
                  autoComplete="username"
                />
                <Button type="submit" variant="primary" size="lg" fullWidth loading={busy} icon={Mail}>
                  Send Email OTP
                </Button>
              </form>
            ) : (
              <form onSubmit={handleConfirmReset} className="auth-card__form">
                <Input
                  label="6-Digit Email OTP"
                  name="otp"
                  required
                  inputMode="numeric"
                  maxLength={6}
                  value={otp}
                  onChange={(e) => setOtp(e.target.value.replace(/\D/g, ''))}
                  placeholder="Enter code from your email"
                />
                <Input
                  label="New Password (min 8 chars)"
                  type="password"
                  name="new_password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  autoComplete="new-password"
                />
                <Input
                  label="Confirm New Password"
                  type="password"
                  name="confirm_password"
                  required
                  minLength={8}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  autoComplete="new-password"
                />
                <Button type="submit" variant="primary" size="lg" fullWidth loading={busy} icon={ArrowRight} iconPosition="right">
                  Reset Password
                </Button>
                <Button type="button" variant="outline" size="md" fullWidth onClick={() => setStep('request')} style={{ marginTop: '8px' }}>
                  Use a different username/email
                </Button>
              </form>
            )}

            <div className="auth-card__footer" style={{ marginTop: '14px' }}>
              <Link to="/login" className="auth-card__link">
                Back to Sign In
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
