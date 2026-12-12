import React, { useEffect, useState } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import {
  Stethoscope,
  Search,
  Clock,
  ShieldCheck,
  ShieldAlert,
  AlertCircle,
  FileText,
  Pill,
  Plus,
  CheckCircle2,
  User,
  Heart,
  ExternalLink,
  Camera,
  RefreshCw,
  Copy,
  Check,
  Bot,
  Send,
  X,
} from 'lucide-react';
import { apiRequest, getAuthenticatedDownloadUrl } from '../api/client';
import { useAuth } from '../context/AuthContext';
import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';
import ProtectedImage from '../components/ui/ProtectedImage';
import EmailVerificationBanner from '../components/EmailVerificationBanner';

export default function DoctorDashboard() {
  const { token: urlToken } = useParams();
  const navigate = useNavigate();
  const { user, refreshDoctorStatus, logout } = useAuth();

  const [doctorProfile, setDoctorProfile] = useState(null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [bioStatus, setBioStatus] = useState(null);
  const [showBioPanel, setShowBioPanel] = useState(false);
  const [bioActionMsg, setBioActionMsg] = useState(null);
  const [bioBusy, setBioBusy] = useState(false);

  const [tagToken, setTagToken] = useState(urlToken || '');
  const [copiedNfcId, setCopiedNfcId] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [chatMessages, setChatMessages] = useState([]);
  const [chatInput, setChatInput] = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState(null);
  const [chatModel, setChatModel] = useState('');
  const [chatPatientKey, setChatPatientKey] = useState(null);
  const [purpose, setPurpose] = useState('treatment');
  const [scanDocType, setScanDocType] = useState('clinical_scan');
  const [scanTitle, setScanTitle] = useState('');
  const [scanNotes, setScanNotes] = useState('');
  const [scanFile, setScanFile] = useState(null);
  const [scanUploading, setScanUploading] = useState(false);
  const [scanMsg, setScanMsg] = useState(null);

  const [patientChart, setPatientChart] = useState(null);
  const [sessionExpiresAt, setSessionExpiresAt] = useState(null);
  const [remainingSeconds, setRemainingSeconds] = useState(0);
  const [loadingChart, setLoadingChart] = useState(false);
  const [chartError, setChartError] = useState(null);
  const [activeTab, setActiveTab] = useState('overview'); // 'overview' | 'documents' | 'checkup' | 'verify'

  // Today's Checkup Form
  const [consultationType, setConsultationType] = useState('CONSULTATION');
  const [symptoms, setSymptoms] = useState('');
  const [diagnosis, setDiagnosis] = useState('');
  const [treatment, setTreatment] = useState('');
  const [notes, setNotes] = useState('');
  const [prescriptions, setPrescriptions] = useState([{ drug: '', dose: '', frequency: '', duration: '' }]);
  const [focusedMedIdx, setFocusedMedIdx] = useState(null);
  const [orderedXrays, setOrderedXrays] = useState([]);
  const [visitSaving, setVisitSaving] = useState(false);
  const [visitMsg, setVisitMsg] = useState(null);
  const [suggestedAllergies, setSuggestedAllergies] = useState([]);
  const [allergyStatusMsg, setAllergyStatusMsg] = useState(null);

  useEffect(() => {
    let active = true;
    async function loadDoctorProfile() {
      setProfileLoading(true);
      try {
        await refreshDoctorStatus();
        const [res, bioRes] = await Promise.all([
          apiRequest('/doctor/profile/'),
          apiRequest('/doctor/face/status'),
        ]);
        if (active && res.ok) {
          setDoctorProfile(await res.json());
        }
        if (active && bioRes.ok) {
          setBioStatus(await bioRes.json());
        }
      } catch {
        // ignore network check failure
      } finally {
        if (active) setProfileLoading(false);
      }
    }
    loadDoctorProfile();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (urlToken) setTagToken(urlToken);
  }, [urlToken]);

  // Live expiry countdown for active AccessSession
  useEffect(() => {
    if (!sessionExpiresAt) {
      setRemainingSeconds(0);
      return;
    }
    const tick = () => {
      const diff = Math.max(0, Math.floor((new Date(sessionExpiresAt).getTime() - Date.now()) / 1000));
      setRemainingSeconds(diff);
    };
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [sessionExpiresAt]);

  const formatCountdown = (secs) => {
    const mins = Math.floor(secs / 60);
    const rem = secs % 60;
    return `${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
  };

  const copyNfcId = () => {
    const val = patientChart?.patient?.nfc_id || tagToken.trim();
    if (!val) return;
    navigator.clipboard.writeText(val);
    setCopiedNfcId(true);
    setTimeout(() => setCopiedNfcId(false), 2000);
  };

  useEffect(() => {
    const pid = patientChart?.patient?.id || null;
    if (pid !== chatPatientKey) {
      setChatMessages([]);
      setChatError(null);
      setChatPatientKey(pid);
    }
  }, [patientChart?.patient?.id, chatPatientKey]);

  const sendDoctorChat = async (promptText = '') => {
    const targetId = patientChart?.patient?.nfc_id || patientChart?.patient?.tag_token || tagToken.trim();
    if (!targetId || chatLoading) return;
    const trimmed = promptText.trim();
    const historyToSend = chatMessages.map((m) => ({ role: m.role, content: m.content }));
    if (trimmed) {
      setChatMessages((prev) => [...prev, { role: 'user', content: trimmed }]);
      setChatInput('');
    } else if (chatMessages.length === 0) {
      setChatMessages([{ role: 'user', content: 'Summarize all details about this patient.' }]);
    }
    setChatLoading(true);
    setChatError(null);
    try {
      const res = await apiRequest(`/doctor/patients/${encodeURIComponent(targetId)}/ai-chat/`, {
        method: 'POST',
        body: JSON.stringify({
          message: trimmed,
          history: historyToSend,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChatError(data.detail || `NVIDIA NIM error (HTTP ${res.status}).`);
        return;
      }
      if (data.model) setChatModel(data.model);
      setChatMessages((prev) => [...prev, { role: 'assistant', content: data.reply }]);
    } catch {
      setChatError('Network error contacting NVIDIA NIM patient assistant.');
    } finally {
      setChatLoading(false);
    }
  };

  const handleToggleChat = () => {
    const nextOpen = !chatOpen;
    setChatOpen(nextOpen);
    if (nextOpen && patientChart && !sessionExpired && chatMessages.length === 0 && !chatLoading) {
      sendDoctorChat('');
    }
  };

  const handleOpenPatientAccess = async (e) => {
    if (e) e.preventDefault();
    const cleanToken = tagToken.trim();
    if (!cleanToken) {
      setChartError('Enter or tap a patient HealthTag token.');
      return;
    }
    setLoadingChart(true);
    setChartError(null);
    setVisitMsg(null);
    setSuggestedAllergies([]);
    setAllergyStatusMsg(null);
    setConsultationType(purpose === 'emergency' ? 'EMERGENCY_TRIAGE' : purpose === 'follow-up' ? 'FOLLOW_UP' : 'CONSULTATION');
    setOrderedXrays([]);
    try {
      const res = await apiRequest(`/doctor/patients/${encodeURIComponent(cleanToken)}/?purpose=${encodeURIComponent(purpose)}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChartError(data.detail || `Unable to open patient session (HTTP ${res.status}).`);
        return;
      }
      setPatientChart(data);
      setSessionExpiresAt(data.session?.expires_at || null);
      setActiveTab('overview');
    } catch {
      setChartError('Network error opening patient access session.');
    } finally {
      setLoadingChart(false);
    }
  };

  const handleScanAllergyKeywords = async () => {
    if (!notes.trim() || !tagToken.trim()) return;
    setAllergyStatusMsg(null);
    const res = await apiRequest(`/doctor/patients/${encodeURIComponent(tagToken.trim())}/allergies/`, {
      method: 'POST',
      body: JSON.stringify({ note: notes, suggest_only: true }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      setSuggestedAllergies(data.suggested_allergies || []);
      if (!data.suggested_allergies?.length) {
        setAllergyStatusMsg('No allergy keywords detected in clinical notes.');
      }
    }
  };

  const handleApproveAllergy = async (name) => {
    if (!name.trim() || !tagToken.trim()) return;
    const res = await apiRequest(`/doctor/patients/${encodeURIComponent(tagToken.trim())}/allergies/`, {
      method: 'POST',
      body: JSON.stringify({ name: name.trim() }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      setSuggestedAllergies((prev) => prev.filter((item) => item !== name));
      setAllergyStatusMsg(`Approved '${name}' (doctor-added) and sent to patient for confirmation.`);
      if (data.allergy) {
        setPatientChart((prev) => prev ? { ...prev, allergies: [data.allergy, ...(prev.allergies || [])] } : prev);
      }
    } else {
      setAllergyStatusMsg(data.detail || 'Could not add allergy.');
    }
  };

  const handleSaveVisit = async (e) => {
    e.preventDefault();
    setChartError(null);
    setVisitMsg(null);
    if (!diagnosis.trim() || !symptoms.trim()) {
      setChartError('Both symptoms and diagnosis are required.');
      return;
    }
    setVisitSaving(true);
    try {
      const cleanedRx = prescriptions.filter((r) => r.drug.trim());
      const res = await apiRequest(`/doctor/patients/${encodeURIComponent(tagToken.trim())}/visits/`, {
        method: 'POST',
        body: JSON.stringify({
          consultation_type: consultationType,
          symptoms: symptoms.trim(),
          diagnosis: diagnosis.trim(),
          treatment: treatment.trim(),
          notes: notes.trim(),
          prescriptions: cleanedRx,
          ordered_xrays: orderedXrays,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChartError(data.detail || data.diagnosis?.[0] || data.symptoms?.[0] || 'Failed to save visit.');
        return;
      }
      setSuggestedAllergies(data.suggested_allergies || []);
      setVisitMsg(`Checkup #${data.visit.id} completed and queued for Receptionist Desk to verify patient and generate bill.`);
      setPatientChart((prev) => prev ? {
        ...prev,
        last_checkup: data.visit,
        visits: [data.visit, ...(prev.visits || [])],
      } : prev);
    } catch {
      setChartError('Network error saving clinical visit.');
    } finally {
      setVisitSaving(false);
    }
  };

  const handleUploadDoctorScan = async (e) => {
    e.preventDefault();
    if (!scanFile || !tagToken.trim()) {
      setChartError('Select a PDF, JPG, or PNG scan file to upload.');
      return;
    }
    setScanUploading(true);
    setScanMsg(null);
    setChartError(null);
    try {
      const fd = new FormData();
      fd.append('file', scanFile);
      fd.append('doc_type', scanDocType);
      if (scanTitle.trim()) fd.append('title', scanTitle.trim());
      if (scanNotes.trim()) fd.append('notes', scanNotes.trim());

      const res = await apiRequest(`/doctor/patients/${encodeURIComponent(tagToken.trim())}/documents/`, {
        method: 'POST',
        body: fd,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChartError(data.detail || 'Failed to upload scanned document.');
        return;
      }
      setPatientChart((prev) =>
        prev ? { ...prev, scanned_documents: [data, ...(prev.scanned_documents || [])] } : prev
      );
      setScanMsg(`Scan "${data.title || data.file_name}" uploaded and synced to the patient portal.`);
      setScanTitle('');
      setScanNotes('');
      setScanFile(null);
    } catch {
      setChartError('Network error uploading scanned document.');
    } finally {
      setScanUploading(false);
    }
  };

  const handleDeleteTemplate = async (withdrawConsent = false) => {
    setBioBusy(true);
    setBioActionMsg(null);
    setChartError(null);
    try {
      const url = withdrawConsent ? '/doctor/face/consent' : '/doctor/face/template';
      const opts = withdrawConsent
        ? { method: 'POST', body: JSON.stringify({ action: 'withdraw' }) }
        : { method: 'DELETE' };
      const res = await apiRequest(url, opts);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChartError(data.detail || 'Biometric update failed.');
        return;
      }
      setBioActionMsg(data.detail);
      const stRes = await apiRequest('/doctor/face/status');
      if (stRes.ok) setBioStatus(await stRes.json());
      if (withdrawConsent) {
        setTimeout(async () => {
          await logout();
          navigate('/doctor-login');
        }, 1200);
      }
    } catch {
      setChartError('Network error updating biometric profile.');
    } finally {
      setBioBusy(false);
    }
  };

  const isDoctorApproved = doctorProfile
    ? Boolean(doctorProfile.is_verified && doctorProfile.licence_verified)
    : Boolean(user?.is_verified);

  if (profileLoading) {
    return (
      <main className="dashboard-page" role="main">
        <div className="dashboard-page__container">
          <p>Loading Authorized Doctor Portal...</p>
        </div>
      </main>
    );
  }

  if (!isDoctorApproved) {
    return (
      <main className="dashboard-page" role="main">
        <div className="dashboard-page__container" style={{ maxWidth: '640px' }}>
          <Card variant="restricted">
            <CardHeader>
              <CardTitle as="h1" icon={ShieldAlert}>
                Waiting for Admin Approval
              </CardTitle>
              <CardSubtitle>
                Medical licence verification and administrator approval are required before viewing patient records.
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              <Alert variant="warning">
                Your physician account is currently pending administrator review and licence verification. Patient charts, clinical forms, and billing actions remain blocked until approved.
              </Alert>
              <Link to="/" className="ui-btn ui-btn--secondary ui-btn--md" style={{ marginTop: '12px' }}>
                Return Home
              </Link>
            </CardContent>
          </Card>
        </div>
      </main>
    );
  }

  const sessionExpired = Boolean(patientChart && remainingSeconds <= 0);

  return (
    <main className="dashboard-page" role="main">
      <div className="dashboard-page__container">
        <div className="dashboard-page__header">
          <div>
            <h1 className="dashboard-page__title">
              <Stethoscope size={28} className="text-primary" aria-hidden="true" />
              <span>Authorized Doctor Dashboard</span>
            </h1>
            <p className="dashboard-page__subtitle">
              Signed in with two-step verification as <strong>Dr. {user?.last_name || user?.username}</strong>. Every chart access opens a time-limited, purpose-logged session.
            </p>
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            {patientChart && !sessionExpired && (
              <Badge variant={remainingSeconds < 300 ? 'warning' : 'success'} icon={Clock}>
                Session Expires In: {formatCountdown(remainingSeconds)} ({patientChart.session?.purpose})
              </Badge>
            )}
            <Button
              type="button"
              variant={showBioPanel ? 'primary' : 'outline'}
              size="sm"
              icon={Camera}
              onClick={() => setShowBioPanel((v) => !v)}
            >
              Biometric Security
            </Button>
          </div>
        </div>

        <EmailVerificationBanner />

        {showBioPanel && (
          <Card style={{ marginBottom: '16px' }}>
            <CardHeader>
              <CardTitle as="h2" icon={ShieldCheck}>
                Biometric Authentication &amp; Consent Management
              </CardTitle>
              <CardSubtitle>
                ArcFace 512-d encrypted template (AES-256-GCM {bioStatus?.encryption_key_version || 'v1'}) • No raw images stored
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              {bioActionMsg && (
                <Alert variant="success" onClose={() => setBioActionMsg(null)} style={{ marginBottom: '12px' }}>
                  {bioActionMsg}
                </Alert>
              )}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '10px', marginBottom: '14px' }}>
                <div style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Enrollment Status</div>
                  <Badge variant={bioStatus?.enrollment_status === 'enrolled' ? 'success' : 'warning'} size="sm">
                    {bioStatus?.enrollment_status || 'unknown'}
                  </Badge>
                </div>
                <div style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Consent Status</div>
                  <Badge variant={bioStatus?.consent_status === 'granted' ? 'success' : 'emergency'} size="sm">
                    {bioStatus?.consent_status || 'unknown'}
                  </Badge>
                </div>
                <div style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Model &amp; Protection</div>
                  <strong style={{ fontSize: '13px' }}>{bioStatus?.model_name || 'ArcFace'} ({bioStatus?.embedding_dim || 512}-d)</strong>
                </div>
                <div style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--color-border)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Last Verified</div>
                  <strong style={{ fontSize: '13px' }}>
                    {bioStatus?.last_verified_at ? new Date(bioStatus.last_verified_at).toLocaleString() : 'Current session'}
                  </strong>
                </div>
              </div>

              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '14px' }}>
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  icon={RefreshCw}
                  onClick={() => navigate('/doctor-face-enroll?mode=re-enroll')}
                >
                  Authorized Re-Enroll
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  icon={Trash2}
                  loading={bioBusy}
                  onClick={() => handleDeleteTemplate(false)}
                >
                  Delete Face Template
                </Button>
                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  icon={ShieldAlert}
                  loading={bioBusy}
                  onClick={() => handleDeleteTemplate(true)}
                >
                  Withdraw Consent &amp; Wipe Biometrics
                </Button>
              </div>

              {bioStatus?.recent_events?.length > 0 && (
                <div className="table-responsive">
                  <table className="clinical-table">
                    <thead>
                      <tr>
                        <th>Event</th>
                        <th>Verification</th>
                        <th>Liveness / PAD</th>
                        <th>Time</th>
                      </tr>
                    </thead>
                    <tbody>
                      {bioStatus.recent_events.slice(0, 6).map((evt) => (
                        <tr key={evt.id}>
                          <td><strong>{evt.event_type}</strong></td>
                          <td>{evt.verification_status}</td>
                          <td>{evt.liveness_status}</td>
                          <td>{new Date(evt.timestamp).toLocaleString()}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {chartError && (
          <Alert variant="danger" onClose={() => setChartError(null)} className="mb-4" style={{ marginBottom: '16px' }}>
            {chartError}
          </Alert>
        )}

        {/* Purpose Selection & Patient Token Opener */}
        <Card style={{ marginBottom: '16px' }}>
          <CardHeader>
            <CardTitle as="h2" icon={Search}>
              Open Patient Session (Purpose Required)
            </CardTitle>
            <CardSubtitle>
              Select clinical purpose before accessing patient chart, documents, and recording today&apos;s checkup.
            </CardSubtitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleOpenPatientAccess} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '10px', alignItems: 'end' }}>
              <Input
                label="Patient NFC ID"
                required
                value={tagToken}
                onChange={(e) => setTagToken(e.target.value)}
                placeholder="Enter NFC ID (e.g. RAM-0001 or HealthTag token)"
              />
              <Input
                as="select"
                label="Purpose of Access"
                value={purpose}
                onChange={(e) => setPurpose(e.target.value)}
              >
                <option value="treatment">Treatment</option>
                <option value="emergency">Emergency</option>
                <option value="follow-up">Follow-Up</option>
              </Input>
              <Button type="submit" variant="primary" size="md" loading={loadingChart} icon={ShieldCheck}>
                {patientChart && !sessionExpired ? 'Re-Open Session (60m)' : 'Open Patient View (60m)'}
              </Button>
            </form>
          </CardContent>
        </Card>

        {sessionExpired && (
          <Alert variant="warning" title="Access Session Expired" style={{ marginBottom: '16px' }}>
            Your 60-minute access window has expired. Select a purpose above and re-open the session to continue clinical updates.
          </Alert>
        )}

        {patientChart && !sessionExpired && (
          <>
            {/* Feature Switcher Tabs */}
            <div className="dashboard-tabs" role="tablist" style={{ flexWrap: 'wrap' }}>
              {[
                { id: 'overview', label: 'Patient & Last Checkup', icon: User },
                { id: 'documents', label: `Scanned Documents (${patientChart.scanned_documents?.length || 0})`, icon: FileText },
                { id: 'checkup', label: "Today's Checkup", icon: Pill },
              ].map((t) => {
                const TabIcon = t.icon;
                return (
                  <button
                    key={t.id}
                    type="button"
                    role="tab"
                    aria-selected={activeTab === t.id}
                    onClick={() => setActiveTab(t.id)}
                    className={`dashboard-tab ${activeTab === t.id ? 'is-active' : ''}`}
                    style={{ padding: '10px 12px' }}
                  >
                    <TabIcon size={15} aria-hidden="true" />
                    <span>{t.label}</span>
                  </button>
                );
              })}
            </div>

            {/* Tab 1: Patient Identity, Last Checkup & Allergies */}
            {activeTab === 'overview' && (
              <div style={{ display: 'grid', gap: '16px' }}>
                <Card>
                  <CardContent style={{ display: 'flex', gap: '16px', alignItems: 'center', flexWrap: 'wrap', paddingTop: '18px' }}>
                    <div style={{ width: '92px', height: '92px', borderRadius: '12px', overflow: 'hidden', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)', flexShrink: 0 }}>
                      {patientChart.patient?.photo ? (
                        <ProtectedImage
                          src={patientChart.patient.photo}
                          alt={patientChart.patient.name}
                          style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                        />
                      ) : (
                        <div style={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--color-text-muted)' }}>
                          <User size={30} />
                        </div>
                      )}
                    </div>
                    <div style={{ flex: 1, minWidth: '200px' }}>
                      <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', textTransform: 'uppercase' }}>
                        Doctor-Only Patient Identity
                      </div>
                      <h2 style={{ margin: '2px 0 6px', fontSize: '1.35rem' }}>{patientChart.patient?.name}</h2>
                      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                        {(patientChart.patient?.nfc_id || tagToken.trim()) && (
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '3px 10px', borderRadius: '999px', backgroundColor: '#F1F5F9', border: '1px solid #CBD5E1', fontSize: '12px', color: '#334155', fontWeight: 700 }}>
                            <span>NFC ID: <code>{patientChart.patient?.nfc_id || tagToken.trim()}</code></span>
                            <button
                              type="button"
                              onClick={copyNfcId}
                              style={{ background: '#FFFFFF', border: '1px solid #CBD5E1', borderRadius: '999px', cursor: 'pointer', padding: '2px 8px', display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '11px', fontWeight: 700, color: '#0369A1' }}
                              aria-label="Copy patient NFC ID"
                            >
                              {copiedNfcId ? <Check size={12} /> : <Copy size={12} />}
                              <span>{copiedNfcId ? 'Copied' : 'Copy'}</span>
                            </button>
                          </span>
                        )}
                        <Badge variant="emergency" icon={Heart} size="sm">
                          Blood Group: {patientChart.patient?.blood_group || 'UNKNOWN'}
                        </Badge>
                        <Badge variant={patientChart.patient?.blood_group_verification_status === 'document-verified' ? 'success' : 'warning'} size="sm">
                          {patientChart.patient?.blood_group_verification_status || 'self-reported'}
                        </Badge>
                        {patientChart.patient?.height_cm != null && (
                          <Badge variant="neutral" size="sm">
                            Height: {patientChart.patient.height_cm} cm ({patientChart.patient.height_verification_status || 'self-reported'})
                          </Badge>
                        )}
                        {patientChart.patient?.weight_kg != null && (
                          <Badge variant="neutral" size="sm">
                            Weight: {patientChart.patient.weight_kg} kg ({patientChart.patient.weight_verification_status || 'self-reported'})
                          </Badge>
                        )}
                      </div>
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle as="h3" icon={Stethoscope}>Last Checkup Details</CardTitle>
                  </CardHeader>
                  <CardContent>
                    {!patientChart.last_checkup ? (
                      <p style={{ margin: 0, color: 'var(--color-text-muted)' }}>No prior clinical checkup recorded.</p>
                    ) : (
                      <div style={{ display: 'grid', gap: '8px', fontSize: '14px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '6px' }}>
                          <strong>{patientChart.last_checkup.diagnosis}</strong>
                          <span style={{ color: 'var(--color-text-muted)', fontSize: '12px' }}>
                            {new Date(patientChart.last_checkup.visit_date).toLocaleDateString()} &bull; {patientChart.last_checkup.doctor_name}
                          </span>
                        </div>
                        {patientChart.last_checkup.symptoms && (
                          <div><strong>Symptoms:</strong> {patientChart.last_checkup.symptoms}</div>
                        )}
                        <div><strong>Treatment:</strong> {patientChart.last_checkup.treatment || 'Standard care'}</div>
                        {patientChart.last_checkup.prescriptions?.length > 0 && (
                          <div>
                            <strong>Prescriptions:</strong>
                            <ul style={{ margin: '4px 0 0 18px' }}>
                              {patientChart.last_checkup.prescriptions.map((rx) => (
                                <li key={rx.id}>{rx.drug} — {rx.dose} ({rx.frequency}, {rx.duration})</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    )}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle as="h3" icon={AlertCircle}>Allergies ({patientChart.allergies?.length || 0})</CardTitle>
                  </CardHeader>
                  <CardContent>
                    {(!patientChart.allergies || patientChart.allergies.length === 0) ? (
                      <p style={{ margin: 0, color: 'var(--color-text-muted)' }}>No documented allergies.</p>
                    ) : (
                      <div style={{ display: 'grid', gap: '8px' }}>
                        {patientChart.allergies.map((alg) => (
                          <div key={alg.id} style={{ padding: '8px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                            <div>
                              <strong>{alg.name}</strong>
                              {alg.document_title && (
                                <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                                  Source: {alg.document_title}
                                </div>
                              )}
                            </div>
                            <div style={{ display: 'flex', gap: '6px' }}>
                              <Badge variant={alg.source_label === 'document-verified' ? 'success' : alg.source_label === 'self-reported' ? 'neutral' : 'primary'} size="sm">{alg.source_label}</Badge>
                              <Badge variant={alg.status === 'confirmed' ? 'success' : 'warning'} size="sm">{alg.status}</Badge>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle as="h3" icon={FileText}>
                      Patient-Reported Medical History ({patientChart.medical_records?.length || 0})
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    {(!patientChart.medical_records || patientChart.medical_records.length === 0) ? (
                      <p style={{ margin: 0, color: 'var(--color-text-muted)' }}>No patient-reported medical records found.</p>
                    ) : (
                      <div style={{ display: 'grid', gap: '10px' }}>
                        {patientChart.medical_records.map((rec) => (
                          <div key={rec.id} style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'grid', gap: '4px', fontSize: '13px' }}>
                            {rec.conditions && <div><strong>Conditions:</strong> {rec.conditions}</div>}
                            {rec.allergies && <div><strong>Allergies:</strong> <span style={{ color: '#dc2626', fontWeight: 600 }}>{rec.allergies}</span></div>}
                            {rec.medications && <div><strong>Medications:</strong> {rec.medications}</div>}
                            {rec.past_surgeries && <div><strong>Past Surgeries:</strong> {rec.past_surgeries}</div>}
                            {rec.notes && <div style={{ color: 'var(--color-text-muted)' }}><strong>Notes:</strong> {rec.notes}</div>}
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            )}

            {/* Tab 2: Scanned Documents & Doctor Scanner Upload */}
            {activeTab === 'documents' && (
              <Card>
                <CardHeader>
                  <CardTitle as="h3" icon={FileText}>Scanned &amp; Uploaded Patient Documents</CardTitle>
                  <CardSubtitle>
                    Upload diagnostic scans, imaging, or lab reports directly into the patient&apos;s chart and Patient Portal.
                  </CardSubtitle>
                </CardHeader>
                <CardContent>
                  {scanMsg && <Alert variant="success" onClose={() => setScanMsg(null)} style={{ marginBottom: '12px' }}>{scanMsg}</Alert>}
                  <form
                    onSubmit={handleUploadDoctorScan}
                    style={{
                      padding: '12px',
                      borderRadius: '10px',
                      border: '1px dashed var(--color-border)',
                      background: 'var(--color-bg-subtle)',
                      marginBottom: '16px',
                      display: 'grid',
                      gap: '10px',
                    }}
                  >
                    <strong style={{ fontSize: '13px' }}>Upload Scanner / Clinical Report (PDF, JPG, PNG — max 5 MB)</strong>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '10px', alignItems: 'end' }}>
                      <Input as="select" label="Scan Type" value={scanDocType} onChange={(e) => setScanDocType(e.target.value)}>
                        <option value="clinical_scan">Imaging / Clinical Scan</option>
                        <option value="lab_report">Lab Report</option>
                        <option value="prescription_scan">Prescription Scan</option>
                        <option value="discharge_summary">Discharge Summary</option>
                      </Input>
                      <Input
                        label="Scan Title"
                        placeholder="e.g. Chest X-Ray / CBC Scan"
                        value={scanTitle}
                        onChange={(e) => setScanTitle(e.target.value)}
                      />
                      <div>
                        <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, marginBottom: '4px' }}>Scan File</label>
                        <input
                          type="file"
                          accept=".pdf,.jpg,.jpeg,.png"
                          onChange={(e) => setScanFile(e.target.files?.[0] || null)}
                        />
                      </div>
                    </div>
                    <Input
                      label="Findings / Notes (Visible to Patient)"
                      placeholder="e.g. Clear lung fields; follow up in 2 weeks"
                      value={scanNotes}
                      onChange={(e) => setScanNotes(e.target.value)}
                    />
                    <div>
                      <Button type="submit" variant="primary" size="sm" loading={scanUploading} icon={Plus}>
                        Upload Scan to Patient Record
                      </Button>
                    </div>
                  </form>

                  {(!patientChart.scanned_documents || patientChart.scanned_documents.length === 0) ? (
                    <p style={{ margin: 0, color: 'var(--color-text-muted)' }}>No uploaded documents found for this patient.</p>
                  ) : (
                    <div style={{ display: 'grid', gap: '10px' }}>
                      {patientChart.scanned_documents.map((doc) => (
                        <div key={doc.id} style={{ padding: '12px', borderRadius: '10px', border: '1px solid var(--color-border)', display: 'grid', gap: '8px' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
                            <div>
                              <strong>{doc.title || doc.file_name}</strong>
                              <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                                Source: {doc.doc_type} &bull; Date: {new Date(doc.verified_at || doc.uploaded_at).toLocaleDateString()}
                              </div>
                            </div>
                            <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                              <Badge variant={doc.verification_status === 'document-verified' ? 'success' : 'warning'} size="sm">
                                {doc.verification_status}
                              </Badge>
                              <a href={getAuthenticatedDownloadUrl(doc.download_url)} target="_blank" rel="noreferrer" className="ui-btn ui-btn--outline ui-btn--sm">
                                <ExternalLink size={13} /> Open
                              </a>
                            </div>
                          </div>
                          {(doc.detected_allergies?.length > 0 || doc.highlighted_diseases?.length > 0 || doc.detected_medications?.length > 0) && (
                            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', fontSize: '12px' }}>
                              {doc.detected_allergies?.length > 0 && (
                                <Badge variant="danger" size="sm">
                                  Allergies: {doc.detected_allergies.join(', ')}
                                </Badge>
                              )}
                              {doc.highlighted_diseases?.length > 0 && (
                                <Badge variant="warning" size="sm">
                                  Conditions: {doc.highlighted_diseases.join(', ')}
                                </Badge>
                              )}
                              {doc.detected_medications?.length > 0 && (
                                <Badge variant="neutral" size="sm">
                                  Medications: {doc.detected_medications.join(', ')}
                                </Badge>
                              )}
                            </div>
                          )}
                          {doc.ai_summary && (
                            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', background: 'var(--color-bg-subtle)', padding: '8px 10px', borderRadius: '6px' }}>
                              {doc.ai_summary}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            )}

            {/* Tab 3: Today's Checkup Form */}
            {activeTab === 'checkup' && (
              <Card>
                <CardHeader>
                  <CardTitle as="h3" icon={Pill}>Today&apos;s Checkup &amp; Prescriptions</CardTitle>
                  <CardSubtitle>
                    Complete clinical checkup, medicines, and X-ray orders; Receptionist Desk handles verification, fixed pricing, and billing.
                  </CardSubtitle>
                </CardHeader>
                <CardContent>
                  {visitMsg && <Alert variant="success" style={{ marginBottom: '12px' }}>{visitMsg}</Alert>}
                  <form onSubmit={handleSaveVisit} style={{ display: 'grid', gap: '12px' }}>
                    <Input
                      as="select"
                      label="Consultation Type"
                      value={consultationType}
                      onChange={(e) => setConsultationType(e.target.value)}
                    >
                      {(patientChart.clinical_options?.consultations?.length > 0
                        ? patientChart.clinical_options.consultations
                        : [
                          { code: 'CONSULTATION', label: 'Doctor Consultation (Outpatient)' },
                          { code: 'FOLLOW_UP', label: 'Doctor Follow-Up Consultation' },
                          { code: 'EMERGENCY_TRIAGE', label: 'Doctor Emergency Consultation' },
                        ]
                      ).map((c) => (
                        <option key={c.code} value={c.code}>{c.label}</option>
                      ))}
                    </Input>
                    <Input
                      label="Symptoms (Required)"
                      required
                      value={symptoms}
                      onChange={(e) => setSymptoms(e.target.value)}
                      placeholder="e.g. Persistent fever, sore throat, headache"
                    />
                    <Input
                      label="Diagnosis (Required)"
                      required
                      value={diagnosis}
                      onChange={(e) => setDiagnosis(e.target.value)}
                      placeholder="e.g. Acute Streptococcal Pharyngitis"
                    />
                    <Input
                      label="Treatment Plan"
                      value={treatment}
                      onChange={(e) => setTreatment(e.target.value)}
                      placeholder="e.g. Oral antibiotic course, hydration, 3-day rest"
                    />
                    <Input
                      as="textarea"
                      rows={2}
                      label="Clinical Notes (Optional — Allergy Keyword Helper)"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="e.g. Note: Patient reports being allergic to Penicillin; prescribe alternative."
                    />
                    <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                      <Button type="button" variant="secondary" size="sm" onClick={handleScanAllergyKeywords}>
                        Scan Notes for Allergy Keywords
                      </Button>
                      {suggestedAllergies.map((sug) => (
                        <Button key={sug} type="button" variant="primary" size="sm" onClick={() => handleApproveAllergy(sug)}>
                          + Approve Allergy: {sug}
                        </Button>
                      ))}
                    </div>
                    {allergyStatusMsg && <Alert variant="info">{allergyStatusMsg}</Alert>}

                    <div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                        <strong style={{ fontSize: '13px' }}>Prescribed Medication</strong>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          icon={Plus}
                          onClick={() => setPrescriptions([...prescriptions, { drug: '', dose: '', frequency: '', duration: '' }])}
                        >
                          Add Medicine
                        </Button>
                      </div>
                      <div style={{ display: 'grid', gap: '8px' }}>
                        {prescriptions.map((rx, idx) => {
                          const allMeds = patientChart.clinical_options?.medicines || [
                            'Dolo 650mg', 'Dolo 500mg', 'Domperidone 10mg', 'Doxycycline 100mg',
                            'Paracetamol 500mg', 'Paracetamol 650mg', 'Azithromycin 500mg', 'Azithromycin 250mg',
                            'Amoxicillin 500mg', 'Augmentin 625mg', 'Cefixime 200mg', 'Ciprofloxacin 500mg',
                            'Ibuprofen 400mg', 'Diclofenac 50mg', 'Aceclofenac 100mg',
                            'Pantoprazole 40mg', 'Omeprazole 20mg', 'Rabeprazole 20mg', 'Ondansetron 4mg',
                            'Cetirizine 10mg', 'Levocetirizine 5mg', 'Montelukast 10mg',
                            'Metformin 500mg', 'Atorvastatin 10mg', 'Amlodipine 5mg', 'Losartan 50mg',
                          ];
                          const q = (rx.drug || '').trim().toLowerCase();
                          const medMatches = q
                            ? [
                              ...allMeds.filter((m) => m.toLowerCase().startsWith(q)),
                              ...allMeds.filter((m) => !m.toLowerCase().startsWith(q) && m.toLowerCase().includes(q)),
                            ].slice(0, 8)
                            : allMeds.slice(0, 8);

                          return (
                            <div key={idx} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: '8px', alignItems: 'center' }}>
                              <div style={{ position: 'relative' }}>
                                <Input
                                  placeholder="Drug name (e.g. Dolo 650mg)"
                                  autoComplete="off"
                                  value={rx.drug}
                                  onFocus={() => setFocusedMedIdx(idx)}
                                  onBlur={() => setTimeout(() => setFocusedMedIdx((cur) => (cur === idx ? null : cur)), 150)}
                                  onChange={(e) => {
                                    const n = [...prescriptions];
                                    n[idx].drug = e.target.value;
                                    setPrescriptions(n);
                                    setFocusedMedIdx(idx);
                                  }}
                                />
                                {focusedMedIdx === idx && medMatches.length > 0 && (
                                  <div
                                    role="listbox"
                                    style={{
                                      position: 'absolute',
                                      top: '100%',
                                      left: 0,
                                      right: 0,
                                      zIndex: 30,
                                      marginTop: '4px',
                                      maxHeight: '210px',
                                      overflowY: 'auto',
                                      background: 'var(--color-bg-surface, #ffffff)',
                                      border: '1px solid var(--color-border)',
                                      borderRadius: '8px',
                                      boxShadow: '0 8px 24px rgba(15, 23, 42, 0.14)',
                                    }}
                                  >
                                    {medMatches.map((med) => (
                                      <button
                                        key={med}
                                        type="button"
                                        onMouseDown={(ev) => {
                                          ev.preventDefault();
                                          const n = [...prescriptions];
                                          n[idx].drug = med;
                                          const mgMatch = med.match(/(\d+(?:\.\d+)?\s?(?:mg|mcg|ml|g|iu))/i);
                                          if (mgMatch && !n[idx].dose.trim()) {
                                            n[idx].dose = mgMatch[1].replace(/\s+/g, '');
                                          }
                                          setPrescriptions(n);
                                          setFocusedMedIdx(null);
                                        }}
                                        style={{
                                          display: 'block',
                                          width: '100%',
                                          textAlign: 'left',
                                          padding: '8px 10px',
                                          fontSize: '13px',
                                          border: 'none',
                                          borderBottom: '1px solid var(--color-border)',
                                          background: 'transparent',
                                          cursor: 'pointer',
                                        }}
                                      >
                                        {med}
                                      </button>
                                    ))}
                                  </div>
                                )}
                              </div>
                              <Input placeholder="Dose (e.g. 650mg)" value={rx.dose} onChange={(e) => { const n = [...prescriptions]; n[idx].dose = e.target.value; setPrescriptions(n); }} />
                              <Input placeholder="Frequency (1-0-1)" value={rx.frequency} onChange={(e) => { const n = [...prescriptions]; n[idx].frequency = e.target.value; setPrescriptions(n); }} />
                              <Input placeholder="Duration (5 days)" value={rx.duration} onChange={(e) => { const n = [...prescriptions]; n[idx].duration = e.target.value; setPrescriptions(n); }} />
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    <div>
                      <strong style={{ display: 'block', fontSize: '13px', marginBottom: '8px' }}>X-Rays / Scans Ordered</strong>
                      <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                        {(patientChart.clinical_options?.xrays || ['Chest X-Ray', 'Hand / Wrist X-Ray', 'Knee / Leg X-Ray', 'Spine X-Ray', 'Abdominal X-Ray', 'Dental X-Ray', 'CBC / Lab Panel']).map((xr) => {
                          const checked = orderedXrays.includes(xr);
                          return (
                            <label key={xr} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '6px 10px', borderRadius: '8px', border: '1px solid var(--color-border)', background: checked ? 'var(--color-primary-tint, #eff6ff)' : 'var(--color-bg-subtle)', fontSize: '13px', cursor: 'pointer' }}>
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) => {
                                  if (e.target.checked) setOrderedXrays((p) => [...p, xr]);
                                  else setOrderedXrays((p) => p.filter((item) => item !== xr));
                                }}
                              />
                              <span>{xr}</span>
                            </label>
                          );
                        })}
                      </div>
                    </div>

                    <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                      <Button type="submit" variant="primary" size="md" loading={visitSaving} icon={CheckCircle2}>
                        Complete Checkup
                      </Button>
                    </div>
                  </form>
                </CardContent>
              </Card>
            )}
          </>
        )}
      </div>

      {/* Bottom-Left NVIDIA NIM Clinical Summary Chatbot */}
      <div
        style={{
          position: 'fixed',
          bottom: '20px',
          left: '20px',
          zIndex: 90,
          maxWidth: 'calc(100vw - 24px)',
        }}
      >
        {!chatOpen ? (
          <button
            type="button"
            onClick={handleToggleChat}
            aria-label="Open AI Patient Summary Chatbot"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              padding: '11px 16px',
              borderRadius: '999px',
              border: 'none',
              background: 'linear-gradient(135deg, #0369A1 0%, #0284C7 100%)',
              color: '#FFFFFF',
              fontWeight: 700,
              fontSize: '13.5px',
              cursor: 'pointer',
              boxShadow: '0 8px 22px rgba(2, 132, 199, 0.34)',
            }}
          >
            <Bot size={18} aria-hidden="true" />
            <span>AI Patient Summary</span>
          </button>
        ) : (
          <div
            role="dialog"
            aria-label="AI Patient Clinical Summary Chatbot"
            style={{
              width: '370px',
              maxWidth: '100%',
              backgroundColor: '#FFFFFF',
              border: '1px solid #CBD5E1',
              borderRadius: '14px',
              boxShadow: '0 14px 36px rgba(15, 23, 42, 0.22)',
              display: 'flex',
              flexDirection: 'column',
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                background: 'linear-gradient(135deg, #0369A1 0%, #0284C7 100%)',
                color: '#FFFFFF',
                padding: '12px 14px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '8px',
              }}
            >
              <div style={{ minWidth: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 700, fontSize: '14px' }}>
                  <Bot size={17} aria-hidden="true" />
                  <span>AI Clinical Assistant</span>
                </div>
                <div style={{ fontSize: '11px', opacity: 0.9, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {patientChart?.patient
                    ? `${patientChart.patient.name} · ${patientChart.patient.nfc_id || tagToken}`
                    : 'NVIDIA NIM · Open a patient session'}
                  {chatModel ? ` · ${chatModel.split('/').pop()}` : ''}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setChatOpen(false)}
                aria-label="Close AI Patient Summary Chatbot"
                style={{
                  background: 'rgba(255, 255, 255, 0.18)',
                  border: 'none',
                  borderRadius: '8px',
                  color: '#FFFFFF',
                  padding: '5px',
                  cursor: 'pointer',
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>

            <div
              style={{
                padding: '12px',
                height: '290px',
                overflowY: 'auto',
                display: 'flex',
                flexDirection: 'column',
                gap: '8px',
                backgroundColor: '#F8FAFC',
              }}
            >
              {!patientChart || sessionExpired ? (
                <div style={{ fontSize: '13px', color: '#475569', backgroundColor: '#FFFFFF', padding: '12px', borderRadius: '10px', border: '1px solid #E2E8F0' }}>
                  Open a patient session above (for example <code>RAM-0001</code>) to generate an instant NVIDIA NIM clinical summary and ask questions about their chart.
                </div>
              ) : (
                <>
                  {chatMessages.length === 0 && !chatLoading && (
                    <div style={{ fontSize: '13px', color: '#475569', backgroundColor: '#FFFFFF', padding: '10px 12px', borderRadius: '10px', border: '1px solid #E2E8F0' }}>
                      Ready to summarize vitals, allergies, visits, prescriptions, and lab reports for <strong>{patientChart.patient?.name}</strong>.
                    </div>
                  )}
                  {chatMessages.map((m, idx) => (
                    <div
                      key={idx}
                      style={{
                        alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                        maxWidth: '90%',
                        padding: '9px 12px',
                        borderRadius: '10px',
                        fontSize: '12.5px',
                        lineHeight: 1.45,
                        whiteSpace: 'pre-wrap',
                        backgroundColor: m.role === 'user' ? '#0284C7' : '#FFFFFF',
                        color: m.role === 'user' ? '#FFFFFF' : '#1E293B',
                        border: m.role === 'user' ? 'none' : '1px solid #E2E8F0',
                      }}
                    >
                      {m.content}
                    </div>
                  ))}
                  {chatLoading && (
                    <div style={{ alignSelf: 'flex-start', fontSize: '12px', color: '#0369A1', backgroundColor: '#E0F2FE', padding: '7px 11px', borderRadius: '10px', fontWeight: 600 }}>
                      Summarizing patient chart with NVIDIA NIM…
                    </div>
                  )}
                  {chatError && (
                    <Alert variant="danger" onClose={() => setChatError(null)} style={{ fontSize: '12px' }}>
                      {chatError}
                    </Alert>
                  )}
                </>
              )}
            </div>

            {patientChart && !sessionExpired && (
              <>
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', padding: '8px 10px', borderTop: '1px solid #E2E8F0', backgroundColor: '#FFFFFF' }}>
                  {[
                    { label: 'Summarize All Details', q: '' },
                    { label: 'Allergies & Risks', q: 'Highlight any allergies, high-risk flags, or medication contraindications.' },
                    { label: 'Prescriptions', q: 'List current and recent prescriptions from clinical visits.' },
                  ].map((chip) => (
                    <button
                      key={chip.label}
                      type="button"
                      disabled={chatLoading}
                      onClick={() => sendDoctorChat(chip.q)}
                      style={{
                        fontSize: '11px',
                        fontWeight: 600,
                        padding: '4px 9px',
                        borderRadius: '999px',
                        border: '1px solid #BAE6FD',
                        backgroundColor: '#F0F9FF',
                        color: '#0369A1',
                        cursor: 'pointer',
                      }}
                    >
                      {chip.label}
                    </button>
                  ))}
                </div>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (chatInput.trim()) sendDoctorChat(chatInput);
                  }}
                  style={{ display: 'flex', gap: '6px', padding: '8px 10px', borderTop: '1px solid #E2E8F0', backgroundColor: '#FFFFFF' }}
                >
                  <input
                    type="text"
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    placeholder="Ask about this patient..."
                    aria-label="Ask AI assistant about patient"
                    disabled={chatLoading}
                    className="ui-input"
                    style={{ flex: 1, minHeight: '36px', padding: '6px 10px', fontSize: '12.5px' }}
                  />
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    icon={Send}
                    disabled={chatLoading || !chatInput.trim()}
                    aria-label="Send question"
                  >
                    Send
                  </Button>
                </form>
              </>
            )}
          </div>
        )}
      </div>
    </main>
  );
}
