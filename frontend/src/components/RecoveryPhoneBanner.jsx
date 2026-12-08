import React, { useEffect, useState } from 'react';
import { Phone, ShieldCheck, CheckCircle2, Send } from 'lucide-react';
import { apiRequest } from '../api/client';
import Button from './ui/Button';
import Alert from './ui/Alert';
import Input from './ui/Input';

export default function RecoveryPhoneBanner() {
  const [loaded, setLoaded] = useState(false);
  const [phone, setPhone] = useState('');
  const [maskedPhone, setMaskedPhone] = useState('');
  const [isVerified, setIsVerified] = useState(false);
  const [editing, setEditing] = useState(false);

  const [otpSent, setOtpSent] = useState(false);
  const [otp, setOtp] = useState('');
  const [devOtp, setDevOtp] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);

  useEffect(() => {
    let active = true;
    apiRequest('/auth/recovery-phone/')
      .then(async (res) => {
        if (!res.ok || !active) return;
        const data = await res.json();
        setPhone(data.phone || '');
        setMaskedPhone(data.masked_phone || data.phone || '');
        setIsVerified(Boolean(data.is_verified));
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoaded(true);
      });
    return () => {
      active = false;
    };
  }, []);

  if (!loaded) return null;

  const handleSendOtp = async (e) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    setDevOtp('');
    setBusy(true);
    try {
      const res = await apiRequest('/auth/recovery-phone/send-otp/', {
        method: 'POST',
        body: JSON.stringify({ phone }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErr(data.detail || 'Could not send WhatsApp verification OTP.');
        return;
      }
      if (data.phone) setPhone(data.phone);
      if (data.dev_otp) setDevOtp(data.dev_otp);
      setOtpSent(true);
      setMsg(data.detail || 'WhatsApp OTP sent.');
    } catch {
      setErr('Network error sending WhatsApp OTP.');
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
      const res = await apiRequest('/auth/recovery-phone/verify-otp/', {
        method: 'POST',
        body: JSON.stringify({ phone, otp }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErr(data.detail || 'Invalid OTP.');
        return;
      }
      setIsVerified(true);
      setMaskedPhone(data.masked_phone || data.phone || phone);
      setOtp('');
      setOtpSent(false);
      setDevOtp('');
      setEditing(false);
      setMsg(data.detail || 'WhatsApp phone verified!');
    } catch {
      setErr('Network error verifying OTP.');
    } finally {
      setBusy(false);
    }
  };

  if (isVerified && !editing) {
    return (
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '8px',
          padding: '10px 14px',
          marginBottom: '16px',
          borderRadius: '10px',
          border: '1px solid #bbf7d0',
          background: '#f0fdf4',
          fontSize: '13px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <CheckCircle2 size={16} style={{ color: '#16a34a' }} aria-hidden="true" />
          <span>
            WhatsApp Recovery Number Verified: <strong>{maskedPhone}</strong>
          </span>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={() => setEditing(true)}>
          Update Number
        </Button>
      </div>
    );
  }

  return (
    <div
      style={{
        padding: '14px',
        marginBottom: '16px',
        borderRadius: '12px',
        border: '1px solid #bae6fd',
        background: '#f0f9ff',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <ShieldCheck size={18} style={{ color: '#0284c7' }} aria-hidden="true" />
          <strong style={{ fontSize: '14px', color: '#0f172a' }}>
            {phone ? 'Verify Your WhatsApp Phone for Password Recovery' : 'Add Your WhatsApp Number for Password Recovery'}
          </strong>
        </div>
        {isVerified && (
          <Button type="button" variant="outline" size="sm" onClick={() => { setEditing(false); setErr(null); setMsg(null); }}>
            Cancel
          </Button>
        )}
      </div>
      <p style={{ margin: '0 0 10px', fontSize: '13px', color: '#334155' }}>
        Add and verify your WhatsApp phone number so you can reset your password via WhatsApp OTP if you ever forget it.
      </p>

      {err && <Alert variant="danger" onClose={() => setErr(null)} style={{ marginBottom: '10px' }}>{err}</Alert>}
      {msg && <Alert variant="success" onClose={() => setMsg(null)} style={{ marginBottom: '10px' }}>{msg}</Alert>}
      {devOtp && (
        <Alert variant="info" style={{ marginBottom: '10px', fontSize: '13px' }}>
          Localhost Dev Mode (Meta Cloud API key not set): Your OTP is <strong>{devOtp}</strong>
        </Alert>
      )}

      <form onSubmit={handleSendOtp} style={{ display: 'flex', gap: '8px', alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 220px', minWidth: 0 }}>
          <Input
            label="WhatsApp Phone Number"
            type="tel"
            required
            placeholder="e.g. 9876543210 or +919876543210"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            icon={Phone}
          />
        </div>
        <Button type="submit" variant="primary" size="md" loading={busy} icon={Send}>
          {otpSent ? 'Resend OTP' : 'Send WhatsApp OTP'}
        </Button>
      </form>

      {otpSent && (
        <form onSubmit={handleVerifyOtp} style={{ display: 'flex', gap: '8px', alignItems: 'flex-end', flexWrap: 'wrap', marginTop: '10px' }}>
          <div style={{ flex: '1 1 180px', maxWidth: '240px' }}>
            <Input
              label="Enter 6-Digit WhatsApp OTP"
              type="text"
              inputMode="numeric"
              maxLength={6}
              required
              placeholder="6-digit code"
              value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, ''))}
            />
          </div>
          <Button type="submit" variant="success" size="md" loading={busy} icon={CheckCircle2}>
            Verify &amp; Save
          </Button>
        </form>
      )}
    </div>
  );
}
