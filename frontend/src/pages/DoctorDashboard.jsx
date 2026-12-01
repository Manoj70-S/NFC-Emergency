import React, { useEffect, useState } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import PortalGuideStrip from '../components/ui/PortalGuideStrip';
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
  Trash2,
  CheckCircle2,
  CreditCard,
  User,
  Heart,
  ExternalLink,
  Camera,
  RefreshCw,
} from 'lucide-react';
import { apiRequest, getAuthenticatedDownloadUrl } from '../api/client';
import { useAuth } from '../context/AuthContext';
import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';
import ProtectedImage from '../components/ui/ProtectedImage';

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
  const [purpose, setPurpose] = useState('treatment');
  const [patientQuery, setPatientQuery] = useState('');
  const [patientDirectory, setPatientDirectory] = useState([]);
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
  const [symptoms, setSymptoms] = useState('');
  const [diagnosis, setDiagnosis] = useState('');
  const [treatment, setTreatment] = useState('');
  const [notes, setNotes] = useState('');
  const [prescriptions, setPrescriptions] = useState([{ drug: '', dose: '', frequency: '', duration: '' }]);
  const [visitSaving, setVisitSaving] = useState(false);
  const [visitMsg, setVisitMsg] = useState(null);
  const [suggestedAllergies, setSuggestedAllergies] = useState([]);
  const [allergyStatusMsg, setAllergyStatusMsg] = useState(null);
  const [activeVisitId, setActiveVisitId] = useState(null);

  // Verification & Billing Hand-Off
  const [identityConfirmed, setIdentityConfirmed] = useState(false);
  const [billItems, setBillItems] = useState([{ description: 'Outpatient Clinical Consultation', category: 'OTHER', amount: '500.00' }]);
  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState(null);

  useEffect(() => {
    let active = true;
    async function loadDoctorProfile() {
      setProfileLoading(true);
      try {
        await refreshDoctorStatus();
        const [res, bioRes, dirRes] = await Promise.all([
          apiRequest('/doctor/profile/'),
          apiRequest('/doctor/face/status'),
          apiRequest('/doctor/patients/'),
        ]);
        if (active && res.ok) {
          setDoctorProfile(await res.json());
        }
        if (active && bioRes.ok) {
          setBioStatus(await bioRes.json());
        }
        if (active && dirRes.ok) {
          setPatientDirectory(await dirRes.json());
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

  const handleOpenPatientAccess = async (e) => {
    if (e) e.preventDefault();
    const cleanToken = tagToken.trim();
    if (!cleanToken) {
      setChartError('Enter or tap a patient HealthTag token.');
      return;
    }
    setLoadingChart(true);
    setChartError(null);
    setVerifyResult(null);
    setVisitMsg(null);
    setSuggestedAllergies([]);
    setAllergyStatusMsg(null);
    try {
      const res = await apiRequest(`/doctor/patients/${encodeURIComponent(cleanToken)}/?purpose=${encodeURIComponent(purpose)}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChartError(data.detail || `Unable to open patient session (HTTP ${res.status}).`);
        return;
      }
      setPatientChart(data);
      setSessionExpiresAt(data.session?.expires_at || null);
      if (data.visits?.length > 0) {
        setActiveVisitId(data.visits[0].id);
      } else {
        setActiveVisitId(null);
      }
      if (data.price_list?.CONSULTATION) {
        setBillItems([{ description: 'Outpatient Clinical Consultation', category: 'OTHER', amount: String(data.price_list.CONSULTATION) }]);
      }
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
          symptoms: symptoms.trim(),
          diagnosis: diagnosis.trim(),
          treatment: treatment.trim(),
          notes: notes.trim(),
          prescriptions: cleanedRx,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChartError(data.detail || data.diagnosis?.[0] || data.symptoms?.[0] || 'Failed to save visit.');
        return;
      }
      setActiveVisitId(data.visit.id);
      setSuggestedAllergies(data.suggested_allergies || []);
      setVisitMsg(`Checkup #${data.visit.id} saved and sent to patient for confirmation.`);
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

  const handleRunVerification = async (e) => {
    e.preventDefault();
    if (!activeVisitId) {
      setChartError('Save Today’s Checkup before running patient verification and billing hand-off.');
      return;
    }
    setVerifying(true);
    setChartError(null);
    try {
      const cleanItems = billItems.filter((i) => i.description.trim() && Number(i.amount) > 0);
      const res = await apiRequest(`/doctor/visits/${activeVisitId}/verify/`, {
        method: 'POST',
        body: JSON.stringify({
          identity_confirmed: identityConfirmed,
          bill_items: cleanItems,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setChartError(data.detail || 'Verification check failed.');
        return;
      }
      setVerifyResult(data);
    } catch {
      setChartError('Network error running verification check.');
    } finally {
      setVerifying(false);
    }
  };

  const handlePatientSearch = async (q) => {
    setPatientQuery(q);
    try {
      const res = await apiRequest(`/doctor/patients/?q=${encodeURIComponent(q.trim())}`);
      if (res.ok) {
        setPatientDirectory(await res.json());
      }
    } catch {
      // ignore transient search error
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

        <PortalGuideStrip
          steps={[
            { title: 'Find Patient', desc: 'Search by NFC ID or name from the directory.' },
            { title: 'Open Timed Session', desc: 'Pick a visit reason (60-min access, logged for patient).' },
            { title: 'Record Checkup & Bill', desc: 'Save diagnosis & prescription; sends draft bill to reception.' },
          ]}
        />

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
              Select clinical purpose before accessing identity, checkups, documents, or billing verification.
            </CardSubtitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleOpenPatientAccess} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '10px', alignItems: 'end' }}>
              <Input
                label="Patient HealthTag Token"
                required
                value={tagToken}
                onChange={(e) => setTagToken(e.target.value)}
                placeholder="e.g. anWsFn0II6K6Xrnpko6baw"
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

            {/* Patient Unique NFC ID Directory */}
            <div style={{ marginTop: '14px', paddingTop: '12px', borderTop: '1px solid var(--color-border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
                <strong style={{ fontSize: '12.5px' }}>Quick Patient NFC ID Lookup ({patientDirectory.length})</strong>
                <input
                  type="search"
                  className="ui-input-control"
                  style={{ maxWidth: '260px', padding: '5px 10px', fontSize: '12.5px' }}
                  placeholder="Search patient name or NFC ID..."
                  value={patientQuery}
                  onChange={(e) => handlePatientSearch(e.target.value)}
                />
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                {patientDirectory.slice(0, 10).map((pat) => (
                  <button
                    key={pat.id}
                    type="button"
                    className={`ui-btn ui-btn--sm ${tagToken === pat.tag_token ? 'ui-btn--primary' : 'ui-btn--outline'}`}
                    onClick={() => setTagToken(pat.tag_token)}
                    title={`Select ${pat.name} (${pat.tag_token})`}
                  >
                    <span>{pat.name}</span>
                    <code style={{ fontSize: '11px', opacity: 0.85 }}>{pat.tag_token}</code>
                  </button>
                ))}
              </div>
            </div>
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
                { id: 'verify', label: 'Verify & Billing Hand-Off', icon: CreditCard },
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
                        <Badge variant="emergency" icon={Heart} size="sm">
                          Blood Group: {patientChart.patient?.blood_group || 'UNKNOWN'}
                        </Badge>
                        <Badge variant={patientChart.patient?.blood_group_verification_status === 'document-verified' ? 'success' : 'warning'} size="sm">
                          {patientChart.patient?.blood_group_verification_status || 'self-reported'}
                        </Badge>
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
                          <div key={alg.id} style={{ padding: '8px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
                            <strong>{alg.name}</strong>
                            <div style={{ display: 'flex', gap: '6px' }}>
                              <Badge variant={alg.source_label === 'document-verified' ? 'success' : 'primary'} size="sm">{alg.source_label}</Badge>
                              <Badge variant={alg.status === 'confirmed' ? 'success' : 'warning'} size="sm">{alg.status}</Badge>
                            </div>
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
                        <div key={doc.id} style={{ padding: '12px', borderRadius: '10px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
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
                    Saved visits enter patient PendingChange confirmation; patient confirmation does not block billing.
                  </CardSubtitle>
                </CardHeader>
                <CardContent>
                  {visitMsg && <Alert variant="success" style={{ marginBottom: '12px' }}>{visitMsg}</Alert>}
                  <form onSubmit={handleSaveVisit} style={{ display: 'grid', gap: '12px' }}>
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
                        {prescriptions.map((rx, idx) => (
                          <div key={idx} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: '8px', alignItems: 'center' }}>
                            <Input placeholder="Drug name" value={rx.drug} onChange={(e) => { const n = [...prescriptions]; n[idx].drug = e.target.value; setPrescriptions(n); }} />
                            <Input placeholder="Dose (e.g. 500mg)" value={rx.dose} onChange={(e) => { const n = [...prescriptions]; n[idx].dose = e.target.value; setPrescriptions(n); }} />
                            <Input placeholder="Frequency (1-0-1)" value={rx.frequency} onChange={(e) => { const n = [...prescriptions]; n[idx].frequency = e.target.value; setPrescriptions(n); }} />
                            <Input placeholder="Duration (5 days)" value={rx.duration} onChange={(e) => { const n = [...prescriptions]; n[idx].duration = e.target.value; setPrescriptions(n); }} />
                          </div>
                        ))}
                      </div>
                    </div>

                    <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                      <Button type="submit" variant="primary" size="md" loading={visitSaving} icon={CheckCircle2}>
                        Save Checkup
                      </Button>
                      {activeVisitId && (
                        <Button type="button" variant="outline" size="md" onClick={() => setActiveTab('verify')}>
                          Proceed to Verify &amp; Billing Hand-Off
                        </Button>
                      )}
                    </div>
                  </form>
                </CardContent>
              </Card>
            )}

            {/* Tab 4: Patient Verification & Draft Bill Hand-Off */}
            {activeTab === 'verify' && (
              <Card>
                <CardHeader>
                  <CardTitle as="h3" icon={CreditCard}>Patient Verification &amp; Billing Hand-Off</CardTitle>
                  <CardSubtitle>
                    Record vs verified document &amp; physical identity check. Mismatches block billing and flag for admin review.
                  </CardSubtitle>
                </CardHeader>
                <CardContent>
                  {!activeVisitId ? (
                    <Alert variant="warning">Save Today&apos;s Checkup first before verifying and generating a draft bill.</Alert>
                  ) : (
                    <form onSubmit={handleRunVerification} style={{ display: 'grid', gap: '14px' }}>
                      <label style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '12px', borderRadius: '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                        <input
                          type="checkbox"
                          checked={identityConfirmed}
                          onChange={(e) => setIdentityConfirmed(e.target.checked)}
                          className="ui-checkbox"
                        />
                        <span>
                          <strong>Identity Check:</strong> Physical patient in front of me matches <strong>{patientChart.patient?.name}</strong> and the photo on record.
                        </span>
                      </label>

                      <div>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                          <strong style={{ fontSize: '13px' }}>Billing Line Items (Draft Bill)</strong>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            icon={Plus}
                            onClick={() => setBillItems([...billItems, { description: '', category: 'OTHER', amount: '' }])}
                          >
                            Add Line Item
                          </Button>
                        </div>
                        <div style={{ display: 'grid', gap: '8px' }}>
                          {billItems.map((it, idx) => (
                            <div key={idx} style={{ display: 'grid', gridTemplateColumns: '2fr 1fr auto', gap: '8px', alignItems: 'center' }}>
                              <Input
                                placeholder="Item description"
                                value={it.description}
                                onChange={(e) => { const n = [...billItems]; n[idx].description = e.target.value; setBillItems(n); }}
                              />
                              <Input
                                type="number"
                                step="0.01"
                                placeholder="Amount (₹)"
                                value={it.amount}
                                onChange={(e) => { const n = [...billItems]; n[idx].amount = e.target.value; setBillItems(n); }}
                              />
                              <button
                                type="button"
                                className="ui-btn-icon-danger"
                                onClick={() => setBillItems(billItems.filter((_, i) => i !== idx))}
                                aria-label="Remove item"
                              >
                                <Trash2 size={15} />
                              </button>
                            </div>
                          ))}
                        </div>
                      </div>

                      <Button type="submit" variant="primary" size="md" loading={verifying} icon={ShieldCheck}>
                        Verify Patient &amp; Create Draft Bill
                      </Button>
                    </form>
                  )}

                  {verifyResult && (
                    <div style={{ marginTop: '16px', padding: '14px', borderRadius: '10px', border: '1px solid var(--color-border)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '10px' }}>
                        <strong>Verification Result:</strong>
                        <Badge variant={verifyResult.status === 'verified' ? 'success' : 'warning'}>
                          {verifyResult.status_label}
                        </Badge>
                      </div>

                      {verifyResult.verification?.details_json?.comparisons?.length > 0 && (
                        <div className="table-responsive" style={{ marginBottom: '10px' }}>
                          <table className="clinical-table">
                            <thead>
                              <tr>
                                <th>Field</th>
                                <th>Saved Record</th>
                                <th>Document / Evidence</th>
                                <th>Check</th>
                              </tr>
                            </thead>
                            <tbody>
                              {verifyResult.verification.details_json.comparisons.map((c) => (
                                <tr key={c.field}>
                                  <td><strong>{c.field}</strong></td>
                                  <td>{c.record_value}</td>
                                  <td>{c.evidence_value}</td>
                                  <td>
                                    <Badge variant={c.match ? 'success' : 'emergency'} size="sm">
                                      {c.match ? 'Match' : 'Needs Review'}
                                    </Badge>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}

                      {verifyResult.bill_blocked ? (
                        <Alert variant="danger">
                          Bill creation BLOCKED due to mismatch or missing evidence. Case flagged for admin review.
                        </Alert>
                      ) : verifyResult.bill && (
                        <Alert variant="success">
                          Draft Bill #{verifyResult.bill.id} created (₹{verifyResult.bill.total_amount}) and sent to Receptionist Approval Queue ({verifyResult.bill.confirmation_flag}).
                        </Alert>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>
            )}
          </>
        )}
      </div>
    </main>
  );
}
