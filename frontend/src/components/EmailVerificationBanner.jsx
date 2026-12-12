import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { Mail, CheckCircle2 } from 'lucide-react';
import Button from './ui/Button';
import Input from './ui/Input';

export default function EmailVerificationBanner({ gateMode = false, onVerified = null }) {
  const { markEmailVerified } = useAuth();
  const [status, setStatus] = useState(null);
  const [editing, setEditing] = useState(false);
  const [emailInput, setEmailInput] = useState('');
  const [otpInput, setOtpInput] = useState('');
  const [otpSent, setOtpSent] = useState(false);
  const [devOtp, setDevOtp] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);

  useEffect(() => {
    let active = true;
    apiRequest('/auth/email-verification/')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!active || !data) return;
        setStatus(data);
        setEmailInput(data.verified_email || data.current_email || '');
        if (gateMode && (data.is_verified || data.exempt || !data.supported)) {
          markEmailVerified();
          if (onVerified) onVerified(data.verified_email || data.current_email || '');
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [gateMode]);

  if (!status || !status.supported || status.exempt) return null;

  const handleSendOtp = async () => {
    setErr(null);
    setMsg(null);
    setDevOtp('');
    if (!emailInput.trim()) {
      setErr('Please enter your original email address (e.g. your Gmail ID).');
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest('/auth/email-verification/send-otp/', {
        method: 'POST',
        body: JSON.stringify({ email: emailInput.trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErr(data.detail || 'Could not send email verification OTP.');
        return;
      }
      setOtpSent(true);
      setMsg(data.detail || 'Verification OTP sent to your email.');
      if (data.dev_otp) setDevOtp(data.dev_otp);
    } catch {
      setErr('Network error while sending email OTP.');
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    setBusy(true);
    try {
      const res = await apiRequest('/auth/email-verification/verify-otp/', {
        method: 'POST',
        body: JSON.stringify({ email: emailInput.trim(), otp: otpInput.trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErr(data.detail || 'Email OTP verification failed.');
        return;
      }
      setStatus({
        ...status,
        is_verified: true,
        current_email: data.email,
        verified_email: data.email,
        masked_email: data.masked_email,
      });
      setEditing(false);
      setOtpSent(false);
      setOtpInput('');
      setDevOtp('');
      setMsg(data.detail || 'Email ID authenticated for password reset.');
      markEmailVerified();
      if (onVerified) onVerified(data.email);
    } catch {
      setErr('Network error while verifying email OTP.');
    } finally {
      setBusy(false);
    }
  };

  if (status.is_verified && !editing) {
    return (
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          padding: '10px 14px',
          marginBottom: '14px',
          borderRadius: '10px',
          background: 'rgba(16, 185, 129, 0.08)',
          border: '1px solid rgba(16, 185, 129, 0.25)',
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', color: '#065f46' }}>
          <CheckCircle2 size={16} />
          <span>
            Password-reset email authenticated: <strong>{status.masked_email}</strong>
          </span>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={() => { setEditing(true); setMsg(null); setErr(null); }}>
          Update Email
        </Button>
      </div>
    );
  }

  return (
    <div
      style={{
        padding: '14px 16px',
        marginBottom: '16px',
        borderRadius: '12px',
        background: '#fffbeb',
        border: '1px solid #fcd34d',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#92400e', fontWeight: 700, fontSize: '14px' }}>
          <Mail size={17} />
          <span>Authenticate Your Original Email ID (Required for Forgot Password)</span>
        </div>
        {status.is_verified && (
          <Button type="button" variant="outline" size="sm" onClick={() => setEditing(false)}>
            Cancel
          </Button>
        )}
      </div>

      <p style={{ margin: '6px 0 12px', fontSize: '13px', color: '#78350f' }}>
        Confirm or enter your real email address below and verify the 6-digit OTP sent to your inbox so you can recover your password if forgotten.
      </p>

      {err && <div style={{ fontSize: '13px', color: '#b91c1c', marginBottom: '8px', fontWeight: 600 }}>{err}</div>}
      {msg && <div style={{ fontSize: '13px', color: '#0369a1', marginBottom: '8px', fontWeight: 600 }}>{msg}</div>}
      {devOtp && (
        <div style={{ fontSize: '12px', color: '#9a3412', marginBottom: '8px' }}>
          Localhost Dev Email OTP: <strong>{devOtp}</strong>
        </div>
      )}

      <form onSubmit={handleVerifyOtp} style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div style={{ flex: '1 1 240px', minWidth: 0 }}>
          <Input
            label="Original Email ID"
            type="email"
            value={emailInput}
            onChange={(e) => setEmailInput(e.target.value)}
            placeholder="you@gmail.com"
          />
        </div>
        <Button type="button" variant="outline" size="md" loading={busy && !otpSent} onClick={handleSendOtp}>
          {otpSent ? 'Resend OTP' : 'Send Email OTP'}
        </Button>

        {otpSent && (
          <>
            <div style={{ flex: '0 1 150px', minWidth: '120px' }}>
              <Input
                label="6-Digit OTP"
                type="text"
                inputMode="numeric"
                maxLength={6}
                value={otpInput}
                onChange={(e) => setOtpInput(e.target.value.replace(/\D/g, ''))}
                placeholder="123456"
              />
            </div>
            <Button type="submit" variant="primary" size="md" loading={busy}>
              Verify Email
            </Button>
          </>
        )}
      </form>
    </div>
  );
}
