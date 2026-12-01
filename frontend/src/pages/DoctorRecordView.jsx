import React, { useEffect, useState } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { apiRequest, API_BASE, getAuthenticatedDownloadUrl } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  ShieldCheck,
  Heart,
  MapPin,
  Phone,
  Mail,
  AlertCircle,
  Pill,
  Activity,
  FileText,
  Clock,
  ArrowLeft,
  CheckCircle2,
  Calendar,
  User,
  AlertTriangle,
  Bot,
  Sparkles,
  ShieldAlert,
  X,
  Shield,
  Eye,
  UserCheck,
  PhoneCall,
  Stethoscope,
  ExternalLink,
  Lock,
} from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';
import ProtectedImage from '../components/ui/ProtectedImage';
import { Skeleton } from '../components/ui/Skeleton';

export default function DoctorRecordView() {
  const { token } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();

  const [patientData, setPatientData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [identityConfirmed, setIdentityConfirmed] = useState(false);
  const [confirmingLoading, setConfirmingLoading] = useState(false);

  // Break-Glass state
  const [breakGlassModalOpen, setBreakGlassModalOpen] = useState(false);
  const [breakGlassReason, setBreakGlassReason] = useState('');
  const [breakGlassLoading, setBreakGlassLoading] = useState(false);
  const [breakGlassNotice, setBreakGlassNotice] = useState(null);

  // AI Clinical Summary state
  const [aiSummary, setAiSummary] = useState(null);
  const [aiSummaryLoading, setAiSummaryLoading] = useState(false);
  const [showAiSummary, setShowAiSummary] = useState(false);

  // Doctor Allergy Entry & Keyword Suggestions (Rule 3)
  const [allergyNote, setAllergyNote] = useState('');
  const [suggestedAllergies, setSuggestedAllergies] = useState([]);
  const [manualAllergyName, setManualAllergyName] = useState('');
  const [allergyMsg, setAllergyMsg] = useState(null);
  const [allergyLoading, setAllergyLoading] = useState(false);

  useEffect(() => {
    let isMounted = true;

    async function fetchFullRecords() {
      setLoading(true);
      setError(null);

      try {
        const res = await apiRequest(`/records/${token}/`);
        if (!isMounted) return;

        if (res.status === 401) {
          navigate(`/login?redirect=${encodeURIComponent(`/records/${token}`)}`);
          return;
        }

        if (res.status === 403) {
          setError(
            'Access Forbidden: Only verified medical personnel with approved medical license credentials may view full clinical records.'
          );
          setLoading(false);
          return;
        }

        if (res.status === 404) {
          setError('Patient record not found. The NFC tag may have expired or been regenerated.');
          setLoading(false);
          return;
        }

        if (!res.ok) {
          setError('Failed to retrieve medical records.');
          setLoading(false);
          return;
        }

        const data = await res.json();
        setPatientData(data);
        setIdentityConfirmed(Boolean(data.identity_confirmed));
      } catch {
        if (isMounted) setError('Network error occurred while fetching clinical data.');
      } finally {
        if (isMounted) setLoading(false);
      }
    }

    if (token) {
      fetchFullRecords();
    }

    return () => {
      isMounted = false;
    };
  }, [token, navigate]);

  const handleConfirmIdentity = async () => {
    setConfirmingLoading(true);
    try {
      const res = await apiRequest(`/records/${token}/confirm-identity/`, {
        method: 'POST',
      });
      if (res.ok) {
        setIdentityConfirmed(true);
      } else {
        const err = await res.json().catch(() => ({}));
        alert(err.detail || 'Failed to confirm patient identity.');
      }
    } catch {
      alert('Network error confirming identity.');
    } finally {
      setConfirmingLoading(false);
    }
  };

  const handleBreakGlassSubmit = async (e) => {
    e.preventDefault();
    if (!breakGlassReason.trim() || breakGlassReason.trim().length < 10) {
      alert('Please enter a clinical justification of at least 10 characters.');
      return;
    }
    setBreakGlassLoading(true);
    try {
      const res = await apiRequest(`/records/${token}/break-glass/`, {
        method: 'POST',
        body: JSON.stringify({ reason: breakGlassReason.trim() }),
      });
      if (res.ok) {
        const data = await res.json();
        setPatientData(data.patient);
        setIdentityConfirmed(Boolean(data.patient.identity_confirmed));
        setBreakGlassNotice(data.warning || 'Break-glass emergency override logged successfully.');
        setBreakGlassModalOpen(false);
        setError(null);
      } else {
        const err = await res.json().catch(() => ({}));
        alert(err.reason?.[0] || err.detail || 'Break-glass request failed.');
      }
    } catch {
      alert('Network error submitting break-glass override.');
    } finally {
      setBreakGlassLoading(false);
    }
  };

  const toggleAiSummary = async () => {
    if (aiSummary) {
      setShowAiSummary(!showAiSummary);
      return;
    }
    setAiSummaryLoading(true);
    try {
      const res = await apiRequest(`/records/${token}/ai-summary/`);
      if (res.ok) {
        const data = await res.json();
        setAiSummary(data);
        setShowAiSummary(true);
      } else {
        alert('Could not generate AI clinical summary.');
      }
    } catch {
      alert('Network error retrieving AI summary.');
    } finally {
      setAiSummaryLoading(false);
    }
  };

  const handleSuggestAllergies = async () => {
    if (!allergyNote.trim()) return;
    setAllergyLoading(true);
    setAllergyMsg(null);
    try {
      const res = await apiRequest(`/doctor/patients/${token}/allergies/`, {
        method: 'POST',
        body: JSON.stringify({ note: allergyNote, suggest_only: true }),
      });
      if (res.ok) {
        const data = await res.json();
        setSuggestedAllergies(data.suggested_allergies || []);
        if (!data.suggested_allergies?.length) {
          setAllergyMsg('No allergy keywords detected in note.');
        }
      }
    } finally {
      setAllergyLoading(false);
    }
  };

  const handleApproveDoctorAllergy = async (allergyName) => {
    const clean = (allergyName || '').trim();
    if (!clean) return;
    setAllergyLoading(true);
    setAllergyMsg(null);
    try {
      const res = await apiRequest(`/doctor/patients/${token}/allergies/`, {
        method: 'POST',
        body: JSON.stringify({ name: clean }),
      });
      if (res.ok) {
        setAllergyMsg(`Added '${clean}' (doctor-added). Patient confirmation pending.`);
        setManualAllergyName('');
        setSuggestedAllergies((prev) => prev.filter((item) => item !== clean));
      } else {
        const err = await res.json().catch(() => ({}));
        setAllergyMsg(err.detail || 'Unable to add allergy.');
      }
    } finally {
      setAllergyLoading(false);
    }
  };

  if (loading) {
    return (
      <main className="clinical-page" role="main">
        <div className="clinical-page__container">
          <div className="clinical-loading-box">
            <Skeleton width="220px" height="24px" style={{ marginBottom: '16px' }} />
            <Skeleton width="100%" height="80px" borderRadius="12px" style={{ marginBottom: '20px' }} />
            <Skeleton width="100%" height="180px" borderRadius="14px" style={{ marginBottom: '20px' }} />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '16px' }}>
              <Skeleton height="140px" borderRadius="12px" />
              <Skeleton height="140px" borderRadius="12px" />
              <Skeleton height="140px" borderRadius="12px" />
              <Skeleton height="140px" borderRadius="12px" />
            </div>
          </div>
        </div>
      </main>
    );
  }

  if (error && !patientData) {
    return (
      <main className="clinical-page" role="main">
        <div className="clinical-page__container">
          <Card variant="emergency" className="clinical-restricted-card">
            <CardContent>
              <div className="clinical-restricted-card__icon">
                <ShieldAlert size={40} className="text-emergency" aria-hidden="true" />
              </div>
              <h2 className="clinical-restricted-card__title">Clinical Chart Access Restricted</h2>
              <p className="clinical-restricted-card__desc">{error}</p>
              <div className="clinical-restricted-card__actions">
                <Link to={`/t/${token}`} className="ui-btn ui-btn--secondary ui-btn--md">
                  <ArrowLeft size={16} aria-hidden="true" /> Return to Public Emergency Card
                </Link>
                <Button
                  variant="emergency"
                  size="md"
                  icon={ShieldAlert}
                  onClick={() => setBreakGlassModalOpen(true)}
                >
                  Emergency Trauma? Break-Glass Access
                </Button>
              </div>
            </CardContent>
          </Card>

          {/* Break Glass Modal */}
          {breakGlassModalOpen && (
            <div className="ui-modal-backdrop" role="dialog" aria-modal="true">
              <div className="ui-modal-card">
                <div className="ui-modal-card__header">
                  <h3 className="ui-modal-card__title text-emergency">
                    <ShieldAlert size={20} aria-hidden="true" /> Emergency Break-Glass Override
                  </h3>
                  <button
                    type="button"
                    onClick={() => setBreakGlassModalOpen(false)}
                    className="ui-modal-card__close"
                    aria-label="Close modal"
                  >
                    <X size={20} aria-hidden="true" />
                  </button>
                </div>

                <p className="ui-modal-card__description">
                  <strong>Strict Legal & Compliance Warning:</strong> You are initiating an emergency clinical override.
                  This action bypasses standard hardware tokens and records an audit log entry under physician account <strong>Dr. {user?.username}</strong>.
                </p>

                <form onSubmit={handleBreakGlassSubmit}>
                  <Input
                    label="Emergency Clinical Justification (Mandatory, min 10 chars)"
                    as="textarea"
                    rows={3}
                    required
                    value={breakGlassReason}
                    onChange={(e) => setBreakGlassReason(e.target.value)}
                    placeholder="e.g. Critical ER trauma resuscitation; patient unconscious; severe hypovolemic shock protocol."
                    helperText="This entry is permanently committed to the hospital NABH/HIPAA compliance audit ledger."
                  />

                  <div className="ui-modal-card__footer">
                    <Button
                      variant="secondary"
                      size="md"
                      onClick={() => setBreakGlassModalOpen(false)}
                    >
                      Cancel
                    </Button>
                    <Button
                      type="submit"
                      variant="emergency"
                      size="md"
                      loading={breakGlassLoading}
                      disabled={breakGlassLoading || breakGlassReason.trim().length < 10}
                      icon={ShieldAlert}
                    >
                      Unlock Emergency Records
                    </Button>
                  </div>
                </form>
              </div>
            </div>
          )}
        </div>
      </main>
    );
  }

  if (!patientData) return null;

  const records = patientData.medical_records || [];
  const latestRecord = records[0] || null;

  return (
    <main className="clinical-page" role="main">
      <div className="clinical-page__container">
        {/* Top Clinical Navigation Bar */}
        <div className="clinical-top-bar">
          <Link to={`/t/${token}`} className="clinical-top-bar__back">
            <ArrowLeft size={16} aria-hidden="true" />
            <span>Return to Public Emergency View</span>
          </Link>

          <div className="clinical-top-bar__actions">
            <Button
              variant="outline"
              size="sm"
              icon={Bot}
              loading={aiSummaryLoading}
              onClick={toggleAiSummary}
            >
              {showAiSummary ? 'Hide AI Triage' : 'AI Clinical Assistant'}
            </Button>

            {!patientData.is_break_glass && (
              <Button
                variant="outline"
                size="sm"
                icon={ShieldAlert}
                onClick={() => setBreakGlassModalOpen(true)}
                className="btn-break-glass-trigger"
              >
                Break-Glass
              </Button>
            )}

            <Badge variant="success" icon={CheckCircle2}>
              Access Logged to Audit Trail
            </Badge>
          </div>
        </div>

        {/* Break-Glass Emergency Warning Banner */}
        {(breakGlassNotice || patientData.is_break_glass) && (
          <Alert variant="emergency" title="BREAK-GLASS EMERGENCY OVERRIDE ACTIVE" className="clinical-break-glass-banner">
            {breakGlassNotice ||
              `Clinical override recorded: "${patientData.break_glass_reason || 'Trauma Resuscitation Protocol'}". Audit log entry recorded.`}
          </Alert>
        )}

        {/* Authorized Clinical Banner */}
        <div className="clinical-auth-strip">
          <ShieldCheck size={20} className="text-success" aria-hidden="true" />
          <div className="clinical-auth-strip__text">
            <strong>Authorized Clinical View Active</strong>
            <span>Viewing as Dr. {user?.last_name || user?.username}. Read-access logged to patient ledger.</span>
          </div>
        </div>

        {/* ── 1. PATIENT IDENTITY PHYSICAL VERIFICATION (FIRST STEP) ── */}
        <div
          className={`clinical-verification-box ${identityConfirmed ? 'clinical-verification-box--confirmed' : 'clinical-verification-box--pending'}`}
          style={{ marginBottom: 'var(--space-4)' }}
        >
          <div className="clinical-verification-box__header">
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              {identityConfirmed ? (
                <CheckCircle2 size={24} className="text-success" />
              ) : (
                <AlertTriangle size={24} style={{ color: '#d97706' }} />
              )}
              <div>
                <h3 className="clinical-verification-box__title">
                  {identityConfirmed
                    ? 'Patient Physical Identity Confirmed'
                    : 'Step 1: Patient Identity Verification Required'}
                </h3>
                <p className="clinical-verification-box__desc">
                  {identityConfirmed
                    ? `Identity confirmed by Dr. ${user?.last_name || user?.username}. Verified match recorded in the immutable HIPAA audit log.`
                    : 'Attending physician must visually verify that the physical patient matches the official photo, physical markers, and appearance notes before reviewing full medical history.'}
                </p>
              </div>
            </div>
            <div>
              {identityConfirmed ? (
                <Badge variant="success" size="sm" icon={ShieldCheck}>IDENTITY VERIFIED</Badge>
              ) : (
                <Badge variant="warning" size="sm" icon={Clock}>ACTION REQUIRED</Badge>
              )}
            </div>
          </div>

          <div className="clinical-verification-box__body">
            <div className="clinical-verification-box__photo-col">
              <div className="clinical-verification-box__photo">
                <ProtectedImage
                  src={patientData.photo}
                  alt={patientData.name || 'Patient'}
                  className="clinical-verification-box__img"
                />
              </div>
              <span className="clinical-verification-box__photo-label">
                <ShieldCheck size={12} /> Official NFC Photo
              </span>
            </div>

            <div className="clinical-verification-box__info-col">
              <div className="clinical-verification-box__headline">
                <div>
                  <span className="clinical-eyebrow">LEGAL PATIENT NAME</span>
                  <h2 className="clinical-verification-box__name">
                    {patientData.name || `${patientData.first_name || ''} ${patientData.last_name || ''}`.trim() || 'Patient Record'}
                  </h2>
                </div>
                <div className="clinical-blood-chip" title="Confirmed Blood Group">
                  <Heart size={16} fill="currentColor" />
                  <span>{patientData.blood_group}</span>
                </div>
              </div>

              <div className="clinical-verification-grid">
                <div className="clinical-verification-item">
                  <span className="clinical-sublabel">DEMOGRAPHICS &amp; IDENTIFIERS</span>
                  <div style={{ fontWeight: 600, fontSize: '14px', color: 'var(--color-text, #0f172a)' }}>
                    {patientData.gender || 'Unspecified'} &bull; {patientData.dob ? `DOB: ${patientData.dob}` : 'Age Unspecified'}
                  </div>
                  {patientData.abha_id && (
                    <div style={{ fontSize: '12px', color: '#0369a1', marginTop: '2px', fontWeight: 600 }}>
                      ABHA: {patientData.abha_id}
                    </div>
                  )}
                </div>

                <div className="clinical-verification-item">
                  <span className="clinical-sublabel">MOLES, SCARS &amp; PHYSICAL MARKS</span>
                  <div style={{ fontWeight: 600, fontSize: '14px', color: patientData.identification_marks ? '#b45309' : '#64748b' }}>
                    {patientData.identification_marks || 'No distinguishing marks or scars documented.'}
                  </div>
                </div>

                <div className="clinical-verification-item">
                  <span className="clinical-sublabel">VISUAL APPEARANCE &amp; BUILD DESCRIPTION</span>
                  <div style={{ fontWeight: 600, fontSize: '14px', color: 'var(--color-text-secondary, #334155)' }}>
                    {patientData.appearance_notes || 'No physical appearance description documented.'}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Doctor Confirmation Action Button (Full-width centered) */}
          {!identityConfirmed ? (
            <div className="clinical-verification-cta">
              <Button
                variant="success"
                size="md"
                icon={CheckCircle2}
                loading={confirmingLoading}
                onClick={handleConfirmIdentity}
                style={{ width: '100%', justifyContent: 'center', fontWeight: 700, fontSize: '15px' }}
              >
                Confirm Physical Identity Matches NFC Record
              </Button>
              <span style={{ fontSize: '12px', color: '#64748b', display: 'block', marginTop: '6px', textAlign: 'center' }}>
                Clicking confirms you have visually checked this patient. Access will be recorded in the audit trail.
              </span>
            </div>
          ) : (
            <div className="clinical-verified-banner" style={{ marginTop: '12px', justifyContent: 'center' }}>
              <CheckCircle2 size={16} className="text-success" />
              <span>Physical Identity Confirmed &bull; Full EHR Unlocked</span>
            </div>
          )}
        </div>

        {!identityConfirmed ? (
          <div
            className="clinical-records-locked-gate"
            style={{
              padding: '28px 20px',
              textAlign: 'center',
              background: 'var(--color-bg-subtle, #f8fafc)',
              border: '2px dashed var(--color-border, #cbd5e1)',
              borderRadius: '12px',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: '8px',
              marginBottom: 'var(--space-4)',
            }}
          >
            <Lock size={32} style={{ color: '#64748b' }} />
            <h4 style={{ margin: 0, fontSize: '17px', fontWeight: 700, color: 'var(--color-text, #0f172a)' }}>
              Full Clinical Records Locked Pending Physical Identity Confirmation
            </h4>
            <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted, #64748b)', maxWidth: '540px', lineHeight: 1.5 }}>
              To protect patient safety and prevent misidentification in trauma situations, attending physicians must visually verify the patient above and click <strong>&ldquo;Confirm Physical Identity Matches NFC Record&rdquo;</strong> to unlock full medical encounter history, hospital admissions, and AI-analyzed reports.
            </p>
          </div>
        ) : (
          <>
            {/* AI Clinical Triage Summary Panel */}
            {showAiSummary && aiSummary && (
              <Card className="ai-summary-card">
                <CardHeader className="ai-summary-card__header">
                  <div className="ai-summary-card__title-group">
                    <Bot size={22} className="text-primary" aria-hidden="true" />
                    <CardTitle as="h3">AI Clinical Triage & Risk Assessment</CardTitle>
                  </div>
                  <div className="ai-summary-card__meta">
                    <Badge variant={aiSummary.is_high_risk ? 'emergency' : 'success'}>
                      {aiSummary.triage_priority}
                    </Badge>
                    <span className="ai-summary-card__model">{aiSummary.model_version}</span>
                  </div>
                </CardHeader>

                <CardContent>
                  <p className="ai-summary-card__summary">{aiSummary.summary}</p>

                  {aiSummary.clinical_warnings?.length > 0 && (
                    <div className="ai-summary-warnings">
                      <h4 className="ai-summary-section-heading text-emergency">
                        Contraindication Alerts & Drug Cautions
                      </h4>
                      <div className="ai-summary-warnings__list">
                        {aiSummary.clinical_warnings.map((warn, i) => (
                          <div key={i} className="ai-warning-pill">
                            <AlertTriangle size={15} aria-hidden="true" />
                            <span>{warn}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {aiSummary.recommended_protocol?.length > 0 && (
                    <div className="ai-summary-protocol">
                      <h4 className="ai-summary-section-heading">Recommended Clinical Intake Protocol</h4>
                      <ul className="ai-summary-protocol__list">
                        {aiSummary.recommended_protocol.map((step, idx) => (
                          <li key={idx}>{step}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </CardContent>
              </Card>
            )}

        {/* ── 2. CRITICAL CLINICAL EHR PROFILE ── */}
        <div className="clinical-section-block" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="clinical-section-header">
            <div className="clinical-section-header__title">
              <Stethoscope size={18} className="text-primary" />
              <h4>Critical Emergency Medical History</h4>
            </div>
            <span className="clinical-section-header__tag">Priority Triage</span>
          </div>

          {latestRecord?.notes && (
            <div className="clinical-notes-banner">
              <AlertTriangle size={18} className="text-warning" style={{ flexShrink: 0, marginTop: '2px' }} />
              <div>
                <strong>Attending Physician Directives:</strong>
                <p style={{ margin: '2px 0 0' }}>{latestRecord.notes}</p>
              </div>
            </div>
          )}

          {latestRecord ? (
            <div className="clinical-cards-grid">
              {/* Card 1: Allergies */}
              <div className="clinical-card clinical-card--allergies">
                <div className="clinical-card__header">
                  <AlertCircle size={18} className="text-emergency" />
                  <h5>Known Drug &amp; Food Allergies</h5>
                </div>
                <div className="clinical-card__body">
                  {latestRecord.allergies ? (
                    <p className="clinical-alert-text">{latestRecord.allergies}</p>
                  ) : (
                    <p className="clinical-empty-text">None documented on profile.</p>
                  )}
                </div>
              </div>

              {/* Card 2: Active Conditions */}
              <div className="clinical-card clinical-card--conditions">
                <div className="clinical-card__header">
                  <Activity size={18} className="text-primary" />
                  <h5>Active Medical Conditions</h5>
                </div>
                <div className="clinical-card__body">
                  {latestRecord.conditions ? (
                    <p className="clinical-condition-text">{latestRecord.conditions}</p>
                  ) : (
                    <p className="clinical-empty-text">No chronic conditions recorded.</p>
                  )}
                </div>
              </div>

              {/* Card 3: Current Prescriptions */}
              <div className="clinical-card clinical-card--meds">
                <div className="clinical-card__header">
                  <Pill size={18} style={{ color: '#059669' }} />
                  <h5>Current Prescriptions</h5>
                </div>
                <div className="clinical-card__body">
                  {latestRecord.medications ? (
                    <p className="clinical-med-text">{latestRecord.medications}</p>
                  ) : (
                    <p className="clinical-empty-text">No active prescriptions.</p>
                  )}
                </div>
              </div>

              {/* Card 4: Past Surgeries */}
              <div className="clinical-card clinical-card--surgeries">
                <div className="clinical-card__header">
                  <FileText size={18} style={{ color: '#475569' }} />
                  <h5>Past Surgeries &amp; Procedures</h5>
                </div>
                <div className="clinical-card__body">
                  {latestRecord.past_surgeries ? (
                    <p className="clinical-surgery-text">{latestRecord.past_surgeries}</p>
                  ) : (
                    <p className="clinical-empty-text">No surgical procedures recorded.</p>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <p className="clinical-empty-text">No prior medical records on file for this patient.</p>
          )}
        </div>

        {/* ── 3. EMERGENCY CONTACTS (ACTIONABLE CARDS WITH 1-TAP CALL) ── */}
        <div className="clinical-section-block" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="clinical-section-header">
            <div className="clinical-section-header__title">
              <PhoneCall size={18} className="text-primary" />
              <h4>Verified Emergency Contacts</h4>
            </div>
            <span className="clinical-section-header__tag">Direct Call</span>
          </div>

          <div className="clinical-contacts-grid">
            {/* Primary Contact */}
            <div className="clinical-contact-card">
              <div className="clinical-contact-card__info">
                <span className="clinical-contact-card__role">PRIMARY EMERGENCY CONTACT</span>
                <h5 className="clinical-contact-card__name">
                  {patientData.emergency_name_1 || patientData.emergency_contacts?.[0]?.name || 'Primary Contact'}
                  {patientData.emergency_relation_1 && (
                    <span className="clinical-relation-pill">{patientData.emergency_relation_1}</span>
                  )}
                </h5>
                <p className="clinical-contact-card__phone">
                  {patientData.emergency_phone_1 || patientData.emergency_contacts?.[0]?.phone || 'No phone recorded'}
                </p>
              </div>
              {(patientData.emergency_phone_1 || patientData.emergency_contacts?.[0]?.phone) && (
                <div className="clinical-contact-card__actions">
                  <a
                    href={`tel:${patientData.emergency_phone_1 || patientData.emergency_contacts[0].phone}`}
                    className="ui-btn ui-btn--primary ui-btn--sm"
                    title="Call contact immediately"
                  >
                    <Phone size={14} /> Call
                  </a>
                </div>
              )}
            </div>

            {/* Secondary Contact (if present) */}
            {(patientData.emergency_name_2 || (patientData.emergency_contacts?.length > 1 && patientData.emergency_contacts[1].phone)) && (
              <div className="clinical-contact-card">
                <div className="clinical-contact-card__info">
                  <span className="clinical-contact-card__role">SECONDARY EMERGENCY CONTACT</span>
                  <h5 className="clinical-contact-card__name">
                    {patientData.emergency_name_2 || patientData.emergency_contacts[1].name}
                    {patientData.emergency_relation_2 && (
                      <span className="clinical-relation-pill">{patientData.emergency_relation_2}</span>
                    )}
                  </h5>
                  <p className="clinical-contact-card__phone">
                    {patientData.emergency_phone_2 || patientData.emergency_contacts[1].phone}
                  </p>
                </div>
                <div className="clinical-contact-card__actions">
                  <a
                    href={`tel:${patientData.emergency_phone_2 || patientData.emergency_contacts[1].phone}`}
                    className="ui-btn ui-btn--secondary ui-btn--sm"
                    title="Call contact immediately"
                  >
                    <Phone size={14} /> Call
                  </a>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* ── 3b. DOCTOR ALLERGY KEYWORD SUGGESTION & APPROVAL (Rule 3) ── */}
        <div className="clinical-section-block" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="clinical-section-header">
            <div className="clinical-section-header__title">
              <AlertCircle size={18} className="text-emergency" />
              <h4>Doctor Allergy Entry &amp; Keyword Suggestion (Patient Confirmation Required)</h4>
            </div>
            <span className="clinical-section-header__tag">Rule 2 &amp; Rule 3</span>
          </div>
          <div style={{ display: 'grid', gap: '10px' }}>
            <Input
              as="textarea"
              rows={2}
              label="Clinical Note Keyword Scanner (Keywords only suggest; doctor must approve)"
              value={allergyNote}
              onChange={(e) => setAllergyNote(e.target.value)}
              placeholder="e.g. Patient reported severe anaphylaxis and allergic to Penicillin."
            />
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
              <Button variant="secondary" size="sm" loading={allergyLoading} onClick={handleSuggestAllergies}>
                Scan Note for Allergy Keywords
              </Button>
              {suggestedAllergies.map((sug) => (
                <Button key={sug} variant="primary" size="sm" onClick={() => handleApproveDoctorAllergy(sug)}>
                  + Approve &amp; Add: {sug}
                </Button>
              ))}
            </div>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <Input
                label="Or Enter Approved Allergy Directly"
                value={manualAllergyName}
                onChange={(e) => setManualAllergyName(e.target.value)}
                placeholder="e.g. Sulfa drugs"
              />
              <Button
                variant="emergency"
                size="sm"
                loading={allergyLoading}
                disabled={!manualAllergyName.trim()}
                onClick={() => handleApproveDoctorAllergy(manualAllergyName)}
              >
                Add Doctor Allergy
              </Button>
            </div>
            {allergyMsg && <Alert variant="info">{allergyMsg}</Alert>}
          </div>
        </div>

        {/* ── 4. COMPLETE MEDICAL REPORTS & ENCOUNTER ARCHIVE (EVERY REPORT) ── */}
        <div className="clinical-section-block" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="clinical-section-header">
            <div className="clinical-section-header__title">
              <FileText size={18} className="text-primary" />
              <h4>Every Medical Report &amp; Clinical Encounter ({records.length})</h4>
            </div>
            <span className="clinical-section-header__tag">Full Longitudinal History</span>
          </div>

          {records.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
              {records.map((r, index) => (
                <div key={r.id || index} className="clinical-report-card">
                  <div className="clinical-report-card__header">
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Badge variant={index === 0 ? "primary" : "secondary"} size="sm">
                        {index === 0 ? "Latest Medical Report" : `Report #${records.length - index}`}
                      </Badge>
                      <span className="clinical-report-date">
                        <Calendar size={13} />
                        {new Date(r.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
                      </span>
                    </div>
                    {r.notes && (
                      <span className="clinical-report-tag">
                        <Sparkles size={12} /> Directives Attached
                      </span>
                    )}
                  </div>

                  <div className="clinical-report-grid">
                    <div className="clinical-report-item">
                      <span className="clinical-sublabel">Diagnosis / Reported Conditions:</span>
                      <p style={{ color: 'var(--color-primary, #0284c7)', fontWeight: 600 }}>{r.conditions || 'None documented'}</p>
                    </div>
                    <div className="clinical-report-item">
                      <span className="clinical-sublabel">Allergies Documented:</span>
                      <p style={{ color: r.allergies ? '#dc2626' : 'inherit', fontWeight: r.allergies ? 600 : 400 }}>{r.allergies || 'None documented'}</p>
                    </div>
                    <div className="clinical-report-item">
                      <span className="clinical-sublabel">Prescribed Medications:</span>
                      <p style={{ color: '#059669', fontWeight: 600 }}>{r.medications || 'None prescribed'}</p>
                    </div>
                    <div className="clinical-report-item">
                      <span className="clinical-sublabel">Past Surgeries / Procedures:</span>
                      <p>{r.past_surgeries || 'None'}</p>
                    </div>
                  </div>

                  {r.notes && (
                    <div className="clinical-report-notes">
                      <span className="clinical-sublabel" style={{ color: 'inherit' }}>Physician Clinical Directives &amp; Examination Notes:</span>
                      <p>{r.notes}</p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="clinical-empty-text">No prior medical reports on file for this patient.</p>
          )}
        </div>

        {/* ── 5. HOSPITAL INPATIENT ADMISSIONS & DISCHARGE REPORTS ── */}
        {patientData.admissions && patientData.admissions.length > 0 && (
          <div className="clinical-section-block" style={{ marginBottom: 'var(--space-4)' }}>
            <div className="clinical-section-header">
              <div className="clinical-section-header__title">
                <Activity size={18} className="text-primary" />
                <h4>Hospital Inpatient Admissions &amp; Episodes ({patientData.admissions.length})</h4>
              </div>
              <span className="clinical-section-header__tag">Inpatient Care</span>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
              {patientData.admissions.map((adm) => (
                <div key={adm.id} className="clinical-admission-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '8px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Badge variant={adm.status === 'ADMITTED' ? 'emergency' : 'secondary'} size="sm">
                        {adm.status}
                      </Badge>
                      <strong style={{ fontSize: '14px' }}>Episode #{adm.id}</strong>
                    </div>
                    <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                      Admitted: {new Date(adm.admission_date).toLocaleDateString()}
                      {adm.discharge_date ? ` • Discharged: ${new Date(adm.discharge_date).toLocaleDateString()}` : ''}
                    </span>
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '8px', fontSize: '13px' }}>
                    <div>
                      <span className="clinical-sublabel">Primary Diagnosis:</span>
                      <p style={{ margin: '2px 0', fontWeight: 600, color: 'var(--color-text-primary)' }}>{adm.diagnosis}</p>
                    </div>
                    <div>
                      <span className="clinical-sublabel">Treatment Protocol:</span>
                      <p style={{ margin: '2px 0', color: 'var(--color-text-secondary)' }}>{adm.treatment || 'Observation & Conservative Management'}</p>
                    </div>
                    {adm.doctor_name && (
                      <div>
                        <span className="clinical-sublabel">Attending Clinician:</span>
                        <p style={{ margin: '2px 0', color: 'var(--color-text-secondary)' }}>{adm.doctor_name}</p>
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* ── 6. PATIENT-UPLOADED REPORTS & AI DISEASE SCANNER ── */}
        <div className="clinical-section-block" style={{ marginBottom: 'var(--space-4)' }}>
          <div className="clinical-section-header">
            <div className="clinical-section-header__title">
              <FileText size={18} className="text-primary" />
              <h4>AI-Analyzed Patient Uploaded Reports &amp; Disease Highlights ({patientData.uploaded_documents?.length || 0})</h4>
            </div>
            <span className="clinical-section-header__tag" style={{ background: '#ede9fe', color: '#6d28d9', borderColor: '#c4b5fd' }}>
              AI Vision &amp; Synthesis
            </span>
          </div>

          {(!patientData.uploaded_documents || patientData.uploaded_documents.length === 0) ? (
            <p className="clinical-empty-text">No scanned or uploaded medical records submitted by patient.</p>
          ) : (
            <div className="clinical-docs-grid">
              {patientData.uploaded_documents.map((doc) => (
                <div key={doc.id} className="clinical-doc-card">
                  <div className="clinical-doc-card__header">
                    <div>
                      <h4 className="clinical-doc-card__title">{doc.title}</h4>
                      <p className="clinical-doc-card__meta">
                        Uploaded: {new Date(doc.uploaded_at).toLocaleDateString()} • {doc.file_name} ({(doc.file_size / 1024).toFixed(0)} KB)
                      </p>
                    </div>
                    <span className={`clinical-triage-chip ${doc.triage_level?.includes('CRITICAL') ? 'critical' : 'active'}`}>
                      {doc.triage_level}
                    </span>
                  </div>

                  {/* Highlighted Diseases */}
                  {doc.highlighted_diseases && doc.highlighted_diseases.length > 0 && (
                    <div className="clinical-doc-diseases">
                      <span className="clinical-doc-diseases__label">Highlighted Important Diseases &amp; Conditions:</span>
                      <div className="clinical-disease-chips-row">
                        {doc.highlighted_diseases.map((dis, idx) => (
                          <span
                            key={idx}
                            className={`clinical-disease-chip ${dis.severity === 'CRITICAL' ? 'critical' : dis.severity === 'HIGH' ? 'high' : 'moderate'}`}
                            title={dis.warning}
                          >
                            🩺 <strong>{dis.name}</strong> [{dis.severity}]
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* AI Clinical Summary */}
                  {doc.ai_summary && (
                    <div className="clinical-doc-summary-box">
                      <div className="clinical-doc-summary-header">
                        <Bot size={16} className="text-primary" />
                        <strong>AI Clinical Synthesis:</strong>
                      </div>
                      <p className="clinical-doc-summary-text">{doc.ai_summary}</p>
                    </div>
                  )}

                  {/* Detected Medications & Allergies */}
                  {((doc.detected_medications && doc.detected_medications.length > 0) || (doc.detected_allergies && doc.detected_allergies.length > 0)) && (
                    <div className="clinical-doc-tags-row">
                      {doc.detected_allergies?.map((alg, idx) => (
                        <span key={idx} className="clinical-allergy-chip">⚠️ Allergy: {alg}</span>
                      ))}
                      {doc.detected_medications?.map((med, idx) => (
                        <span key={idx} className="clinical-med-chip">💊 Rx: {med}</span>
                      ))}
                    </div>
                  )}

                  {/* Download / View Button */}
                  <div className="clinical-doc-card__actions">
                    <a
                      href={getAuthenticatedDownloadUrl(doc.download_url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="ui-btn ui-btn--sm ui-btn--secondary"
                    >
                      <ExternalLink size={14} /> View Original Document / Scan
                    </a>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
        </>
      )}

        {/* Break Glass Modal if opened while chart visible */}
        {breakGlassModalOpen && (
          <div className="ui-modal-backdrop" role="dialog" aria-modal="true">
            <div className="ui-modal-card">
              <div className="ui-modal-card__header">
                <h3 className="ui-modal-card__title text-emergency">
                  <ShieldAlert size={20} aria-hidden="true" /> Emergency Break-Glass Override
                </h3>
                <button
                  type="button"
                  onClick={() => setBreakGlassModalOpen(false)}
                  className="ui-modal-card__close"
                  aria-label="Close modal"
                >
                  <X size={20} aria-hidden="true" />
                </button>
              </div>

              <p className="ui-modal-card__description">
                <strong>Strict Regulatory Warning:</strong> You are initiating an emergency clinical override.
                This action records an audit log entry under physician account <strong>Dr. {user?.username}</strong>.
              </p>

              <form onSubmit={handleBreakGlassSubmit}>
                <Input
                  label="Emergency Clinical Justification (Mandatory, min 10 chars)"
                  as="textarea"
                  rows={3}
                  required
                  value={breakGlassReason}
                  onChange={(e) => setBreakGlassReason(e.target.value)}
                  placeholder="e.g. Critical ER trauma resuscitation; patient unconscious; severe anaphylactic shock triage."
                  helperText="This entry is permanently committed to the hospital NABH/HIPAA compliance audit ledger."
                />

                <div className="ui-modal-card__footer">
                  <Button
                    variant="secondary"
                    size="md"
                    onClick={() => setBreakGlassModalOpen(false)}
                  >
                    Cancel
                  </Button>
                  <Button
                    type="submit"
                    variant="emergency"
                    size="md"
                    loading={breakGlassLoading}
                    disabled={breakGlassLoading || breakGlassReason.trim().length < 10}
                    icon={ShieldAlert}
                  >
                    Unlock Emergency Records
                  </Button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
