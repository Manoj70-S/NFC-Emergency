import React, { useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { MailCheck, LogOut } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Button from '../components/ui/Button';
import EmailVerificationBanner from '../components/EmailVerificationBanner';

export default function VerifyEmailPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const rawRedirect = new URLSearchParams(location.search).get('redirect');
  const roleHome = user?.role === 'doctor' ? '/doctor' : '/patient';
  const targetPath =
    rawRedirect && rawRedirect.startsWith('/') && !rawRedirect.startsWith('/verify-email')
      ? rawRedirect
      : roleHome;

  useEffect(() => {
    if (!user) return;
    if ((user.role !== 'patient' && user.role !== 'doctor') || !user.email_verification_required) {
      navigate(targetPath, { replace: true });
    }
  }, [user, targetPath, navigate]);

  return (
    <main className="auth-page" role="main">
      <div className="auth-page__container" style={{ maxWidth: '580px', width: '100%' }}>
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <MailCheck size={26} aria-hidden="true" />
            </div>
            <CardTitle as="h1" className="auth-card__title">
              Verify Your Email ID to Continue
            </CardTitle>
            <CardSubtitle className="auth-card__subtitle">
              Signed in as <strong>{user?.username}</strong>. Enter and verify your original email ID via OTP before opening your HealthTag portal.
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            <EmailVerificationBanner
              gateMode={true}
              onVerified={() => navigate(targetPath, { replace: true })}
            />
            <div style={{ marginTop: '12px', display: 'flex', justifyContent: 'flex-end' }}>
              <Button type="button" variant="outline" size="sm" icon={LogOut} onClick={logout}>
                Sign Out
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
