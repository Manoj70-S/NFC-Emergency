import { useEffect, useState } from 'react';
import {
  ShieldCheck,
  Sparkles,
  CheckCircle2,
  XCircle,
  MessageSquareMore,
  RefreshCw,
  AlertTriangle,
  FileText,
  Info,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import Button from '../components/ui/Button';
import Badge from '../components/ui/Badge';
import Alert from '../components/ui/Alert';
import PortalGuideStrip from '../components/ui/PortalGuideStrip';
import { formatWorkflowStatus, formatOriginLabel } from '../utils/statusLabels';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';

const QUEUE_FILTERS = [
  { key: '', label: 'All' },
  { key: 'new', label: 'New' },
  { key: 'ai_checked', label: 'AI Checked' },
  { key: 'in_review', label: 'In Review' },
  { key: 'decided', label: 'Decided' },
];

const REJECTION_REASONS = [
  { value: 'not_covered', label: 'Not covered' },
  { value: 'items_mismatch', label: 'Items do not match diagnosis' },
  { value: 'duplicate_claim', label: 'Duplicate claim' },
  { value: 'missing_information', label: 'Missing information' },
  { value: 'other', label: 'Other' },
];

const STATUS_BADGE = {
  received: 'warning',
  ai_checking: 'info',
  ai_checked: 'info',
  ai_unavailable: 'warning',
  in_manual_review: 'primary',
  more_info_requested: 'warning',
  accepted: 'success',
  rejected: 'danger',
};

const REC_LABEL = {
  approve: 'Approve (AI suggestion)',
  reject: 'Reject (AI suggestion)',
  review: 'Needs closer look (AI suggestion)',
};

export default function InsurerDashboard() {
  const [filterKey, setFilterKey] = useState('');
  const [claims, setClaims] = useState([]);
  const [queueLoading, setQueueLoading] = useState(true);
  const [queueError, setQueueError] = useState(null);

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [actionBusy, setActionBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [errorMsg, setErrorMsg] = useState(null);

  const [decisionNote, setDecisionNote] = useState('');
  const [rejectReason, setRejectReason] = useState('items_mismatch');
  const [rejectNote, setRejectNote] = useState('');
  const [moreInfoMsg, setMoreInfoMsg] = useState('');

  const loadQueue = async (activeFilter = filterKey) => {
    setQueueLoading(true);
    setQueueError(null);
    try {
      const qs = activeFilter ? `?status=${encodeURIComponent(activeFilter)}` : '';
      const res = await apiRequest(`/insurer/claims/${qs}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to load incoming claims queue.');
      }
      const data = await res.json();
      setClaims(Array.isArray(data) ? data : []);
    } catch (err) {
      setQueueError(err.message || 'Unable to load claims queue.');
    } finally {
      setQueueLoading(false);
    }
  };

  useEffect(() => {
    loadQueue(filterKey);
  }, [filterKey]);

  const openClaim = async (id) => {
    setSelectedId(id);
    setDetailLoading(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await apiRequest(`/insurer/claims/${id}/`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || 'Unable to open claim.');
      }
      setDetail(data);
      loadQueue(filterKey);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setDetailLoading(false);
    }
  };

  const handleRunAI = async () => {
    if (!detail) return;
    setActionBusy(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await apiRequest(`/insurer/claims/${detail.id}/run-ai-check/`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'AI check failed.');
      setDetail(data);
      setFeedback('Step 1 AI suggestion updated. Review flags and make a manual decision.');
      loadQueue(filterKey);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setActionBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!detail) return;
    setActionBusy(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await apiRequest(`/insurer/claims/${detail.id}/approve/`, {
        method: 'POST',
        body: JSON.stringify({ note: decisionNote.trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Approval failed.');
      setDetail(data);
      setDecisionNote('');
      setFeedback('Claim approved (simulated insurer). Receptionist and patient notified.');
      loadQueue(filterKey);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setActionBusy(false);
    }
  };

  const handleReject = async (e) => {
    e.preventDefault();
    if (!detail) return;
    if (!rejectReason) {
      setErrorMsg('Please select a rejection reason.');
      return;
    }
    setActionBusy(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await apiRequest(`/insurer/claims/${detail.id}/reject/`, {
        method: 'POST',
        body: JSON.stringify({ reason_code: rejectReason, note: rejectNote.trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Rejection failed.');
      setDetail(data);
      setRejectNote('');
      setFeedback('Claim rejected (simulated insurer). Receptionist and patient notified.');
      loadQueue(filterKey);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setActionBusy(false);
    }
  };

  const handleRequestInfo = async (e) => {
    e.preventDefault();
    if (!detail) return;
    if (!moreInfoMsg.trim()) {
      setErrorMsg('Enter a message explaining what information is needed.');
      return;
    }
    setActionBusy(true);
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await apiRequest(`/insurer/claims/${detail.id}/request-info/`, {
        method: 'POST',
        body: JSON.stringify({ message: moreInfoMsg.trim() }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Request failed.');
      setDetail(data);
      setMoreInfoMsg('');
      setFeedback('Requested more information from receptionist.');
      loadQueue(filterKey);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setActionBusy(false);
    }
  };

  const isDecided = detail && (detail.status === 'accepted' || detail.status === 'rejected');
  const aiSuggestion = detail?.ai_suggestion;
  const payload = detail?.payload;

  return (
    <main className="dashboard-page" role="main">
      <div className="dashboard-page__container">
        <Alert variant="warning" icon={Info} title="Insurer demo view (simulated)">
          Demo-only <strong>insurer_reviewer</strong> workspace. No real insurer is connected. Step 1 AI checks provide
          suggestions only; a human reviewer must always make the final decision.
        </Alert>

        <div className="dashboard-page__header" style={{ marginTop: '14px' }}>
          <div>
            <h1 className="dashboard-page__title">Insurer Demo View (Simulated)</h1>
            <p className="dashboard-page__subtitle">
              Incoming confirmed & consented claims — Step 1 AI check &amp; Step 2 manual review
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            icon={RefreshCw}
            onClick={() => loadQueue(filterKey)}
            disabled={queueLoading}
          >
            Refresh Queue
          </Button>
        </div>

        <PortalGuideStrip
          steps={[
            { title: 'Pick Submitted Claim', desc: 'Only patient-confirmed & consented bills appear here.' },
            { title: 'Step 1: AI Suggestion', desc: 'Run automated checks for mismatches, limits, and plausibility.' },
            { title: 'Step 2: Human Decision', desc: 'Approve, reject with a clear reason, or request more info.' },
          ]}
        />

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '16px' }}>
          {QUEUE_FILTERS.map((f) => (
            <Button
              key={f.key || 'all'}
              type="button"
              size="sm"
              variant={filterKey === f.key ? 'primary' : 'outline'}
              onClick={() => setFilterKey(f.key)}
            >
              {f.label}
            </Button>
          ))}
        </div>

        {queueError && (
          <Alert variant="danger" onClose={() => setQueueError(null)} style={{ marginBottom: '14px' }}>
            {queueError}
          </Alert>
        )}

        <div className="insurer-workspace-grid">
          {/* Left: Incoming Queue */}
          <Card>
            <CardHeader>
              <CardTitle as="h2" icon={FileText}>
                Incoming Claims Queue ({claims.length})
              </CardTitle>
              <CardSubtitle>Select a claim to inspect payload &amp; run Step 1 / Step 2 review</CardSubtitle>
            </CardHeader>
            <CardContent>
              {queueLoading ? (
                <p className="text-muted">Loading incoming claims…</p>
              ) : claims.length === 0 ? (
                <p className="text-muted">No claims found for this filter.</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  {claims.map((c) => {
                    const isSelected = selectedId === c.id;
                    return (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => openClaim(c.id)}
                        style={{
                          textAlign: 'left',
                          padding: '12px',
                          borderRadius: '10px',
                          border: isSelected ? '2px solid var(--primary, #2563eb)' : '1px solid var(--border, #e2e8f0)',
                          background: isSelected ? 'rgba(37, 99, 235, 0.05)' : 'var(--surface, #fff)',
                          cursor: 'pointer',
                          width: '100%',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                          <strong>{c.claim_reference || `Claim #${c.id}`}</strong>
                          <Badge variant={STATUS_BADGE[c.status] || 'default'}>{formatWorkflowStatus(c.status)}</Badge>
                        </div>
                        <div style={{ fontSize: '0.85rem', color: 'var(--text-muted, #64748b)', marginTop: '4px' }}>
                          Total: <strong>₹{c.bill_total}</strong> · Submitted:{' '}
                          {c.submitted_date ? new Date(c.submitted_date).toLocaleDateString() : '—'}
                        </div>
                        <div style={{ fontSize: '0.8rem', marginTop: '4px' }}>
                          AI suggestion:{' '}
                          <strong>{c.ai_recommendation ? c.ai_recommendation : 'not run yet'}</strong>
                          {c.ai_status === 'ai_unavailable' ? ' (ai_unavailable)' : ''}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Right: Claim Detail + AI Suggestion + Manual Decision */}
          <Card>
            <CardHeader>
              <CardTitle as="h2" icon={ShieldCheck}>
                {detail ? `Claim ${detail.claim_reference || `#${detail.id}`}` : 'Claim Review Workspace'}
              </CardTitle>
              <CardSubtitle>
                Claim payload only (pseudonymous ID, bill items, diagnosis, treatment — no photo, history, allergies, or contacts)
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              {feedback && (
                <Alert variant="success" onClose={() => setFeedback(null)} style={{ marginBottom: '12px' }}>
                  {feedback}
                </Alert>
              )}
              {errorMsg && (
                <Alert variant="danger" onClose={() => setErrorMsg(null)} style={{ marginBottom: '12px' }}>
                  {errorMsg}
                </Alert>
              )}

              {detailLoading ? (
                <p className="text-muted">Opening claim…</p>
              ) : !detail ? (
                <p className="text-muted">Select a claim from the incoming queue to begin review.</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  {/* Top Row: Claim Payload + Immediate Step 2 Manual Decision (no scrolling needed) */}
                  <div className="insurer-detail-top-grid">
                    {/* Payload */}
                    <div
                      style={{
                        padding: '12px',
                        borderRadius: '10px',
                        border: '1px solid var(--border, #e2e8f0)',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
                        <span>
                          Patient ID: <strong>{payload?.patient_identifier || '—'}</strong>
                        </span>
                        <Badge variant={STATUS_BADGE[detail.status] || 'default'}>{formatWorkflowStatus(detail.status)}</Badge>
                      </div>
                      <div style={{ marginTop: '8px', fontSize: '0.88rem' }}>
                        <div>
                          <strong>Diagnosis:</strong> {payload?.diagnosis || '—'}
                        </div>
                        <div style={{ marginTop: '4px' }}>
                          <strong>Treatment:</strong> {payload?.treatment || '—'}
                        </div>
                      </div>
                      <div style={{ marginTop: '10px' }}>
                        <strong>Bill #{payload?.bill?.id} — Total ₹{payload?.bill?.total_amount}</strong>
                        <ul style={{ margin: '6px 0 0 18px', padding: 0, fontSize: '0.85rem' }}>
                          {(payload?.bill?.items || []).map((it, idx) => (
                            <li key={idx} style={{ marginBottom: '4px' }}>
                              {it.description} — ₹{it.amount}{' '}
                              <Badge variant={it.origin === 'discharge' ? 'warning' : 'info'}>
                                {formatOriginLabel(it.origin)}
                              </Badge>
                            </li>
                          ))}
                        </ul>
                      </div>
                      {detail.more_info_message && (
                        <div style={{ marginTop: '8px', fontSize: '0.85rem', color: '#92400e' }}>
                          <strong>More info requested:</strong> {detail.more_info_message}
                        </div>
                      )}
                    </div>

                    {/* Step 2: Human Decision right at the top for instant Approve / Reject */}
                    {isDecided && detail.decision ? (
                      <Alert
                        variant={detail.decision.decision === 'accepted' ? 'success' : 'danger'}
                        title={`Final Decision: ${detail.decision.decision.toUpperCase()}`}
                      >
                        {detail.decision.reason_code && (
                          <div>
                            Reason: <strong>{detail.decision.reason_code}</strong>
                          </div>
                        )}
                        {detail.decision.note && <div>Note: {detail.decision.note}</div>}
                        <div>
                          AI Overridden: <strong>{detail.decision.ai_overridden ? 'Yes' : 'No'}</strong> · Decided at{' '}
                          {new Date(detail.decision.decided_at).toLocaleString()}
                        </div>
                      </Alert>
                    ) : (
                      <div
                        style={{
                          padding: '12px',
                          borderRadius: '10px',
                          border: '1px solid var(--border, #e2e8f0)',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: '10px',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                          <strong>Step 2: Quick Decision</strong>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={handleRunAI}
                            disabled={actionBusy}
                          >
                            {aiSuggestion ? 'Re-run AI Check' : 'Run AI Check (NIM)'}
                          </Button>
                        </div>

                        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                          <input
                            type="text"
                            className="ui-input"
                            value={decisionNote}
                            onChange={(e) => setDecisionNote(e.target.value)}
                            placeholder="Optional approval note"
                            style={{ flex: 1, minWidth: '140px' }}
                          />
                          <Button
                            type="button"
                            variant="primary"
                            icon={CheckCircle2}
                            onClick={handleApprove}
                            disabled={actionBusy}
                          >
                            Approve Claim
                          </Button>
                        </div>

                        <form onSubmit={handleReject} style={{ borderTop: '1px solid var(--border, #e2e8f0)', paddingTop: '8px' }}>
                          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                            <select
                              className="ui-input"
                              value={rejectReason}
                              onChange={(e) => setRejectReason(e.target.value)}
                              style={{ flex: 1, minWidth: '150px' }}
                            >
                              {REJECTION_REASONS.map((r) => (
                                <option key={r.value} value={r.value}>
                                  {r.label}
                                </option>
                              ))}
                            </select>
                            <input
                              type="text"
                              className="ui-input"
                              value={rejectNote}
                              onChange={(e) => setRejectNote(e.target.value)}
                              placeholder="Reason note"
                              style={{ flex: 1, minWidth: '120px' }}
                            />
                            <Button type="submit" variant="danger" icon={XCircle} disabled={actionBusy}>
                              Reject
                            </Button>
                          </div>
                        </form>

                        <form onSubmit={handleRequestInfo} style={{ borderTop: '1px solid var(--border, #e2e8f0)', paddingTop: '8px' }}>
                          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                            <input
                              type="text"
                              className="ui-input"
                              value={moreInfoMsg}
                              onChange={(e) => setMoreInfoMsg(e.target.value)}
                              placeholder="Ask reception for missing info..."
                              style={{ flex: 1, minWidth: '150px' }}
                            />
                            <Button type="submit" variant="outline" icon={MessageSquareMore} disabled={actionBusy}>
                              Request Info
                            </Button>
                          </div>
                        </form>
                      </div>
                    )}
                  </div>

                  {/* Bottom Row: Step 1 AI Suggestion & Flags */}
                  <div
                    style={{
                      padding: '12px',
                      borderRadius: '10px',
                      border: '1px solid var(--border, #e2e8f0)',
                      background: 'rgba(15, 23, 42, 0.02)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <Sparkles size={16} />
                        <strong>Step 1: AI Suggestion (Advisory Only)</strong>
                      </div>
                      {!isDecided && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={handleRunAI}
                          disabled={actionBusy}
                        >
                          {aiSuggestion ? 'Re-run AI Check' : 'Run AI Check'}
                        </Button>
                      )}
                    </div>

                    {!aiSuggestion ? (
                      <p className="text-muted" style={{ marginTop: '8px', fontSize: '0.88rem' }}>
                        AI check has not been run yet. Click &ldquo;Run AI Check&rdquo; to evaluate deterministic rules and NIM plausibility.
                      </p>
                    ) : (
                      <div style={{ marginTop: '8px', fontSize: '0.86rem' }}>
                        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                          <Badge
                            variant={
                              aiSuggestion.recommendation === 'approve'
                                ? 'success'
                                : aiSuggestion.recommendation === 'reject'
                                ? 'danger'
                                : 'warning'
                            }
                          >
                            {REC_LABEL[aiSuggestion.recommendation] || aiSuggestion.recommendation}
                          </Badge>
                          <span>Confidence: {Math.round((aiSuggestion.confidence || 0) * 100)}%</span>
                          {aiSuggestion.model_name && (
                            <Badge variant="info">NVIDIA NIM: {aiSuggestion.model_name}</Badge>
                          )}
                          {aiSuggestion.ai_status === 'ai_unavailable' && (
                            <Badge variant="warning">ai_unavailable (manual review required)</Badge>
                          )}
                        </div>
                        <ul style={{ margin: '8px 0 0 18px', padding: 0, maxHeight: '200px', overflowY: 'auto' }}>
                          {(aiSuggestion.flags_json || []).map((flag, i) => (
                            <li key={i} style={{ marginBottom: '4px' }}>
                              <span style={{ fontWeight: 600 }}>[{flag.source}]</span>{' '}
                              {flag.passed ? 'PASS' : 'FLAG'}: {flag.reason}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </main>
  );
}
