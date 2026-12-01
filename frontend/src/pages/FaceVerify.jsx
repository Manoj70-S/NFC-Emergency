/**
 * FaceVerify.jsx
 * Step 2 of Doctor Authentication: Live Camera + Liveness + PAD + 1:1 ArcFace Verification.
 *
 * Security design:
 *  - Every verification consumes a single-use cryptographic challenge_nonce.
 *  - Backend independently executes quality checks, MiniFASNet PAD, MediaPipe liveness,
 *    and 1:1 ArcFace comparison.
 *  - Frontend never receives or renders biometric embeddings or numeric similarity scores.
 */
import React, { useRef, useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { Camera, ShieldCheck, CheckCircle2, ArrowRight, RefreshCw, ShieldAlert } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

const VERIFY_FRAMES = 5;
const FRAME_INTERVAL_MS = 180;

export default function FaceVerify() {
  const navigate = useNavigate();
  const { loginWithSession } = useAuth();
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);

  const [hasPendingToken, setHasPendingToken] = useState(() => Boolean(sessionStorage.getItem('face_pending_token')));
  const [doctorId, setDoctorId] = useState('');
  const [password, setPassword] = useState('');
  const [loginLoading, setLoginLoading] = useState(false);

  const [challengeNonce, setChallengeNonce] = useState(() => sessionStorage.getItem('face_challenge_nonce') || '');
  const [challengePrompt, setChallengePrompt] = useState(
    () => sessionStorage.getItem('face_challenge_prompt') || 'Look straight at the camera and follow the live prompt.'
  );

  // Explicit required states:
  // 'Waiting for camera' | 'Face detected' | 'Checking liveness' | 'Verifying identity'
  // | 'Authentication successful' | 'Face mismatch' | 'Spoofing suspected' | 'Camera unavailable' | 'Verification failed'
  const [authStatus, setAuthStatus] = useState('Waiting for camera');
  const [step, setStep] = useState('prompt'); // 'prompt' | 'capturing' | 'verifying' | 'success'
  const [captureProgress, setCaptureProgress] = useState(0);
  const [cameraReady, setCameraReady] = useState(false);
  const [cameraLabel, setCameraLabel] = useState('');
  const [error, setError] = useState(null);
  const [attemptsRemaining, setAttemptsRemaining] = useState(null);
  const [retryCountdown, setRetryCountdown] = useState(0);
  const [waitingApproval, setWaitingApproval] = useState(false);

  // Backoff timer
  useEffect(() => {
    if (retryCountdown <= 0) return undefined;
    const t = setInterval(() => setRetryCountdown((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, [retryCountdown]);

  const requestNewChallenge = useCallback(async () => {
    const pendingToken = sessionStorage.getItem('face_pending_token') || '';
    if (!pendingToken) return '';
    try {
      const res = await apiRequest(`/doctor/face/liveness?purpose=verify&pending_token=${encodeURIComponent(pendingToken)}`);
      if (res.ok) {
        const data = await res.json();
        setChallengeNonce(data.challenge_nonce || '');
        setChallengePrompt(data.challenge_prompt || 'Complete the liveness movement naturally.');
        sessionStorage.setItem('face_challenge_nonce', data.challenge_nonce || '');
        sessionStorage.setItem('face_challenge_prompt', data.challenge_prompt || '');
        return data.challenge_nonce || '';
      }
    } catch {
      // ignore network error; user can retry
    }
    return '';
  }, []);

  // Activate camera only after Step 1 pending token exists
  useEffect(() => {
    if (!hasPendingToken) return undefined;
    let active = true;

    if (!navigator.mediaDevices?.getUserMedia) {
      setAuthStatus('Camera unavailable');
      setError('Camera API unavailable. Access via HTTPS or localhost.');
      return undefined;
    }

    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } } })
      .then(async (stream) => {
        if (!active) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => {});
        }
        setCameraLabel(stream.getVideoTracks()?.[0]?.label || '');
        setCameraReady(true);
        setAuthStatus('Face detected');
      })
      .catch(() => {
        if (!active) return;
        setAuthStatus('Camera unavailable');
        setError('Camera unavailable or permission denied. Enable camera access to continue verification.');
      });

    if (!challengeNonce) {
      requestNewChallenge();
    }

    return () => {
      active = false;
      streamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, [hasPendingToken, challengeNonce, requestNewChallenge]);

  const handleCredentialSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setWaitingApproval(false);
    setLoginLoading(true);
    try {
      const res = await apiRequest('/doctor/login/', {
        method: 'POST',
        body: JSON.stringify({ doctor_id: doctorId, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 403 && data.waiting_for_approval) {
          setWaitingApproval(true);
        } else {
          setError(data.detail || 'Doctor credential confirmation failed.');
        }
        setLoginLoading(false);
        return;
      }

      sessionStorage.setItem('face_pending_token', data.pending_token);
      sessionStorage.setItem('face_doctor_name', `${data.first_name} ${data.last_name}`);
      sessionStorage.setItem('face_challenge_nonce', data.challenge_nonce || '');
      sessionStorage.setItem('face_challenge_prompt', data.challenge_prompt || '');
      setChallengeNonce(data.challenge_nonce || '');
      setChallengePrompt(data.challenge_prompt || '');

      if (!data.face_enrolled) {
        navigate('/doctor-face-enroll');
        return;
      }
      setHasPendingToken(true);
      setAuthStatus('Waiting for camera');
    } catch {
      setError('Network error during credential check.');
    } finally {
      setLoginLoading(false);
    }
  };

  const captureFrame = useCallback(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || video.readyState < 2) return null;
    canvas.width = 400;
    canvas.height = 300;
    canvas.getContext('2d').drawImage(video, 0, 0, 400, 300);
    return canvas.toDataURL('image/jpeg', 0.80).split(',')[1];
  }, []);

  const handleVerify = useCallback(async () => {
    if (retryCountdown > 0) return;

    const pendingToken = sessionStorage.getItem('face_pending_token') || '';
    if (!pendingToken) {
      setHasPendingToken(false);
      setError('Session expired. Confirm your credentials again.');
      return;
    }

    let nonce = challengeNonce;
    if (!nonce) {
      nonce = await requestNewChallenge();
    }
    if (!nonce) {
      setError('Unable to obtain a single-use security challenge. Please retry.');
      return;
    }

    setError(null);
    setStep('capturing');
    setAuthStatus('Checking liveness');
    setCaptureProgress(0);

    const frames = [];
    for (let i = 0; i < VERIFY_FRAMES; i += 1) {
      setCaptureProgress(i + 1);
      if (i > 0) {
        await new Promise((r) => setTimeout(r, FRAME_INTERVAL_MS));
      }
      const frame = captureFrame();
      if (frame) frames.push(frame);
    }

    if (frames.length < 3) {
      setAuthStatus('Verification failed');
      setError('Could not capture enough live camera frames.');
      setStep('prompt');
      return;
    }

    setStep('verifying');
    setAuthStatus('Verifying identity');

    try {
      const res = await apiRequest('/doctor/face/verify', {
        method: 'POST',
        body: JSON.stringify({
          pending_token: pendingToken,
          challenge_nonce: nonce,
          frames,
          device_telemetry: { camera_label: cameraLabel },
        }),
      });
      const data = await res.json().catch(() => ({}));

      if (res.ok) {
        setAuthStatus('Authentication successful');
        setStep('success');
        loginWithSession(data);
        sessionStorage.removeItem('face_pending_token');
        sessionStorage.removeItem('face_doctor_name');
        sessionStorage.removeItem('face_challenge_nonce');
        sessionStorage.removeItem('face_challenge_prompt');
        const rawRedirect = sessionStorage.getItem('doctor_redirect_after_login') || '/doctor';
        sessionStorage.removeItem('doctor_redirect_after_login');
        const redirect = rawRedirect.startsWith('/doctor') || rawRedirect.startsWith('/records') ? rawRedirect : '/doctor';
        setTimeout(() => navigate(redirect), 1200);
      } else {
        setAttemptsRemaining(data.attempts_remaining ?? null);
        if (data.retry_after_seconds) {
          setRetryCountdown(Number(data.retry_after_seconds));
        }

        const sc = data.status_code;
        if (sc === 'face_mismatch') {
          setAuthStatus('Face mismatch');
        } else if (sc === 'spoof_suspected' || sc === 'virtual_camera_suspected') {
          setAuthStatus('Spoofing suspected');
        } else {
          setAuthStatus('Verification failed');
        }

        setError(data.detail || `Biometric authentication failed (HTTP ${res.status}).`);
        setStep('prompt');
        // Refresh single-use challenge nonce automatically for safe retry
        setChallengeNonce('');
        sessionStorage.removeItem('face_challenge_nonce');
        requestNewChallenge();
      }
    } catch {
      setAuthStatus('Verification failed');
      setError('Network error during biometric verification. Please retry.');
      setStep('prompt');
    }
  }, [retryCountdown, challengeNonce, requestNewChallenge, captureFrame, cameraLabel, loginWithSession, navigate]);

  const handleRetryReset = async () => {
    setError(null);
    setAuthStatus(cameraReady ? 'Face detected' : 'Waiting for camera');
    await requestNewChallenge();
  };

  return (
    <main className="auth-page" role="main">
      <div className="auth-page__container" style={{ maxWidth: '540px' }}>
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <Camera size={28} aria-hidden="true" />
            </div>
            <div>
              <CardTitle as="h1">Doctor Biometric Verification</CardTitle>
              <CardSubtitle>
                {hasPendingToken
                  ? 'Step 2 of 2 — Live Anti-Spoofing & 1:1 ArcFace Verification'
                  : 'Step 1 of 2 — Enter Verified Doctor Identifier & Password'}
              </CardSubtitle>
            </div>
          </CardHeader>

          <CardContent>
            {waitingApproval && (
              <Alert variant="warning" title="Waiting for Admin Approval" style={{ marginBottom: '14px' }}>
                Your doctor account and medical licence are pending administrator approval before biometric login is enabled.
              </Alert>
            )}

            {error && (
              <Alert variant="danger" onClose={() => setError(null)} style={{ marginBottom: '14px' }}>
                <div style={{ fontWeight: 600 }}>{error}</div>
                {attemptsRemaining !== null && attemptsRemaining > 0 && (
                  <div style={{ fontSize: '12px', marginTop: '4px' }}>
                    {attemptsRemaining} attempt(s) remaining before security lock.
                  </div>
                )}
              </Alert>
            )}

            {!hasPendingToken ? (
              <div>
                <form onSubmit={handleCredentialSubmit} className="auth-form">
                  <Input
                    label="Doctor Email / Licence Number / Username"
                    required
                    value={doctorId}
                    onChange={(e) => setDoctorId(e.target.value)}
                    placeholder="e.g. MD-123456 or emily.chen@hospital.local"
                  />
                  <Input
                    label="Password"
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                  />
                  <Button type="submit" variant="primary" size="lg" fullWidth loading={loginLoading} icon={ArrowRight}>
                    Verify Account &amp; Activate Camera
                  </Button>
                </form>
              </div>
            ) : step === 'success' ? (
              <div style={{ textAlign: 'center', padding: '28px', color: 'var(--color-success)' }}>
                <CheckCircle2 size={48} style={{ marginBottom: '10px' }} />
                <p style={{ fontWeight: 700, fontSize: '18px', margin: 0 }}>{authStatus}</p>
                <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', marginTop: '6px' }}>
                  Verified via 1:1 ArcFace + PAD session. Redirecting to Doctor Dashboard…
                </p>
              </div>
            ) : (
              <>
                <div className="biometric-status-bar">
                  <div className="biometric-status-pill">
                    <span className="biometric-status-pill__label">Authentication Status</span>
                    <Badge
                      variant={
                        authStatus === 'Spoofing suspected' || authStatus === 'Face mismatch' || authStatus === 'Verification failed' || authStatus === 'Camera unavailable'
                          ? 'emergency'
                          : authStatus === 'Authentication successful'
                          ? 'success'
                          : 'primary'
                      }
                      size="sm"
                    >
                      {authStatus}
                    </Badge>
                  </div>
                  <div className="biometric-status-pill">
                    <span className="biometric-status-pill__label">Verification Mode</span>
                    <strong>1:1 Doctor Match + PAD</strong>
                  </div>
                </div>

                {/* Single-Use Challenge Banner */}
                <div
                  style={{
                    backgroundColor: 'var(--color-bg-subtle, #f1f5f9)',
                    border: '1px solid var(--color-border)',
                    borderRadius: '10px',
                    padding: '12px 14px',
                    marginBottom: '14px',
                  }}
                >
                  <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--color-primary)', textTransform: 'uppercase' }}>
                    Dynamic Liveness Challenge
                  </div>
                  <div style={{ fontSize: '13.5px', fontWeight: 600, marginTop: '3px' }}>{challengePrompt}</div>
                </div>

                {/* Live Camera Preview */}
                <div className="biometric-viewport">
                  <video
                    ref={videoRef}
                    autoPlay
                    muted
                    playsInline
                    className="biometric-viewport__video"
                    aria-label="Live doctor webcam preview for biometric authentication"
                  />
                  {!cameraReady && (
                    <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#94a3b8' }}>
                      <Camera size={40} style={{ opacity: 0.45 }} />
                    </div>
                  )}
                  <div className="biometric-viewport__overlay" aria-hidden="true">
                    <div className={`biometric-oval ${step === 'capturing' || step === 'verifying' ? 'biometric-oval--active' : ''}`} />
                  </div>
                  {(step === 'capturing' || step === 'verifying') && (
                    <div
                      style={{
                        position: 'absolute',
                        bottom: '12px',
                        left: '50%',
                        transform: 'translateX(-50%)',
                        backgroundColor: 'rgba(15, 23, 42, 0.9)',
                        color: '#fff',
                        padding: '7px 14px',
                        borderRadius: '20px',
                        fontSize: '12px',
                        fontWeight: 600,
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {step === 'capturing'
                        ? `Checking liveness (${captureProgress}/${VERIFY_FRAMES})…`
                        : 'Verifying identity against encrypted 512-d template…'}
                    </div>
                  )}
                </div>

                {(step === 'capturing' || step === 'verifying') && (
                  <div className="biometric-progress" style={{ marginBottom: '14px' }}>
                    <div
                      className="biometric-progress__fill"
                      style={{ width: step === 'verifying' ? '92%' : `${(captureProgress / VERIFY_FRAMES) * 75}%` }}
                    />
                  </div>
                )}

                <canvas ref={canvasRef} style={{ display: 'none' }} />

                <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                  <Button
                    variant="primary"
                    size="lg"
                    fullWidth
                    disabled={!cameraReady || step !== 'prompt' || retryCountdown > 0}
                    loading={step === 'capturing' || step === 'verifying'}
                    onClick={handleVerify}
                    icon={ShieldCheck}
                  >
                    {retryCountdown > 0
                      ? `Retry in ${retryCountdown}s`
                      : step === 'capturing'
                      ? 'Checking Liveness…'
                      : step === 'verifying'
                      ? 'Verifying Identity…'
                      : 'Start Live Verification'}
                  </Button>
                  <Button
                    variant="outline"
                    size="md"
                    icon={RefreshCw}
                    disabled={step !== 'prompt'}
                    onClick={handleRetryReset}
                  >
                    Retry / New Challenge
                  </Button>
                  <Button
                    variant="outline"
                    size="md"
                    onClick={() => {
                      sessionStorage.removeItem('face_pending_token');
                      sessionStorage.removeItem('face_challenge_nonce');
                      setHasPendingToken(false);
                      setError(null);
                    }}
                  >
                    Switch Account
                  </Button>
                </div>

                {/* Secure Alternative / Escalation Option (Never weakens MFA) */}
                <div
                  style={{
                    marginTop: '14px',
                    padding: '10px 12px',
                    borderRadius: '8px',
                    backgroundColor: 'var(--color-bg-subtle, #f8fafc)',
                    border: '1px solid var(--color-border)',
                    fontSize: '12px',
                    color: 'var(--color-text-muted)',
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: '8px',
                  }}
                >
                  <ShieldAlert size={16} style={{ flexShrink: 0, marginTop: '2px', color: 'var(--color-warning)' }} />
                  <span>
                    <strong>Camera broken or hardware changed?</strong> Password-only access to patient charts is disabled by policy. Contact a Hospital Administrator to run an audited re-enrollment reset on your doctor account.
                  </span>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
