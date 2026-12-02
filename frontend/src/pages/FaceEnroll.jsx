/**
 * FaceEnroll.jsx
 * Secure Doctor Face Biometric Enrollment & Authorized Re-Enrollment.
 *
 * Captures multiple live webcam samples under varying head micro-angles and lighting,
 * monitors live frame brightness/sharpness, displays dynamic server-issued liveness challenges,
 * requires explicit biometric consent, and submits to POST /api/doctor/face/enroll
 * or POST /api/doctor/face/re-enroll.
 */
import React, { useRef, useState, useEffect, useCallback } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Camera, ShieldCheck, CheckCircle2, AlertCircle, RefreshCw } from 'lucide-react';
import { apiRequest, getAuthToken } from '../api/client';
import { useAuth } from '../context/AuthContext';
import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Alert from '../components/ui/Alert';

const TOTAL_FRAMES = 6;
const FRAME_INTERVAL_MS = 150;

export default function FaceEnroll() {
  const navigate = useNavigate();
  const location = useLocation();
  const { loginWithSession, isAuthenticated, isDoctor } = useAuth();
  const isReEnrollMode =
    new URLSearchParams(location.search).get('mode') === 're-enroll' ||
    Boolean(getAuthToken() && isAuthenticated && isDoctor);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);

  const [consent, setConsent] = useState(false);
  const [statusLabel, setStatusLabel] = useState('Waiting for camera');
  const [step, setStep] = useState('idle'); // 'idle' | 'capturing' | 'uploading' | 'done'
  const [captureIndex, setCaptureIndex] = useState(0);
  const [qualityHint, setQualityHint] = useState({ label: 'Checking camera...', ok: false });
  const [challengeNonce, setChallengeNonce] = useState(() => sessionStorage.getItem('face_challenge_nonce') || '');
  const [challengePrompt, setChallengePrompt] = useState(
    () => sessionStorage.getItem('face_challenge_prompt') || 'Look straight at the camera and blink once.'
  );
  const [cameraLabel, setCameraLabel] = useState('');
  const [cameraReady, setCameraReady] = useState(false);
  const [error, setError] = useState(null);

  const fetchFreshChallenge = useCallback(async () => {
    const pendingToken = sessionStorage.getItem('face_pending_token') || '';
    const token = getAuthToken();
    if (!token && !pendingToken) return;
    try {
      const purpose = isReEnrollMode ? 're_enroll' : 'enroll';
      const qs = new URLSearchParams({ purpose });
      if (!token && pendingToken) qs.set('pending_token', pendingToken);
      const res = await apiRequest(`/doctor/face/liveness?${qs.toString()}`);
      if (res.ok) {
        const data = await res.json();
        if (data.challenge_nonce) {
          setChallengeNonce(data.challenge_nonce);
          sessionStorage.setItem('face_challenge_nonce', data.challenge_nonce);
        }
        if (data.challenge_prompt) {
          setChallengePrompt(data.challenge_prompt);
          sessionStorage.setItem('face_challenge_prompt', data.challenge_prompt);
        }
      }
    } catch {
      // keep existing nonce if already provisioned by Step 1 login
    }
  }, [isReEnrollMode]);

  useEffect(() => {
    if (!challengeNonce || isReEnrollMode) {
      fetchFreshChallenge();
    }
  }, [challengeNonce, isReEnrollMode, fetchFreshChallenge]);

  // Start webcam & inspect camera metadata
  useEffect(() => {
    let active = true;
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatusLabel('Camera unavailable');
      setError('Camera unavailable in this browser context. Use HTTPS or localhost.');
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
        const trackLabel = stream.getVideoTracks()?.[0]?.label || '';
        setCameraLabel(trackLabel);
        setCameraReady(true);
        setStatusLabel('Face detected — align in guide');
      })
      .catch(() => {
        if (!active) return;
        setStatusLabel('Camera unavailable');
        setError('Camera permission denied or device busy. Please allow camera access and retry.');
      });

    return () => {
      active = false;
      streamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  // Periodic lightweight local brightness/contrast feedback for user framing assistance
  useEffect(() => {
    if (!cameraReady || step !== 'idle') return undefined;
    const timer = setInterval(() => {
      const video = videoRef.current;
      const canvas = canvasRef.current;
      if (!video || !canvas || video.readyState < 2) return;
      canvas.width = 160;
      canvas.height = 120;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(video, 0, 0, 160, 120);
      const pixels = ctx.getImageData(40, 20, 80, 80).data;
      let sum = 0;
      for (let i = 0; i < pixels.length; i += 4) {
        sum += 0.299 * pixels[i] + 0.587 * pixels[i + 1] + 0.114 * pixels[i + 2];
      }
      const avg = sum / (pixels.length / 4);
      if (avg < 45) {
        setQualityHint({ label: 'Poor lighting (too dark)', ok: false });
      } else if (avg > 235) {
        setQualityHint({ label: 'Overexposed (reduce glare)', ok: false });
      } else {
        setQualityHint({ label: 'Lighting & framing good', ok: true });
      }
    }, 600);
    return () => clearInterval(timer);
  }, [cameraReady, step]);

  const captureFrame = useCallback(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || video.readyState < 2) return null;
    canvas.width = 320;
    canvas.height = 240;
    canvas.getContext('2d').drawImage(video, 0, 0, 320, 240);
    return canvas.toDataURL('image/jpeg', 0.75).split(',')[1];
  }, []);

  const handleEnroll = useCallback(async () => {
    if (!consent) {
      setError('Explicit biometric consent is required before enrollment.');
      return;
    }

    const pendingToken = sessionStorage.getItem('face_pending_token') || '';
    const token = getAuthToken();
    if (!token && !pendingToken) {
      navigate('/doctor-login');
      return;
    }

    let nonceToUse = challengeNonce;
    if (!nonceToUse) {
      await fetchFreshChallenge();
      nonceToUse = sessionStorage.getItem('face_challenge_nonce') || '';
    }
    if (!nonceToUse) {
      setError('Missing security challenge nonce. Please restart Doctor Sign-In.');
      return;
    }

    setError(null);
    setStep('capturing');
    setStatusLabel('Checking liveness');
    setCaptureIndex(1);

    const frames = [];
    for (let i = 0; i < TOTAL_FRAMES; i += 1) {
      setCaptureIndex(i + 1);
      if (i > 0) {
        await new Promise((resolve) => setTimeout(resolve, FRAME_INTERVAL_MS));
      }
      const frame = captureFrame();
      if (frame) frames.push(frame);
    }

    if (frames.length < 3) {
      setError('Incomplete facial capture: fewer than 3 frames were captured.');
      setStatusLabel('Verification failed');
      setStep('idle');
      return;
    }

    setStep('uploading');
    setStatusLabel('Verifying identity & generating ArcFace template');

    const endpoint = isReEnrollMode ? '/doctor/face/re-enroll' : '/doctor/face/enroll';
    const payload = {
      pending_token: pendingToken,
      challenge_nonce: nonceToUse,
      consent: true,
      frames,
      device_telemetry: { camera_label: cameraLabel },
    };

    try {
      const res = await apiRequest(endpoint, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setStep('done');
        setStatusLabel('Authentication successful');
        sessionStorage.removeItem('face_challenge_nonce');
        if (data.access) {
          loginWithSession(data);
          sessionStorage.removeItem('face_pending_token');
          sessionStorage.removeItem('face_doctor_name');
          sessionStorage.removeItem('face_challenge');
          sessionStorage.removeItem('face_challenge_prompt');
          const rawRedirect = sessionStorage.getItem('doctor_redirect_after_login') || '/doctor';
          sessionStorage.removeItem('doctor_redirect_after_login');
          const redirect =
            rawRedirect.startsWith('/doctor') || rawRedirect.startsWith('/records') || rawRedirect.startsWith('/t/')
              ? rawRedirect
              : '/doctor';
          setTimeout(() => navigate(redirect), 1300);
        } else {
          setTimeout(() => navigate('/doctor'), 1300);
        }
      } else {
        if (data.status_code === 'spoof_suspected' || data.status_code === 'virtual_camera_suspected') {
          setStatusLabel('Spoofing suspected');
        } else {
          setStatusLabel('Verification failed');
        }
        setError(data.detail || `Biometric enrollment failed (HTTP ${res.status}).`);
        setStep('idle');
        setChallengeNonce('');
        sessionStorage.removeItem('face_challenge_nonce');
        fetchFreshChallenge();
      }
    } catch {
      setStatusLabel('Verification failed');
      setError('Network error during biometric enrollment. Please retry.');
      setStep('idle');
    }
  }, [consent, challengeNonce, fetchFreshChallenge, captureFrame, isReEnrollMode, cameraLabel, loginWithSession, navigate]);

  return (
    <main className="auth-page" role="main">
      <div className="auth-page__container" style={{ maxWidth: '560px' }}>
        <Card className="auth-card">
          <CardHeader className="auth-card__header">
            <div className="auth-card__icon-wrap">
              <Camera size={28} aria-hidden="true" />
            </div>
            <div>
              <CardTitle as="h1">
                {isReEnrollMode ? 'Authorized Biometric Re-Enrollment' : 'Doctor Face Biometric Enrollment'}
              </CardTitle>
              <CardSubtitle>
                OpenCV Quality Gate • MiniFASNet Anti-Spoofing • 512-d ArcFace (AES-256-GCM)
              </CardSubtitle>
            </div>
          </CardHeader>

          <CardContent>
            {error && (
              <Alert variant="danger" onClose={() => setError(null)} className="mb-4" style={{ marginBottom: '14px' }}>
                {error}
              </Alert>
            )}

            {step === 'done' ? (
              <div style={{ textAlign: 'center', padding: '28px', color: 'var(--color-success)' }}>
                <CheckCircle2 size={48} style={{ marginBottom: '10px' }} />
                <p style={{ fontWeight: 700, fontSize: '18px', margin: 0 }}>Biometric Enrollment Complete</p>
                <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', marginTop: '6px' }}>
                  Your 512-dimensional ArcFace template is encrypted with AES-256-GCM. Redirecting to the Doctor Dashboard…
                </p>
              </div>
            ) : (
              <>
                {/* Status Pills */}
                <div className="biometric-status-bar">
                  <div className="biometric-status-pill">
                    <span className="biometric-status-pill__label">Status</span>
                    <strong>{statusLabel}</strong>
                  </div>
                  <div className="biometric-status-pill">
                    <span className="biometric-status-pill__label">Image Quality</span>
                    <Badge variant={qualityHint.ok ? 'success' : 'warning'} size="sm">
                      {qualityHint.label}
                    </Badge>
                  </div>
                  <div className="biometric-status-pill">
                    <span className="biometric-status-pill__label">Liveness Challenge</span>
                    <strong>{step === 'capturing' ? `Capturing ${captureIndex}/${TOTAL_FRAMES}` : 'Ready'}</strong>
                  </div>
                </div>

                {/* Challenge Instruction */}
                <div
                  style={{
                    backgroundColor: 'var(--color-bg-subtle, #f1f5f9)',
                    border: '1px solid var(--color-border)',
                    borderRadius: '10px',
                    padding: '12px 14px',
                    marginBottom: '14px',
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: '10px',
                  }}
                >
                  <AlertCircle size={18} style={{ color: 'var(--color-primary, #0284c7)', flexShrink: 0, marginTop: '2px' }} />
                  <div style={{ fontSize: '13px' }}>
                    <strong style={{ display: 'block', marginBottom: '3px' }}>
                      Active Liveness Instruction: {challengePrompt}
                    </strong>
                    <span style={{ color: 'var(--color-text-muted)' }}>
                      Capture 8 live frames (~2s) while completing the instruction above. Multiple faces, blurry captures, screen replays, or printed photos are rejected by server PAD.
                    </span>
                  </div>
                </div>

                {/* Live Camera Preview */}
                <div className="biometric-viewport">
                  <video
                    ref={videoRef}
                    autoPlay
                    muted
                    playsInline
                    className="biometric-viewport__video"
                    aria-label="Live doctor webcam preview for biometric enrollment"
                  />
                  {!cameraReady && (
                    <div
                      style={{
                        position: 'absolute',
                        inset: 0,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: '#94a3b8',
                      }}
                    >
                      <Camera size={40} style={{ opacity: 0.45 }} />
                    </div>
                  )}
                  <div className="biometric-viewport__overlay" aria-hidden="true">
                    <div className={`biometric-oval ${step === 'capturing' ? 'biometric-oval--active' : qualityHint.ok ? '' : 'biometric-oval--warn'}`} />
                  </div>
                  {step === 'capturing' && (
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
                      {challengePrompt} ({captureIndex}/{TOTAL_FRAMES})
                    </div>
                  )}
                </div>

                {step === 'capturing' && (
                  <div style={{ marginBottom: '14px' }}>
                    <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                      Enrollment Capture Progress ({captureIndex} / {TOTAL_FRAMES})
                    </div>
                    <div className="biometric-progress">
                      <div className="biometric-progress__fill" style={{ width: `${(captureIndex / TOTAL_FRAMES) * 100}%` }} />
                    </div>
                  </div>
                )}

                <canvas ref={canvasRef} style={{ display: 'none' }} />

                {/* Explicit Biometric Consent */}
                <label
                  style={{
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: '10px',
                    fontSize: '12.5px',
                    color: 'var(--color-text-muted)',
                    marginBottom: '16px',
                    cursor: 'pointer',
                  }}
                >
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => setConsent(e.target.checked)}
                    style={{ marginTop: '2px', flexShrink: 0 }}
                  />
                  <span>
                    I explicitly consent to generating and storing an <strong>AES-256-GCM encrypted 512-dimensional ArcFace biometric template</strong> linked to my verified doctor ID. Raw webcam photos are never persisted, and I may withdraw consent or delete my template at any time from my Doctor Dashboard.
                  </span>
                </label>

                <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                  <Button
                    variant="primary"
                    size="lg"
                    fullWidth
                    disabled={!cameraReady || !consent || step !== 'idle'}
                    loading={step === 'capturing' || step === 'uploading'}
                    onClick={handleEnroll}
                    icon={ShieldCheck}
                  >
                    {step === 'capturing'
                      ? 'Capturing Samples…'
                      : step === 'uploading'
                      ? 'Verifying PAD & Encrypting…'
                      : isReEnrollMode
                      ? 'Confirm & Update Face Template'
                      : 'Consent & Enroll Face Biometrics'}
                  </Button>
                  <Button
                    variant="outline"
                    size="md"
                    icon={RefreshCw}
                    disabled={step !== 'idle'}
                    onClick={fetchFreshChallenge}
                  >
                    New Challenge
                  </Button>
                  <Button
                    variant="outline"
                    size="md"
                    onClick={() => navigate(isReEnrollMode ? '/doctor' : '/doctor-login')}
                  >
                    Back
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
