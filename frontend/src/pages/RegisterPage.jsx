import React, { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { apiRequest } from '../api/client';
import { UserPlus, ArrowRight, ShieldAlert } from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

export default function RegisterPage() {
  const navigate = useNavigate();

  const [role, setRole] = useState('patient');
  const [formData, setFormData] = useState({
    username: '',
    email: '',
    phone: '',
    phone_otp: '',
    password: '',
    first_name: '',
    last_name: '',
    license_no: '',
  });

  const [otpSent, setOtpSent] = useState(false);
  const [otpBusy, setOtpBusy] = useState(false);
  const [otpHint, setOtpHint] = useState(null);
  const [devOtp, setDevOtp] = useState('');
  const [licenceDoc, setLicenceDoc] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [successMsg, setSuccessMsg] = useState(null);

  const handleChange = (e) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
  };

  const handleSendSignupOtp = async () => {
    setError(null);
    setOtpHint(null);
    setDevOtp('');
    if (!formData.phone.trim()) {
      setError('Enter your WhatsApp phone number first to receive an OTP.');
      return;
    }
    setOtpBusy(true);
    try {
      const res = await apiRequest('/auth/register/send-otp/', {
        method: 'POST',
        body: JSON.stringify({ phone: formData.phone }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || 'Failed to send WhatsApp OTP.');
        return;
      }
      setOtpSent(true);
      setOtpHint(data.detail);
      if (data.dev_otp) setDevOtp(data.dev_otp);
    } catch {
      setError('Network error sending WhatsApp OTP.');
    } finally {
      setOtpBusy(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    setLoading(true);

    try {
      let res;
      if (role === 'doctor' && licenceDoc) {
        const fd = new FormData();
        fd.append('role', role);
        fd.append('username', formData.username);
        fd.append('email', formData.email);
        fd.append('phone', formData.phone);
        if (formData.phone_otp) fd.append('phone_otp', formData.phone_otp);
        fd.append('password', formData.password);
        fd.append('first_name', formData.first_name);
        fd.append('last_name', formData.last_name);
        fd.append('license_no', formData.license_no);
        fd.append('licence_document', licenceDoc);
        res = await apiRequest('/auth/register/', { method: 'POST', body: fd });
      } else {
        const payload = {
          role,
          username: formData.username,
          email: formData.email,
          phone: formData.phone,
          ...(formData.phone_otp ? { phone_otp: formData.phone_otp } : {}),
          password: formData.password,
          first_name: formData.first_name,
          last_name: formData.last_name,
          ...(role === 'doctor' ? { license_no: formData.license_no } : {}),
        };
        res = await apiRequest('/auth/register/', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
      }

      const data = await res.json();
      if (!res.ok) {
        const messages = Object.entries(data)
          .map(([key, val]) => `${key}: ${Array.isArray(val) ? val.join(' ') : val}`)
          .join('\n');
        throw new Error(messages || 'Registration failed.');
      }

      setSuccessMsg(data.detail);
      setTimeout(() => {
        navigate('/login');
      }, 2500);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-page" role="main">
      <div className="auth-page__container" style={{ maxWidth: '480px' }}>
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <UserPlus size={26} aria-hidden="true" />
            </div>
            <CardTitle as="h1" className="auth-card__title">
              Create Your Account
            </CardTitle>
            <CardSubtitle className="auth-card__subtitle">
              Sign up for an NFC Medical ID profile or register as an authorized clinician.
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            {error && (
              <Alert variant="danger" onClose={() => setError(null)} className="auth-card__alert" style={{ marginBottom: '1rem' }}>
                <pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', margin: 0 }}>{error}</pre>
              </Alert>
            )}

            {successMsg && (
              <Alert variant="success" className="auth-card__alert" style={{ marginBottom: '1rem' }}>
                {successMsg} Redirecting to login...
              </Alert>
            )}

            <div className="role-selector-tabs" role="tablist" aria-label="Account role">
              <button
                type="button"
                role="tab"
                aria-selected={role === 'patient'}
                className={`role-tab ${role === 'patient' ? 'active' : ''}`}
                onClick={() => setRole('patient')}
              >
                I am a Patient
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={role === 'doctor'}
                className={`role-tab ${role === 'doctor' ? 'active' : ''}`}
                onClick={() => setRole('doctor')}
              >
                I am a Doctor / Clinician
              </button>
            </div>

            {role === 'doctor' && (
              <Alert
                variant="warning"
                icon={ShieldAlert}
                className="auth-card__alert"
                style={{ marginBottom: '1rem' }}
              >
                Doctor accounts require admin review of your license number before full patient records can be accessed.
              </Alert>
            )}

            <form onSubmit={handleSubmit} className="auth-card__form">
              <div className="form-row-duo">
                <Input
                  label="First Name"
                  name="first_name"
                  required
                  value={formData.first_name}
                  onChange={handleChange}
                  placeholder="First name"
                  autoComplete="given-name"
                />
                <Input
                  label="Last Name"
                  name="last_name"
                  required
                  value={formData.last_name}
                  onChange={handleChange}
                  placeholder="Last name"
                  autoComplete="family-name"
                />
              </div>

              <Input
                label="Username"
                name="username"
                required
                value={formData.username}
                onChange={handleChange}
                placeholder="Unique username"
                autoComplete="username"
              />

              <Input
                label="Email Address"
                type="email"
                name="email"
                required
                value={formData.email}
                onChange={handleChange}
                placeholder="name@example.com"
                autoComplete="email"
              />

              <div style={{ padding: '12px', borderRadius: '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'flex-end', flexWrap: 'wrap' }}>
                  <div style={{ flex: '1 1 200px', minWidth: 0 }}>
                    <Input
                      label="WhatsApp Phone Number (For Password Reset)"
                      type="tel"
                      name="phone"
                      required
                      value={formData.phone}
                      onChange={handleChange}
                      placeholder="e.g. 9876543210 or +919876543210"
                      autoComplete="tel"
                    />
                  </div>
                  <Button type="button" variant="outline" size="md" loading={otpBusy} onClick={handleSendSignupOtp}>
                    {otpSent ? 'Resend OTP' : 'Verify via WhatsApp OTP'}
                  </Button>
                </div>
                {otpHint && (
                  <div style={{ fontSize: '12px', color: '#0369a1', marginTop: '6px' }}>{otpHint}</div>
                )}
                {devOtp && (
                  <div style={{ fontSize: '12px', color: '#9a3412', marginTop: '4px' }}>
                    Localhost Dev OTP: <strong>{devOtp}</strong>
                  </div>
                )}
                {otpSent && (
                  <div style={{ marginTop: '8px' }}>
                    <Input
                      label="Enter 6-Digit WhatsApp OTP"
                      name="phone_otp"
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      value={formData.phone_otp}
                      onChange={(e) => setFormData({ ...formData, phone_otp: e.target.value.replace(/\D/g, '') })}
                      placeholder="6-digit verification code"
                    />
                  </div>
                )}
              </div>

              <Input
                label="Password (min 8 chars)"
                type="password"
                name="password"
                required
                minLength={8}
                value={formData.password}
                onChange={handleChange}
                autoComplete="new-password"
              />

              {role === 'doctor' && (
                <>
                  <Input
                    label="Medical License / Registration Number"
                    name="license_no"
                    required
                    value={formData.license_no}
                    onChange={handleChange}
                    placeholder="e.g. MD-98765432"
                  />
                  <div>
                    <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '4px' }}>
                      Medical Licence Document (Optional PDF/JPG/PNG)
                    </label>
                    <input
                      type="file"
                      accept=".pdf,.jpg,.jpeg,.png"
                      onChange={(e) => setLicenceDoc(e.target.files?.[0] || null)}
                      style={{ fontSize: '12px', width: '100%' }}
                    />
                  </div>
                </>
              )}

              <Button
                type="submit"
                variant="primary"
                size="lg"
                fullWidth
                loading={loading}
                icon={ArrowRight}
                iconPosition="right"
              >
                {loading ? 'Creating Account...' : 'Complete Registration'}
              </Button>
            </form>

            <div className="auth-card__footer">
              <span>Already have an account? </span>
              <Link to="/login" className="auth-card__link">
                Sign In
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
