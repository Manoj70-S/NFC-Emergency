import React, { useState, useEffect } from 'react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import PortalGuideStrip from '../components/ui/PortalGuideStrip';
import {
  ShieldCheck,
  FileCheck,
  AlertCircle,
  CheckCircle2,
  XCircle,
  Building2,
  Calculator,
  RefreshCw,
  Clock,
  User,
  Stethoscope,
  Info,
  DollarSign,
  Send,
  Check,
  AlertTriangle,
  ChevronRight,
  TrendingDown,
  CreditCard,
} from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import StatusChip from '../components/ui/StatusChip';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';

export default function ClaimsDashboard() {
  const { user } = useAuth();

  const [claims, setClaims] = useState([]);
  const [selectedClaim, setSelectedClaim] = useState(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const [calculationResult, setCalculationResult] = useState(null);
  const [officerNotes, setOfficerNotes] = useState('');
  const [error, setError] = useState(null);
  const [successMsg, setSuccessMsg] = useState(null);

  useEffect(() => {
    loadClaims();
  }, [statusFilter]);

  const showSuccess = (msg) => {
    setSuccessMsg(msg);
    setTimeout(() => setSuccessMsg(null), 4000);
  };

  const loadClaims = async () => {
    setLoading(true);
    setError(null);
    try {
      const url = statusFilter ? `/claims/?status=${statusFilter}` : '/claims/';
      const res = await apiRequest(url);
      if (res.ok) {
        const data = await res.json();
        setClaims(data);
        if (selectedClaim) {
          const updated = data.find((c) => c.id === selectedClaim.id);
          if (updated) {
            setSelectedClaim(updated);
            setCalculationResult(updated.calculated_payout);
          }
        }
      } else {
        setError('Failed to fetch insurance claims queue.');
      }
    } catch {
      setError('Network error connecting to carrier adjudication desk.');
    } finally {
      setLoading(false);
    }
  };

  const handleSelectClaim = async (claim) => {
    setSelectedClaim(claim);
    setOfficerNotes(claim.officer_notes || '');
    setCalculationResult(claim.calculated_payout || null);
    setError(null);

    try {
      const res = await apiRequest(`/claims/${claim.id}/`);
      if (res.ok) {
        const fresh = await res.json();
        setSelectedClaim(fresh);
        setCalculationResult(fresh.calculated_payout);
      }
    } catch (e) {
      console.error('Error fetching claim details', e);
    }
  };

  const handleRunCalculation = async () => {
    if (!selectedClaim) return;
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/claims/${selectedClaim.id}/calculate/`, {
        method: 'POST',
      });
      if (res.ok) {
        const data = await res.json();
        setCalculationResult(data);
        showSuccess('Coverage audit and sub-limit calculation completed.');
      } else {
        setError('Could not calculate claim payout.');
      }
    } catch {
      setError('Calculation audit request failed.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleAdjudicate = async (action) => {
    if (!selectedClaim) return;
    const confirmMsg =
      action === 'APPROVE'
        ? 'Approve this claim with calculated payout settlement?'
        : action === 'SETTLE'
        ? 'Mark this claim as settled / transferred to hospital?'
        : 'Reject this claim?';

    if (!window.confirm(confirmMsg)) return;

    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/claims/${selectedClaim.id}/adjudicate/`, {
        method: 'POST',
        body: JSON.stringify({
          action,
          officer_notes: officerNotes,
          auto_calculate: true,
        }),
      });

      if (res.ok) {
        const updated = await res.json();
        setSelectedClaim(updated);
        setCalculationResult(updated.calculated_payout);
        showSuccess(`Claim ${updated.claim_reference_number} marked as ${updated.status}.`);
        loadClaims();
      } else {
        const err = await res.json();
        setError(err.detail || err.action || 'Failed to adjudicate claim.');
      }
    } catch {
      setError('Network error during adjudication.');
    } finally {
      setActionLoading(false);
    }
  };

  // Helper to calculate timeline step state
  const getTimelineSteps = (status) => {
    const s = (status || '').toUpperCase();
    const isRejected = s === 'REJECTED';

    return [
      { key: 'SUBMITTED', label: 'Claim Submitted', completed: true },
      { key: 'UNDER_REVIEW', label: 'Under Review', completed: s !== 'SUBMITTED' },
      {
        key: 'ADJUDICATED',
        label: isRejected ? 'Claim Rejected' : 'Adjudicated',
        completed: ['APPROVED', 'SETTLED', 'REJECTED'].includes(s),
        isError: isRejected,
      },
      {
        key: 'SETTLED',
        label: 'Payment Settled',
        completed: s === 'SETTLED',
        isError: false,
      },
    ];
  };

  return (
    <main className="dashboard-page" role="main">
      <div className="dashboard-page__container">
        {/* Header Banner */}
        <div className="dashboard-page__header">
          <div>
            <h1 className="dashboard-page__title">
              <Building2 size={28} className="text-warning" aria-hidden="true" />
              <span>Insurance Claims Adjudication Desk</span>
            </h1>
            <p className="dashboard-page__subtitle">
              Carrier Tenant: <strong>{user?.insurance_company_name || 'Star Health & Allied Insurance'}</strong> &bull; Adjudicator: <strong>{user?.username}</strong>
            </p>
          </div>

          <Button
            variant="outline"
            size="sm"
            icon={RefreshCw}
            loading={loading}
            onClick={loadClaims}
          >
            Refresh Claims
          </Button>
        </div>

        <PortalGuideStrip
          steps={[
            { title: 'Select a Claim', desc: 'Pick an incoming hospital claim from the left list.' },
            { title: 'Review Policy Limits', desc: 'Check covered amounts, deductibles, and hospital charges.' },
            { title: 'Approve or Reject', desc: 'Record your final payout decision with a clear note.' },
          ]}
        />

        {/* Global Feedback Alerts */}
        {error && (
          <Alert variant="danger" onClose={() => setError(null)} className="dashboard-alert">
            {error}
          </Alert>
        )}
        {successMsg && (
          <Alert variant="success" onClose={() => setSuccessMsg(null)} className="dashboard-alert">
            {successMsg}
          </Alert>
        )}

        {/* Status Filter Chips Bar */}
        <div className="filter-chips-bar" role="group" aria-label="Filter claims by status">
          <span className="filter-chips-bar__label">Status Filter:</span>
          {['', 'SUBMITTED', 'UNDER_REVIEW', 'APPROVED', 'SETTLED', 'REJECTED'].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`filter-chip ${statusFilter === st ? 'is-active' : ''}`}
            >
              {st === '' ? 'All Claims' : st.replace('_', ' ')}
            </button>
          ))}
        </div>

        {/* Two-Column Master / Detail Grid */}
        <div className="dashboard-split-layout">
          {/* Left Column: Claims In-Tray Feed */}
          <Card className="claims-feed-card">
            <CardHeader>
              <CardTitle as="h2" icon={FileCheck}>
                Carrier In-Tray ({claims.length})
              </CardTitle>
              <CardSubtitle>Click a claim reference to preview deductions and approve payout.</CardSubtitle>
            </CardHeader>

            <CardContent>
              {claims.length === 0 ? (
                <div className="empty-state-box">
                  <FileCheck size={36} className="text-muted" aria-hidden="true" />
                  <p>No claims found matching this carrier or status filter.</p>
                </div>
              ) : (
                <div className="claims-feed">
                  {claims.map((c) => {
                    const isSelected = selectedClaim?.id === c.id;
                    return (
                      <div
                        key={c.id}
                        onClick={() => handleSelectClaim(c)}
                        className={`claim-card-item ${isSelected ? 'is-selected' : ''}`}
                        role="button"
                        tabIndex={0}
                        aria-selected={isSelected}
                        onKeyDown={(e) => e.key === 'Enter' && handleSelectClaim(c)}
                      >
                        <div className="claim-card-item__top">
                          <strong className="claim-card-item__ref">{c.claim_reference_number}</strong>
                          <StatusChip status={c.status} size="sm" />
                        </div>

                        <div className="claim-card-item__patient">
                          <User size={13} aria-hidden="true" />
                          <span>{c.patient_name}</span>
                        </div>

                        <div className="claim-card-item__bottom">
                          <span className="claim-card-item__policy">{c.policy_number}</span>
                          <span className="claim-card-item__amount">
                            ₹{Number(c.claimed_amount).toLocaleString()}
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Right Column: Claim Adjudication Detail */}
          <div className="claim-detail-pane">
            {selectedClaim ? (
              <Card className="claim-detail-card">
                <CardHeader className="claim-detail-card__header">
                  <div>
                    <div className="claim-detail-card__badges">
                      <StatusChip status={selectedClaim.status} size="md" />
                      <Badge variant="neutral">Ref: {selectedClaim.claim_reference_number}</Badge>
                    </div>
                    <CardTitle as="h2" className="claim-detail-card__title">
                      Claim for {selectedClaim.patient_name}
                    </CardTitle>
                    <CardSubtitle>
                      Policy #{selectedClaim.policy_number} &bull; Admitted: {new Date(selectedClaim.created_at).toLocaleDateString()}
                    </CardSubtitle>
                  </div>

                  <div className="claim-detail-card__actions">
                    <Button
                      variant="outline"
                      size="sm"
                      icon={Calculator}
                      loading={actionLoading}
                      onClick={handleRunCalculation}
                    >
                      Audit & Recalculate
                    </Button>
                  </div>
                </CardHeader>

                <CardContent>
                  {/* Visual Progress Stepper / Timeline */}
                  <div className="claim-timeline" aria-label="Claim Progress Lifecycle">
                    <div className="claim-timeline__track">
                      {getTimelineSteps(selectedClaim.status).map((step, idx) => (
                        <div
                          key={step.key}
                          className={`claim-timeline__step ${
                            step.completed
                              ? step.isError
                                ? 'is-error'
                                : 'is-completed'
                              : ''
                          }`}
                        >
                          <div className="claim-timeline__circle">
                            {step.completed ? (
                              step.isError ? (
                                <XCircle size={16} aria-hidden="true" />
                              ) : (
                                <Check size={16} aria-hidden="true" />
                              )
                            ) : (
                              <span>{idx + 1}</span>
                            )}
                          </div>
                          <span className="claim-timeline__label">{step.label}</span>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Policy Coverage Parameters Card */}
                  <div className="policy-params-strip">
                    <div>
                      <span className="clinical-label">INSURANCE PLAN</span>
                      <strong>{selectedClaim.insurance_company_name}</strong>
                    </div>
                    <div>
                      <span className="clinical-label">ROOM RENT SUBLIMIT</span>
                      <strong>₹3,000 / Day</strong>
                    </div>
                    <div>
                      <span className="clinical-label">ICU SUBLIMIT</span>
                      <strong>₹7,000 / Day</strong>
                    </div>
                    <div>
                      <span className="clinical-label">POLICY CO-PAY</span>
                      <strong>10%</strong>
                    </div>
                  </div>

                  {/* Financial Reconciliation & Deductions Math */}
                  {calculationResult ? (
                    <div className="calculation-results-card">
                      <div className="calculation-results-card__header">
                        <Calculator size={18} className="text-primary" aria-hidden="true" />
                        <h3 className="calculation-results-card__title">Sub-Limit & Co-Pay Audit Breakdown</h3>
                      </div>

                      <div className="calculation-math-grid">
                        <div className="calc-row">
                          <span className="calc-row__label">Gross Hospital Bill Claimed</span>
                          <span className="calc-row__value font-bold">
                            ₹{Number(calculationResult.gross_claimed_amount).toLocaleString()}
                          </span>
                        </div>

                        <div className="calc-row text-warning">
                          <span className="calc-row__label">Less: Non-Payable PPE & Consumables</span>
                          <span className="calc-row__value">
                            - ₹{Number(calculationResult.non_payable_deduction).toLocaleString()}
                          </span>
                        </div>

                        <div className="calc-row text-warning">
                          <span className="calc-row__label">Less: Room / ICU Excess over Sublimit</span>
                          <span className="calc-row__value">
                            - ₹{Number(calculationResult.sublimit_deduction).toLocaleString()}
                          </span>
                        </div>

                        <div className="calc-row calc-row--subtotal">
                          <span className="calc-row__label">Base Admissible Claim</span>
                          <span className="calc-row__value font-bold">
                            ₹{Number(calculationResult.admissible_amount).toLocaleString()}
                          </span>
                        </div>

                        <div className="calc-row text-warning">
                          <span className="calc-row__label">Less: Patient Co-Pay (10%)</span>
                          <span className="calc-row__value">
                            - ₹{Number(calculationResult.copay_amount).toLocaleString()}
                          </span>
                        </div>

                        <div className="calc-row calc-row--final">
                          <div>
                            <span className="calc-final-label">NET INSURER SETTLEMENT PAYOUT</span>
                            <span className="calc-final-sub">Direct disbursement to hospital</span>
                          </div>
                          <span className="calc-final-amount text-success">
                            ₹{Number(calculationResult.approved_payout).toLocaleString()}
                          </span>
                        </div>

                        <div className="calc-patient-liability">
                          <span>Patient Out-of-Pocket Balance:</span>
                          <strong className="text-emergency">
                            ₹{Number(calculationResult.patient_payable_balance).toLocaleString()}
                          </strong>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <Alert variant="info" className="claim-audit-prompt">
                      Run calculation to compute sublimit room deductions, non-payable kit exclusions, and 10% co-pay breakdown.
                    </Alert>
                  )}

                  {/* Adjudicator Decision Controls */}
                  <div className="adjudication-controls-section">
                    <h3 className="adjudication-controls-section__title">
                      <ShieldCheck size={18} aria-hidden="true" />
                      <span>Adjudicator Decision & Settlement</span>
                    </h3>

                    <Input
                      label="Adjudication Compliance Notes / Settlement Memo"
                      as="textarea"
                      rows={2}
                      value={officerNotes}
                      onChange={(e) => setOfficerNotes(e.target.value)}
                      placeholder="e.g. Capped room charges to ₹3,000 policy sub-limit. Approved 90% net after 10% co-pay."
                    />

                    <div className="adjudication-buttons-stack">
                      <Button
                        variant="success"
                        size="md"
                        icon={CheckCircle2}
                        loading={actionLoading}
                        disabled={selectedClaim.status === 'APPROVED' || selectedClaim.status === 'SETTLED'}
                        onClick={() => handleAdjudicate('APPROVE')}
                      >
                        Approve Claim Payout
                      </Button>

                      <Button
                        variant="primary"
                        size="md"
                        icon={DollarSign}
                        loading={actionLoading}
                        disabled={selectedClaim.status === 'SETTLED'}
                        onClick={() => handleAdjudicate('SETTLE')}
                      >
                        Disburse & Settle Claim
                      </Button>

                      <Button
                        variant="danger"
                        size="md"
                        icon={XCircle}
                        loading={actionLoading}
                        disabled={selectedClaim.status === 'REJECTED' || selectedClaim.status === 'SETTLED'}
                        onClick={() => handleAdjudicate('REJECT')}
                      >
                        Reject Claim
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            ) : (
              <Card className="admissions-empty-card">
                <CardContent>
                  <FileCheck size={44} className="text-muted" aria-hidden="true" />
                  <h3 className="admissions-empty-card__title">No Claim Selected</h3>
                  <p className="admissions-empty-card__desc">
                    Select a claim reference from the in-tray on the left to review hospital charges, audit policy sub-limits, and record an adjudication decision.
                  </p>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
