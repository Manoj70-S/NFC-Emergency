import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { KeyRound, Send, CheckCircle2, ArrowLeft } from 'lucide-react';
import { apiRequest } from '../api/client';
import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

export default function ForgotPasswordPage() {
  const navigate = useNavigate();

  const [step, setStep] = useState(1); // 1 = request OTP, 2 = verify OTP & set new password
  const [identifier, setIdentifier] = useState('');
  const [otp, setOtp] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [maskedPhone, setMaskedPhone] = useState('');
  const [devOtp, setDevOtp] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [infoMsg, setInfoMsg] = useState(null);
  const [doneMsg, setDoneMsg] = useState(null);

  const handleRequestOtp = async (e) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setDevOtp('');
    setLoading(true);
    try {
      const res = await apiRequest('/auth/password-reset/request/', {
        method: 'POST',
        body: JSON.stringify({ identifier }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || 'Could not send reset OTP.');
        return;
      }
      if (data.masked_phone) setMaskedPhone(data.masked_phone);
      if (data.dev_otp) setDevOtp(data.dev_otp);
      setInfoMsg(data.detail);
      setStep(2);
    } catch {
      setError('Network error sending WhatsApp reset OTP.');
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmReset = async (e) => {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    setLoading(true);
    try {
      const res = await apiRequest('/auth/password-reset/confirm/', {
        method: 'POST',
        body: JSON.stringify({ identifier, otp, new_password: newPassword }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || 'Failed to reset password.');
        return;
      }
      setDoneMsg(data.detail || 'Password updated! Redirecting to sign in...');
      setTimeout(() => navigate('/login'), 2200);
    } catch {
      setError('Network error confirming password reset.');
    } finally {
      setLoading(false);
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
              Reset Password via WhatsApp OTP
            </CardTitle>
            <CardSubtitle className="auth-card__subtitle">
              For Patient &amp; Doctor accounts with a verified WhatsApp phone number.
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            {error && (
              <Alert variant="danger" onClose={() => setError(null)} className="auth-card__alert" style={{ marginBottom: '1rem' }}>
                {error}
              </Alert>
            )}
            {infoMsg && !doneMsg && (
              <Alert variant="info" className="auth-card__alert" style={{ marginBottom: '1rem' }}>
                {infoMsg} {maskedPhone ? `(${maskedPhone})` : ''}
              </Alert>
            )}
            {devOtp && !doneMsg && (
              <Alert variant="warning" style={{ marginBottom: '1rem' }}>
                Localhost Dev Mode (Meta Cloud API key not set): Your Reset OTP is <strong>{devOtp}</strong>
              </Alert>
            )}
            {doneMsg && (
              <Alert variant="success" className="auth-card__alert" style={{ marginBottom: '1rem' }}>
                {doneMsg}
              </Alert>
            )}

            {step === 1 && !doneMsg && (
              <form onSubmit={handleRequestOtp} className="auth-card__form">
                <Input
                  label="Username or Verified WhatsApp Phone"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="Enter username or +919876543210"
                />
                <Button type="submit" variant="primary" size="lg" fullWidth loading={loading} icon={Send}>
                  Send WhatsApp OTP
                </Button>
              </form>
            )}

            {step === 2 && !doneMsg && (
              <form onSubmit={handleConfirmReset} className="auth-card__form">
                <Input
                  label="6-Digit WhatsApp OTP"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  required
                  value={otp}
                  onChange={(e) => setOtp(e.target.value.replace(/\D/g, ''))}
                  placeholder="Enter 6-digit OTP"
                />
                <Input
                  label="New Password (min 8 chars)"
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  autoComplete="new-password"
                />
                <Input
                  label="Confirm New Password"
                  type="password"
                  required
                  minLength={8}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  autoComplete="new-password"
                />
                <Button type="submit" variant="primary" size="lg" fullWidth loading={loading} icon={CheckCircle2}>
                  Reset Password
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  fullWidth
                  onClick={() => { setStep(1); setOtp(''); setError(null); }}
                >
                  Change Account / Resend OTP
                </Button>
              </form>
            )}

            <div className="auth-card__footer" style={{ marginTop: '16px' }}>
              <Link to="/login" className="auth-card__link" style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                <ArrowLeft size={14} /> Back to Sign In
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
