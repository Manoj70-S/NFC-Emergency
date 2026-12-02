import React, { useState, useEffect } from 'react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { formatWorkflowStatus } from '../utils/statusLabels';
import {
  Users,
  PlusCircle,
  FileText,
  Search,
  Radio,
  Clock,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  Building2,
  Trash2,
  UserCheck,
  Stethoscope,
  RefreshCw,
  ArrowRight,
  Send,
  Plus,
  Calendar,
  DollarSign,
  User,
  ChevronRight,
  Bell,
  BedDouble,
  Check,
} from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import StatusChip from '../components/ui/StatusChip';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';
import { Skeleton } from '../components/ui/Skeleton';

export default function ReceptionistDashboard() {
  const { user } = useAuth();

  const [activeTab, setActiveTab] = useState('billing'); // 'billing' | 'beds' | 'admissions' | 'intake'
  const [billFilter, setBillFilter] = useState('all'); // 'all' | 'needs_check' | 'awaiting_patient' | 'ready_to_send' | 'submitted'
  const [openDischargeBillId, setOpenDischargeBillId] = useState(null);
  const [admissions, setAdmissions] = useState([]);
  const [selectedAdmission, setSelectedAdmission] = useState(null);
  const [doctors, setDoctors] = useState([]);
  const [billingQueue, setBillingQueue] = useState([]);
  const [pendingCheckups, setPendingCheckups] = useState([]);
  const [fixedTariff, setFixedTariff] = useState({ doctor: [], medicines: [], xrays: [], default_medicine: [] });
  const [showFixedTariff, setShowFixedTariff] = useState(false);
  const [checkupForms, setCheckupForms] = useState({});
  const [editingBillId, setEditingBillId] = useState(null);
  const [editBillItems, setEditBillItems] = useState([]);
  const [rejectReasons, setRejectReasons] = useState({});
  const [dischargeForms, setDischargeForms] = useState({});

  // Beds & Notifications
  const [wards, setWards] = useState([]);
  const [bedFilter, setBedFilter] = useState('all'); // 'all' | 'free' | 'occupied' | 'cleaning'
  const [assignBed, setAssignBed] = useState(null);
  const [assignTokenOrName, setAssignTokenOrName] = useState('');
  const [assignMatches, setAssignMatches] = useState([]);
  const [assignDiagnosis, setAssignDiagnosis] = useState('In-patient observation');
  const [transferTargets, setTransferTargets] = useState({});
  const [notifications, setNotifications] = useState([]);
  const [showNotifs, setShowNotifs] = useState(false);

  // Intake / Search state
  const [searchQuery, setSearchQuery] = useState('');
  const [patients, setPatients] = useState([]);
  const [selectedPatient, setSelectedPatient] = useState(null);
  const [searching, setSearching] = useState(false);

  // Admission Creation Form
  const [admissionForm, setAdmissionForm] = useState({
    doctor_id: '',
    diagnosis: '',
    treatment: '',
  });

  // Bill Item Form
  const [billItemForm, setBillItemForm] = useState({
    description: '',
    category: 'ROOM',
    amount: '',
    is_covered: true,
  });

  // Pre-Auth Form
  const [preAuthForm, setPreAuthForm] = useState({
    policy_id: '',
    claimed_amount: '',
  });
  const [insurancePlans, setInsurancePlans] = useState([]);
  const [linkPolicyForm, setLinkPolicyForm] = useState({ plan_id: '', policy_number: '' });

  const [loading, setLoading] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState(null);
  const [successMsg, setSuccessMsg] = useState(null);

  useEffect(() => {
    loadAdmissions();
    loadDoctors();
    loadInsurancePlans();
    loadPendingCheckups();
    loadBillingQueue();
    loadBeds();
    loadNotifications();

    const refreshDesk = () => {
      loadPendingCheckups();
      loadBillingQueue();
      loadNotifications();
    };
    const interval = setInterval(refreshDesk, 5000);
    window.addEventListener('focus', refreshDesk);
    return () => {
      clearInterval(interval);
      window.removeEventListener('focus', refreshDesk);
    };
  }, []);

  const loadBeds = async () => {
    try {
      const res = await apiRequest('/beds/');
      if (res.ok) setWards(await res.json());
    } catch {
      // ignore initial bed load error
    }
  };

  const loadNotifications = async () => {
    try {
      const res = await apiRequest('/notifications/');
      if (res.ok) setNotifications(await res.json());
    } catch {
      // ignore initial notification load error
    }
  };

  const handleMarkNotifRead = async (id) => {
    const res = await apiRequest(`/notifications/${id}/read/`, { method: 'POST', body: '{}' });
    if (res.ok) {
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, read: true } : n)));
    }
  };

  const loadBillingQueue = async () => {
    try {
      const res = await apiRequest('/billing/queue/');
      if (res.ok) {
        setBillingQueue(await res.json());
      }
    } catch {
      // ignore initial queue fetch error
    }
  };

  const loadPendingCheckups = async () => {
    try {
      const res = await apiRequest('/receptionist/checkups/pending/');
      if (res.ok) {
        const data = await res.json();
        setPendingCheckups(data.pending_checkups || []);
        if (data.tariff) setFixedTariff(data.tariff);
      }
    } catch {
      // ignore pending checkups fetch error
    }
  };

  const handleGenerateBillFromCheckup = async (pc) => {
    const f = checkupForms[pc.visit_id] || {};
    if (!f.identityConfirmed) {
      setError('Confirm physical patient identity matches the patient on record before generating the bill.');
      return;
    }
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/receptionist/checkups/${pc.visit_id}/generate-bill/`, {
        method: 'POST',
        body: JSON.stringify({
          identity_confirmed: Boolean(f.identityConfirmed),
          consultation_type: f.consultationType || pc.consultation_type || 'CONSULTATION',
          extra_medicines: f.extraMedicines || [],
          extra_xrays: f.extraXrays || [],
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await Promise.all([loadPendingCheckups(), loadBillingQueue(), loadNotifications()]);
        showSuccess(`Bill #${data.bill?.id} (₹${data.bill?.total_amount}) generated at fixed hospital rates and sent to patient for confirmation.`);
      } else {
        setError(data.detail || 'Could not generate bill from checkup.');
      }
    } catch {
      setError('Network error generating bill.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleSendBillToPatient = async (billId) => {
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/billing/${billId}/send-to-patient/`, { method: 'POST', body: '{}' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await Promise.all([loadBillingQueue(), loadNotifications()]);
        showSuccess(`Bill #${billId} sent to patient for confirmation & insurance consent.`);
      } else {
        setError(data.detail || 'Could not send bill to patient.');
      }
    } catch {
      setError('Network error sending bill to patient.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleVerifyQueueBill = async (billId) => {
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/billing/${billId}/verify/`, { method: 'POST', body: '{}' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await loadBillingQueue();
        showSuccess(`Bill #${billId} verified.`);
      } else {
        setError(data.detail || 'Failed to verify bill.');
      }
    } catch {
      setError('Network error verifying bill.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleAddDischargeToBill = async (billId) => {
    const f = dischargeForms[billId] || {};
    const days = f.days_stayed ? Number(f.days_stayed) : null;
    const customItems = (f.description && f.amount)
      ? [{ description: f.description, category: f.category || 'OTHER', amount: f.amount }]
      : [];
    if (!days && customItems.length === 0) {
      setError('Enter days stayed and/or a discharge item before merging.');
      return;
    }
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/billing/${billId}/add-discharge/`, {
        method: 'POST',
        body: JSON.stringify({ days_stayed: days || undefined, items: customItems }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setDischargeForms((prev) => ({ ...prev, [billId]: {} }));
        await loadBillingQueue();
        showSuccess(`Discharge charges merged into Bill #${billId}. Patient notified for confirmation.`);
      } else {
        setError(data.detail || data.items?.[0] || 'Failed to add discharge items.');
      }
    } catch {
      setError('Network error adding discharge items.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleSendClaimToInsurer = async (billId) => {
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/billing/${billId}/send-claim/`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await Promise.all([loadBillingQueue(), loadNotifications()]);
        showSuccess(`Claim for Bill #${billId} queued for Insurer review (${data.insurer_submission?.claim_reference || data.status}).`);
      } else {
        setError(data.detail || 'Claim submission blocked.');
      }
    } catch {
      setError('Network error sending claim.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleAssignBedLookup = async (q) => {
    setAssignTokenOrName(q);
    if (!q.trim()) {
      setAssignMatches([]);
      return;
    }
    const res = await apiRequest(`/receptionist/patients/?q=${encodeURIComponent(q.trim())}`);
    if (res.ok) setAssignMatches(await res.json());
  };

  const handleAssignBedSubmit = async (patientObj) => {
    if (!assignBed || !patientObj) return;
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest('/admissions/', {
        method: 'POST',
        body: JSON.stringify({
          bed_id: assignBed.id,
          patient_id: patientObj.id,
          diagnosis: assignDiagnosis.trim() || 'In-patient observation',
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setAssignBed(null);
        setAssignTokenOrName('');
        setAssignMatches([]);
        await Promise.all([loadBeds(), loadAdmissions(), loadBillingQueue()]);
        showSuccess(`${patientObj.name} assigned to bed ${assignBed.label}.`);
      } else {
        setError(data.detail || 'Could not assign bed.');
      }
    } catch {
      setError('Network error assigning bed.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleTransferBed = async (admissionId) => {
    const targetBedId = transferTargets[admissionId];
    if (!targetBedId) {
      setError('Select a free target bed to transfer.');
      return;
    }
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/admissions/${admissionId}/transfer/`, {
        method: 'POST',
        body: JSON.stringify({ bed_id: Number(targetBedId) }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await Promise.all([loadBeds(), loadAdmissions(), loadBillingQueue()]);
        showSuccess(`Patient transferred to new bed.`);
      } else {
        setError(data.detail || 'Bed transfer failed.');
      }
    } catch {
      setError('Network error transferring bed.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDischargeFromBed = async (admissionId) => {
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/admissions/${admissionId}/discharge/`, {
        method: 'POST',
        body: '{}',
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await Promise.all([loadBeds(), loadAdmissions(), loadBillingQueue()]);
        showSuccess('Patient discharged and bed marked for cleaning.');
      } else {
        setError(data.detail || 'Discharge failed.');
      }
    } catch {
      setError('Network error discharging patient.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleMarkBedCleaned = async (bedId) => {
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/beds/${bedId}/mark-cleaned/`, { method: 'POST', body: '{}' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await loadBeds();
        showSuccess(`Bed ${data.label} is now free.`);
      } else {
        setError(data.detail || 'Could not mark bed cleaned.');
      }
    } catch {
      setError('Network error updating bed.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleSaveQueueBillItems = async (billId) => {
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/billing/${billId}/`, {
        method: 'PATCH',
        body: JSON.stringify({ items: editBillItems }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setEditingBillId(null);
        await loadBillingQueue();
        showSuccess(`Draft bill #${billId} line items updated (Total: ₹${data.total_amount}).`);
      } else {
        setError(data.detail || 'Failed to update bill items.');
      }
    } catch {
      setError('Network error updating bill items.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleApproveQueueBill = async (billId) => {
    setActionLoading(true);
    setError(null);
    try {
      const body = editingBillId === billId ? { items: editBillItems } : {};
      const res = await apiRequest(`/billing/${billId}/approve/`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setEditingBillId(null);
        await loadBillingQueue();
        showSuccess(`Bill #${billId} approved & InsurerSubmission (${data.insurer_submission?.status || 'sent'}) created.`);
      } else {
        setError(data.detail || 'Failed to approve bill.');
      }
    } catch {
      setError('Network error approving bill.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleRejectQueueBill = async (billId) => {
    const reason = (rejectReasons[billId] || '').trim();
    if (!reason) {
      setError('Please enter a rejection reason before rejecting the bill.');
      return;
    }
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/billing/${billId}/reject/`, {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await loadBillingQueue();
        showSuccess(`Bill #${billId} rejected (no insurer submission sent).`);
      } else {
        setError(data.reason?.[0] || data.detail || 'Failed to reject bill.');
      }
    } catch {
      setError('Network error rejecting bill.');
    } finally {
      setActionLoading(false);
    }
  };

  const showSuccess = (msg) => {
    setSuccessMsg(msg);
    setTimeout(() => setSuccessMsg(null), 4000);
  };

  const loadAdmissions = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest('/receptionist/admissions/');
      if (res.ok) {
        const data = await res.json();
        setAdmissions(data);
        if (selectedAdmission) {
          const updated = data.find((a) => a.id === selectedAdmission.id);
          if (updated) setSelectedAdmission(updated);
        } else if (data.length > 0) {
          setSelectedAdmission(data[0]);
        }
      } else {
        setError('Failed to fetch hospital admissions.');
      }
    } catch {
      setError('Network error connecting to hospital admissions desk.');
    } finally {
      setLoading(false);
    }
  };

  const loadDoctors = async () => {
    try {
      const res = await apiRequest('/receptionist/doctors/');
      if (res.ok) {
        const data = await res.json();
        setDoctors(data);
      }
    } catch (e) {
      console.error('Failed to load doctors list', e);
    }
  };

  const loadInsurancePlans = async () => {
    try {
      const res = await apiRequest('/receptionist/insurance-plans/');
      if (res.ok) {
        const data = await res.json();
        setInsurancePlans(data);
        if (data.length > 0) {
          setLinkPolicyForm((prev) => (prev.plan_id ? prev : { ...prev, plan_id: String(data[0].id) }));
        }
      }
    } catch {
      // ignore plan load error
    }
  };

  const handleLinkPolicyForAdmission = async () => {
    if (!selectedAdmission?.patient || !linkPolicyForm.plan_id) {
      setError('Select an insurance plan to attach.');
      return;
    }
    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/receptionist/patients/${selectedAdmission.patient}/policies/`, {
        method: 'POST',
        body: JSON.stringify({
          plan_id: Number(linkPolicyForm.plan_id),
          policy_number: linkPolicyForm.policy_number.trim(),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await loadAdmissions();
        setPreAuthForm((prev) => ({ ...prev, policy_id: String(data.id) }));
        setLinkPolicyForm((prev) => ({ ...prev, policy_number: '' }));
        showSuccess(`Attached ${data.company_name} Policy #${data.policy_number} to ${selectedAdmission.patient_name}.`);
      } else {
        setError(data.detail || 'Could not attach patient insurance policy.');
      }
    } catch {
      setError('Network error attaching patient insurance policy.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleSearchPatients = async (e) => {
    if (e) e.preventDefault();
    if (!searchQuery.trim()) return;

    setSearching(true);
    setError(null);
    try {
      const res = await apiRequest(`/receptionist/patients/?q=${encodeURIComponent(searchQuery.trim())}`);
      if (res.ok) {
        const data = await res.json();
        setPatients(data);
        if (data.length === 0) {
          setError('No registered patients found matching that name, phone, or token.');
        }
      } else {
        setError('Error querying patient records.');
      }
    } catch {
      setError('Network error during patient search.');
    } finally {
      setSearching(false);
    }
  };

  const handleCreateAdmission = async (e) => {
    e.preventDefault();
    if (!selectedPatient) return;

    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest('/receptionist/admissions/', {
        method: 'POST',
        body: JSON.stringify({
          patient_id: selectedPatient.id,
          doctor_id: admissionForm.doctor_id || null,
          diagnosis: admissionForm.diagnosis,
          treatment: admissionForm.treatment,
        }),
      });

      if (res.ok) {
        const newAdm = await res.json();
        showSuccess(`Patient ${selectedPatient.first_name || selectedPatient.username} admitted successfully!`);
        setAdmissionForm({ doctor_id: '', diagnosis: '', treatment: '' });
        setSelectedPatient(null);
        setActiveTab('admissions');
        await loadAdmissions();
        setSelectedAdmission(newAdm);
      } else {
        const err = await res.json();
        setError(err.diagnosis || err.patient_id || 'Failed to create hospital admission.');
      }
    } catch {
      setError('Network error while creating admission.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleAddBillItem = async (e) => {
    e.preventDefault();
    if (!selectedAdmission || !selectedAdmission.bill) return;

    setActionLoading(true);
    setError(null);
    try {
      const isNonPayable = billItemForm.category === 'NON_PAYABLE';
      const apiCategory = isNonPayable ? 'OTHER' : billItemForm.category;
      const res = await apiRequest(`/receptionist/bills/${selectedAdmission.bill.id}/items/`, {
        method: 'POST',
        body: JSON.stringify({
          description: billItemForm.description,
          category: apiCategory,
          amount: billItemForm.amount,
          is_covered: isNonPayable ? false : billItemForm.is_covered,
        }),
      });

      if (res.ok) {
        const updatedBill = await res.json();
        showSuccess('Charge item added to patient billing ledger.');
        setBillItemForm({ description: '', category: 'ROOM', amount: '', is_covered: true });
        setSelectedAdmission((prev) => ({ ...prev, bill: updatedBill }));
        loadAdmissions();
      } else {
        const err = await res.json().catch(() => ({}));
        setError(err.category?.[0] || err.amount?.[0] || err.description?.[0] || err.detail || 'Failed to add charge to bill.');
      }
    } catch {
      setError('Network error adding bill line item.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDeleteBillItem = async (itemId) => {
    if (!selectedAdmission || !selectedAdmission.bill) return;
    if (!window.confirm('Remove this charge item from the patient bill?')) return;

    setActionLoading(true);
    try {
      const res = await apiRequest(`/receptionist/bills/${selectedAdmission.bill.id}/items/${itemId}/`, {
        method: 'DELETE',
      });
      if (res.ok) {
        const updatedBill = await res.json();
        showSuccess('Charge item removed.');
        setSelectedAdmission((prev) => ({ ...prev, bill: updatedBill }));
        loadAdmissions();
      }
    } catch {
      setError('Failed to delete bill item.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDischargePatient = async () => {
    if (!selectedAdmission) return;
    if (!window.confirm(`Discharge patient ${selectedAdmission.patient_name}?`)) return;

    setActionLoading(true);
    try {
      const res = await apiRequest(`/receptionist/admissions/${selectedAdmission.id}/discharge/`, {
        method: 'POST',
      });
      if (res.ok) {
        const updated = await res.json();
        showSuccess('Patient discharged successfully.');
        setSelectedAdmission(updated);
        loadAdmissions();
      } else {
        const err = await res.json();
        setError(err.detail || 'Could not discharge admission.');
      }
    } catch {
      setError('Failed to discharge patient.');
    } finally {
      setActionLoading(false);
    }
  };

  const handleSubmitPreAuth = async (e) => {
    e.preventDefault();
    if (!selectedAdmission) return;

    setActionLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/receptionist/admissions/${selectedAdmission.id}/pre-auth/`, {
        method: 'POST',
        body: JSON.stringify({
          policy_id: preAuthForm.policy_id,
          claimed_amount: preAuthForm.claimed_amount || selectedAdmission.bill?.total_amount,
        }),
      });

      if (res.ok) {
        const claimData = await res.json();
        showSuccess(`Pre-authorization claim dispatched! Ref: ${claimData.claim_reference_number}`);
        setPreAuthForm({ policy_id: '', claimed_amount: '' });
        setSelectedAdmission((prev) => ({
          ...prev,
          claim: claimData,
        }));
        loadAdmissions();
      } else {
        const err = await res.json();
        setError(err.detail || err.policy_id || 'Failed to submit pre-auth request.');
      }
    } catch {
      setError('Network error filing pre-authorization request.');
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <main className="dashboard-page" role="main">
      <div className="dashboard-page__container">
        {/* Header Banner */}
        <div className="dashboard-page__header">
          <div>
            <h1 className="dashboard-page__title">
              <Building2 size={28} className="text-primary" aria-hidden="true" />
              <span>Hospital Reception & Intake Desk</span>
            </h1>
            <p className="dashboard-page__subtitle">
              Desk Staff: <strong>{user?.username}</strong> &bull; City Health Clinic &bull; Fast In-Patient Check-in & Billing Ledger
            </p>
          </div>

          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <Button
              variant={showNotifs ? 'primary' : 'outline'}
              size="sm"
              icon={Bell}
              onClick={() => {
                setShowNotifs((v) => !v);
                loadNotifications();
              }}
            >
              Notifications ({notifications.filter((n) => !n.read).length})
            </Button>
            <Button
              variant="outline"
              size="sm"
              icon={RefreshCw}
              loading={loading}
              onClick={() => {
                loadAdmissions();
                loadPendingCheckups();
                loadBillingQueue();
                loadBeds();
                loadNotifications();
              }}
            >
              Refresh Desk
            </Button>
          </div>
        </div>

        {showNotifs && (
          <Card style={{ marginBottom: '16px' }}>
            <CardHeader>
              <CardTitle as="h2" icon={Bell}>Receptionist Notifications</CardTitle>
            </CardHeader>
            <CardContent>
              {notifications.length === 0 ? (
                <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted)' }}>No notifications yet.</p>
              ) : (
                <div style={{ display: 'grid', gap: '8px' }}>
                  {notifications.map((n) => (
                    <div key={n.id} style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', background: n.read ? 'transparent' : 'var(--color-bg-subtle)' }}>
                      <div>
                        <strong style={{ fontSize: '13px' }}>{n.message}</strong>
                        <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                          {n.type} &bull; {new Date(n.created_at).toLocaleString()}
                        </div>
                      </div>
                      {!n.read && (
                        <Button size="sm" variant="outline" onClick={() => handleMarkNotifRead(n.id)}>
                          Mark Read
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        )}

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

        {/* Quick Summary KPI Strip */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap: '12px',
            marginBottom: '16px',
          }}
        >
          <button
            type="button"
            onClick={() => { setActiveTab('billing'); loadPendingCheckups(); }}
            style={{
              textAlign: 'left',
              padding: '14px 16px',
              borderRadius: '12px',
              border: '1px solid var(--color-border)',
              background: 'var(--color-bg-surface)',
              cursor: 'pointer',
            }}
          >
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Checkups Ready to Bill</div>
            <strong style={{ fontSize: '22px' }}>{pendingCheckups.length}</strong>
          </button>
          <button
            type="button"
            onClick={() => { setActiveTab('billing'); setBillFilter('needs_check'); }}
            style={{
              textAlign: 'left',
              padding: '14px 16px',
              borderRadius: '12px',
              border: '1px solid var(--color-border)',
              background: 'var(--color-bg-surface)',
              cursor: 'pointer',
            }}
          >
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Needs Verification</div>
            <strong style={{ fontSize: '22px' }}>
              {billingQueue.filter((b) => ['DRAFT', 'draft', 'disputed'].includes(b.status)).length}
            </strong>
          </button>
          <button
            type="button"
            onClick={() => { setActiveTab('billing'); setBillFilter('ready_to_send'); }}
            style={{
              textAlign: 'left',
              padding: '14px 16px',
              borderRadius: '12px',
              border: '1px solid var(--color-border)',
              background: 'var(--color-bg-surface)',
              cursor: 'pointer',
            }}
          >
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Ready for Insurer</div>
            <strong style={{ fontSize: '22px' }}>
              {billingQueue.filter((b) => b.status === 'claim_pending' && !b.insurer_submission).length}
            </strong>
          </button>
          <button
            type="button"
            onClick={() => { setActiveTab('beds'); loadBeds(); }}
            style={{
              textAlign: 'left',
              padding: '14px 16px',
              borderRadius: '12px',
              border: '1px solid var(--color-border)',
              background: 'var(--color-bg-surface)',
              cursor: 'pointer',
            }}
          >
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Free / Total Beds</div>
            <strong style={{ fontSize: '22px' }}>
              {wards.flatMap((w) => w.beds).filter((b) => b.status === 'free').length} / {wards.flatMap((w) => w.beds).length}
            </strong>
          </button>
          <button
            type="button"
            onClick={() => { setActiveTab('admissions'); }}
            style={{
              textAlign: 'left',
              padding: '14px 16px',
              borderRadius: '12px',
              border: '1px solid var(--color-border)',
              background: 'var(--color-bg-surface)',
              cursor: 'pointer',
            }}
          >
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Active In-Patients</div>
            <strong style={{ fontSize: '22px' }}>{admissions.length}</strong>
          </button>
        </div>

        {/* Primary Tabs (Workflow Order) */}
        <div className="dashboard-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'billing'}
            onClick={() => {
              setActiveTab('billing');
              loadPendingCheckups();
              loadBillingQueue();
            }}
            className={`dashboard-tab ${activeTab === 'billing' ? 'is-active' : ''}`}
          >
            <DollarSign size={16} aria-hidden="true" />
            <span>Billing &amp; Insurance ({pendingCheckups.length + billingQueue.length})</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'beds'}
            onClick={() => {
              setActiveTab('beds');
              loadBeds();
            }}
            className={`dashboard-tab ${activeTab === 'beds' ? 'is-active' : ''}`}
          >
            <BedDouble size={16} aria-hidden="true" />
            <span>Bed Management</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'admissions'}
            onClick={() => {
              setActiveTab('admissions');
              setSelectedPatient(null);
            }}
            className={`dashboard-tab ${activeTab === 'admissions' ? 'is-active' : ''}`}
          >
            <Users size={16} aria-hidden="true" />
            <span>Active Admissions ({admissions.length})</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'intake'}
            onClick={() => setActiveTab('intake')}
            className={`dashboard-tab ${activeTab === 'intake' ? 'is-active' : ''}`}
          >
            <PlusCircle size={16} aria-hidden="true" />
            <span>Patient Intake &amp; Lookup</span>
          </button>
        </div>

        {/* TAB 1: ACTIVE IN-PATIENTS & BILLING LEDGER */}
        {activeTab === 'admissions' && (
          <div className="dashboard-split-layout">
            {/* Left: Admissions Master List */}
            <Card className="admissions-list-card">
              <CardHeader className="admissions-list-card__header">
                <CardTitle as="h2" icon={Users}>
                  Current In-Patients ({admissions.length})
                </CardTitle>
                <CardSubtitle>Select an episode to view or enter itemized billing charges.</CardSubtitle>
              </CardHeader>

              <CardContent>
                {admissions.length === 0 ? (
                  <div className="empty-state-box">
                    <Users size={36} className="text-muted" aria-hidden="true" />
                    <p>No active in-patient admissions recorded.</p>
                  </div>
                ) : (
                  <div className="admissions-feed">
                    {admissions.map((adm) => {
                      const isSelected = selectedAdmission?.id === adm.id;
                      return (
                        <div
                          key={adm.id}
                          onClick={() => setSelectedAdmission(adm)}
                          className={`admission-card-item ${isSelected ? 'is-selected' : ''}`}
                          role="button"
                          tabIndex={0}
                          aria-selected={isSelected}
                          onKeyDown={(e) => e.key === 'Enter' && setSelectedAdmission(adm)}
                        >
                          <div className="admission-card-item__top">
                            <strong className="admission-card-item__patient-name">{adm.patient_name}</strong>
                            <StatusChip status={adm.status} size="sm" />
                          </div>

                          <div className="admission-card-item__diagnosis">
                            <span>{adm.diagnosis}</span>
                          </div>

                          <div className="admission-card-item__bottom">
                            <span className="admission-card-item__doctor">
                              <Stethoscope size={13} aria-hidden="true" /> {adm.doctor_name || 'ER Attending'}
                            </span>
                            <span className="admission-card-item__bill">
                              ₹{Number(adm.bill?.total_amount || 0).toLocaleString()}
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Right: Admission Episode & Itemized Billing Detail */}
            <div className="admissions-detail-pane">
              {selectedAdmission ? (
                <Card className="admissions-detail-card">
                  <CardHeader className="admissions-detail-card__header">
                    <div>
                      <div className="admissions-detail-card__badges">
                        <StatusChip status={selectedAdmission.status} size="md" />
                        {selectedAdmission.bill?.status && (
                          <Badge variant="neutral">Bill: {selectedAdmission.bill.status}</Badge>
                        )}
                      </div>
                      <CardTitle as="h2" className="admissions-detail-card__patient-name">
                        {selectedAdmission.patient_name}
                      </CardTitle>
                      <CardSubtitle>
                        Admitted: {new Date(selectedAdmission.admission_date).toLocaleString()} &bull; Doctor: {selectedAdmission.doctor_name || 'ER Staff'}
                      </CardSubtitle>
                    </div>

                    <div className="admissions-detail-card__actions">
                      {selectedAdmission.status === 'ADMITTED' && (
                        <Button
                          variant="danger"
                          size="sm"
                          icon={UserCheck}
                          loading={actionLoading}
                          onClick={handleDischargePatient}
                        >
                          Discharge Patient
                        </Button>
                      )}
                    </div>
                  </CardHeader>

                  <CardContent>
                    {/* Clinical Overview Strip */}
                    <div className="episode-clinical-strip">
                      <div>
                        <span className="clinical-label">ADMITTING DIAGNOSIS</span>
                        <p className="episode-clinical-value">{selectedAdmission.diagnosis}</p>
                      </div>
                      {selectedAdmission.treatment && (
                        <div>
                          <span className="clinical-label">TREATMENT PROTOCOL</span>
                          <p className="episode-clinical-value">{selectedAdmission.treatment}</p>
                        </div>
                      )}
                    </div>

                    {/* Itemized Billing Ledger Table */}
                    <div className="billing-ledger-section">
                      <div className="billing-ledger-section__header">
                        <h3 className="billing-ledger-section__title">
                          <FileText size={18} aria-hidden="true" />
                          <span>Itemized Hospital Charges</span>
                        </h3>
                        <span className="billing-ledger-total">
                          Total: ₹{Number(selectedAdmission.bill?.total_amount || 0).toLocaleString()}
                        </span>
                      </div>

                      {/* Line Items Table */}
                      <div className="table-responsive">
                        <table className="clinical-table" role="table">
                          <thead>
                            <tr>
                              <th scope="col">Category</th>
                              <th scope="col">Description</th>
                              <th scope="col">Policy Coverage</th>
                              <th scope="col" style={{ textAlign: 'right' }}>Amount</th>
                              <th scope="col" style={{ textAlign: 'center' }}>Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {selectedAdmission.bill?.items?.length === 0 ? (
                              <tr>
                                <td colSpan={5} className="table-empty-row">
                                  No charges entered on this ledger yet.
                                </td>
                              </tr>
                            ) : (
                              selectedAdmission.bill?.items?.map((item) => (
                                <tr key={item.id}>
                                  <td>
                                    <Badge variant="neutral" size="sm">{item.category}</Badge>
                                  </td>
                                  <td>{item.description}</td>
                                  <td>
                                    {item.is_covered ? (
                                      <Badge variant="success" size="sm" icon={CheckCircle2}>Eligible</Badge>
                                    ) : (
                                      <Badge variant="warning" size="sm">Non-Payable</Badge>
                                    )}
                                  </td>
                                  <td style={{ textAlign: 'right', fontWeight: 600 }}>
                                    ₹{Number(item.amount).toLocaleString()}
                                  </td>
                                  <td style={{ textAlign: 'center' }}>
                                    {selectedAdmission.bill?.status !== 'FINALIZED' && (
                                      <button
                                        type="button"
                                        onClick={() => handleDeleteBillItem(item.id)}
                                        className="ui-btn-icon-danger"
                                        aria-label={`Delete charge ${item.description}`}
                                      >
                                        <Trash2 size={16} aria-hidden="true" />
                                      </button>
                                    )}
                                  </td>
                                </tr>
                              ))
                            )}
                          </tbody>
                        </table>
                      </div>

                      {/* Add Item Form (only if bill not finalized) */}
                      {selectedAdmission.bill?.status !== 'FINALIZED' && (
                        <form onSubmit={handleAddBillItem} className="add-bill-item-form">
                          <h4 className="add-bill-item-form__title">Add Ledger Charge</h4>
                          <div className="add-bill-item-form__grid">
                            <Input
                              placeholder="e.g. Laparoscopic Kit / Room Rent"
                              required
                              value={billItemForm.description}
                              onChange={(e) => setBillItemForm({ ...billItemForm, description: e.target.value })}
                            />
                            <Input
                              as="select"
                              value={billItemForm.category}
                              onChange={(e) => setBillItemForm({ ...billItemForm, category: e.target.value })}
                            >
                              <option value="ROOM">Room &amp; Bed Charges</option>
                              <option value="ICU">ICU &amp; Critical Care</option>
                              <option value="SURGERY">Surgical &amp; Operation Theatre</option>
                              <option value="MEDICINE">Pharmacy &amp; Medication</option>
                              <option value="XRAY">X-Ray &amp; Imaging</option>
                              <option value="LAB">Pathology &amp; Lab Tests</option>
                              <option value="CONSULTATION">Doctor Consultation</option>
                              <option value="NON_PAYABLE">Non-Payable Consumables</option>
                            </Input>
                            <Input
                              type="number"
                              step="0.01"
                              placeholder="Amount (₹)"
                              required
                              value={billItemForm.amount}
                              onChange={(e) => setBillItemForm({ ...billItemForm, amount: e.target.value })}
                            />
                            <Button
                              type="submit"
                              variant="primary"
                              size="md"
                              icon={Plus}
                              loading={actionLoading}
                            >
                              Add Charge
                            </Button>
                          </div>
                        </form>
                      )}
                    </div>

                    {/* Pre-Authorization & Insurance Dispatch Section */}
                    <div className="preauth-section">
                      <div className="preauth-section__header">
                        <h3 className="preauth-section__title">
                          <ShieldCheck size={18} className="text-primary" aria-hidden="true" />
                          <span>Insurance Carrier Pre-Authorization</span>
                        </h3>
                      </div>

                      {selectedAdmission.claim ? (
                        <div className="preauth-status-card">
                          <div className="preauth-status-card__top">
                            <div>
                              <span className="clinical-label">CLAIM REFERENCE NUMBER</span>
                              <strong className="preauth-ref">{selectedAdmission.claim.claim_reference_number}</strong>
                            </div>
                            <StatusChip status={selectedAdmission.claim.status} size="md" />
                          </div>
                          <div className="preauth-status-card__details">
                            <span>Carrier: <strong>{selectedAdmission.claim.company_name || selectedAdmission.claim.insurance_company_name || 'Insurer'}</strong></span>
                            <span>Claimed: <strong>₹{Number(selectedAdmission.claim.claimed_amount).toLocaleString()}</strong></span>
                            {Number(selectedAdmission.claim.settlement_amount || 0) > 0 && (
                              <span>
                                Approved Settlement: <strong>₹{Number(selectedAdmission.claim.settlement_amount).toLocaleString()}</strong>
                              </span>
                            )}
                          </div>
                        </div>
                      ) : (
                        <form onSubmit={handleSubmitPreAuth} className="preauth-form">
                          <p className="preauth-form__desc">
                            Dispatch this admission ledger to the patient's active insurer for coverage adjudication and sub-limit calculation.
                          </p>

                          {(!selectedAdmission.patient_policies || selectedAdmission.patient_policies.length === 0) && (
                            <div style={{ padding: '12px', borderRadius: '8px', border: '1px dashed var(--color-border)', background: 'var(--color-bg-subtle)', marginBottom: '12px', display: 'grid', gap: '8px' }}>
                              <strong style={{ fontSize: '13px' }}>No Active Policy Found for {selectedAdmission.patient_name} &mdash; Attach Insurance Policy</strong>
                              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '8px', alignItems: 'end' }}>
                                <Input
                                  as="select"
                                  label="Insurance Plan"
                                  value={linkPolicyForm.plan_id}
                                  onChange={(e) => setLinkPolicyForm((p) => ({ ...p, plan_id: e.target.value }))}
                                >
                                  <option value="">-- Select Plan --</option>
                                  {insurancePlans.map((pl) => (
                                    <option key={pl.id} value={pl.id}>
                                      {pl.company_name} &bull; {pl.name} (Up to ₹{Number(pl.max_coverage_limit).toLocaleString()})
                                    </option>
                                  ))}
                                </Input>
                                <Input
                                  label="Policy Number (Optional)"
                                  placeholder="Auto-generated if blank"
                                  value={linkPolicyForm.policy_number}
                                  onChange={(e) => setLinkPolicyForm((p) => ({ ...p, policy_number: e.target.value }))}
                                />
                                <Button type="button" variant="outline" size="md" icon={Plus} loading={actionLoading} onClick={handleLinkPolicyForAdmission}>
                                  Attach Policy
                                </Button>
                              </div>
                            </div>
                          )}

                          <div className="preauth-form__grid">
                            <Input
                              as="select"
                              label="Select Active Patient Insurance Policy"
                              required
                              value={preAuthForm.policy_id}
                              onChange={(e) => setPreAuthForm({ ...preAuthForm, policy_id: e.target.value })}
                            >
                              <option value="">-- Choose Patient Policy --</option>
                              {selectedAdmission.patient_policies?.map((pol) => (
                                <option key={pol.id} value={pol.id}>
                                  {pol.company_name} &bull; Policy #{pol.policy_number} (Coverage: ₹{Number(pol.max_coverage_limit || pol.sum_insured || 500000).toLocaleString()})
                                </option>
                              ))}
                            </Input>

                            <Input
                              label="Claimed Amount (Defaults to Total Ledger)"
                              type="number"
                              step="0.01"
                              placeholder={String(selectedAdmission.bill?.total_amount || '')}
                              value={preAuthForm.claimed_amount}
                              onChange={(e) => setPreAuthForm({ ...preAuthForm, claimed_amount: e.target.value })}
                            />
                          </div>

                          <Button
                            type="submit"
                            variant="primary"
                            size="md"
                            icon={Send}
                            loading={actionLoading}
                            disabled={!preAuthForm.policy_id}
                          >
                            Dispatch Pre-Auth Claim to Carrier
                          </Button>
                        </form>
                      )}
                    </div>
                  </CardContent>
                </Card>
              ) : (
                <Card className="admissions-empty-card">
                  <CardContent>
                    <Building2 size={44} className="text-muted" aria-hidden="true" />
                    <h3 className="admissions-empty-card__title">No Episode Selected</h3>
                    <p className="admissions-empty-card__desc">
                      Select an in-patient from the list on the left to view their clinical charges, add billing line items, or submit insurance pre-auth.
                    </p>
                  </CardContent>
                </Card>
              )}
            </div>
          </div>
        )}

        {/* TAB 2: PATIENT INTAKE & NEW ADMISSION */}
        {activeTab === 'intake' && (
          <div className="intake-pane">
            <Card className="intake-card">
              <CardHeader>
                <CardTitle as="h2" icon={Search}>
                  Patient Identity & NFC Tag Lookup
                </CardTitle>
                <CardSubtitle>
                  Scan the patient's NFC tag or search by Legal Name, Phone Number, or NFC Tag Token.
                </CardSubtitle>
              </CardHeader>

              <CardContent>
                <form onSubmit={handleSearchPatients} className="intake-search-form">
                  <Input
                    placeholder="Enter patient name (e.g. Alice), phone, or NFC token..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    icon={Search}
                  />
                  <Button
                    type="submit"
                    variant="primary"
                    size="md"
                    loading={searching}
                    icon={Search}
                  >
                    Search Patients
                  </Button>
                </form>

                {/* Patient Search Results */}
                {patients.length > 0 && (
                  <div className="patient-search-results">
                    <h3 className="patient-search-results__title">Matching Patient Profiles ({patients.length})</h3>
                    <div className="patient-search-results__grid">
                      {patients.map((p) => {
                        const isChosen = selectedPatient?.id === p.id;
                        return (
                          <div
                            key={p.id}
                            onClick={() => setSelectedPatient(p)}
                            className={`patient-search-card ${isChosen ? 'is-chosen' : ''}`}
                            role="button"
                            tabIndex={0}
                            aria-selected={isChosen}
                            onKeyDown={(e) => e.key === 'Enter' && setSelectedPatient(p)}
                          >
                            <div className="patient-search-card__header">
                              <div>
                                <strong className="patient-search-card__name">
                                  {p.first_name} {p.last_name || p.username}
                                </strong>
                                <span className="patient-search-card__phone">{p.phone || 'No phone'}</span>
                              </div>
                              <Badge variant="emergency" size="sm">
                                {p.blood_group}
                              </Badge>
                            </div>

                            <p className="patient-search-card__token">
                              NFC ID: <code>{p.nfc_id || `${p.tag_token?.slice(0, 14)}...`}</code>
                            </p>

                            <div className="patient-search-card__action">
                              <span className="patient-search-card__choose-text">
                                {isChosen ? 'Selected for Admission ✓' : 'Select for Admission →'}
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Admission Form for Selected Patient */}
                {selectedPatient && (
                  <form onSubmit={handleCreateAdmission} className="admission-create-form">
                    <div className="admission-create-form__patient-banner">
                      <CheckCircle2 size={20} className="text-success" aria-hidden="true" />
                      <div>
                        <strong>Ready to Admit: {selectedPatient.first_name} {selectedPatient.last_name || selectedPatient.username}</strong>
                        <span>Blood: {selectedPatient.blood_group} &bull; NFC ID: {selectedPatient.nfc_id || selectedPatient.tag_token}</span>
                      </div>
                    </div>

                    <div className="admission-create-form__fields">
                      <Input
                        as="select"
                        label="Assign Attending ER Physician"
                        value={admissionForm.doctor_id}
                        onChange={(e) => setAdmissionForm({ ...admissionForm, doctor_id: e.target.value })}
                      >
                        <option value="">-- Choose Attending Physician --</option>
                        {doctors.map((d) => (
                          <option key={d.id} value={d.id}>
                            Dr. {d.name} ({d.license_no}) {d.is_verified ? '✓ Verified' : ''}
                          </option>
                        ))}
                      </Input>

                      <Input
                        label="Admitting Diagnosis / Primary Complaint"
                        required
                        placeholder="e.g. Acute Appendicitis / Blunt Chest Trauma / Severe Anaphylaxis"
                        value={admissionForm.diagnosis}
                        onChange={(e) => setAdmissionForm({ ...admissionForm, diagnosis: e.target.value })}
                      />

                      <Input
                        label="Initial Treatment Plan & Ward Directive"
                        as="textarea"
                        rows={3}
                        placeholder="e.g. In-patient ward observation, IV fluids, laparoscopic consult scheduled."
                        value={admissionForm.treatment}
                        onChange={(e) => setAdmissionForm({ ...admissionForm, treatment: e.target.value })}
                      />
                    </div>

                    <div className="admission-create-form__footer">
                      <Button
                        variant="secondary"
                        size="md"
                        onClick={() => setSelectedPatient(null)}
                      >
                        Cancel Selection
                      </Button>
                      <Button
                        type="submit"
                        variant="primary"
                        size="md"
                        icon={Building2}
                        loading={actionLoading}
                      >
                        Confirm Hospital Admission & Open Ledger
                      </Button>
                    </div>
                  </form>
                )}
              </CardContent>
            </Card>
          </div>
        )}
        {/* TAB 3: COMPLETED CHECKUPS (VERIFY & GENERATE BILL), FIXED PRICE LIST & CLAIMS QUEUE */}
        {activeTab === 'billing' && (
          <div style={{ display: 'grid', gap: '16px' }}>
            {billingQueue.some((b) => (b.status === 'DRAFT' ? 'draft' : b.status) === 'claim_pending' && Boolean(b.confirmed_at) && b.claim_consent?.agreed === true && !b.insurer_submission) && (
              <Card style={{ border: '2px solid var(--color-primary)', background: 'var(--color-primary-tint, #eff6ff)' }}>
                <CardHeader>
                  <CardTitle as="h2" icon={Send}>
                    Ready to Send to Insurance Company ({billingQueue.filter((b) => (b.status === 'DRAFT' ? 'draft' : b.status) === 'claim_pending' && Boolean(b.confirmed_at) && b.claim_consent?.agreed === true && !b.insurer_submission).length})
                  </CardTitle>
                  <CardSubtitle>
                    These patients confirmed their bill and selected Yes for Insurance Claim Consent. Click below to forward each claim to the Insurer Portal.
                  </CardSubtitle>
                </CardHeader>
                <CardContent style={{ display: 'grid', gap: '10px' }}>
                  {billingQueue
                    .filter((b) => (b.status === 'DRAFT' ? 'draft' : b.status) === 'claim_pending' && Boolean(b.confirmed_at) && b.claim_consent?.agreed === true && !b.insurer_submission)
                    .map((readyBill) => (
                      <div key={readyBill.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', padding: '12px', borderRadius: '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-surface, #fff)' }}>
                        <div>
                          <strong>Bill #{readyBill.id} &bull; {readyBill.patient_name} &bull; ₹{Number(readyBill.total_amount).toLocaleString()}</strong>
                          <div style={{ fontSize: '12.5px', color: 'var(--color-text-muted)' }}>
                            {readyBill.diagnosis} &bull; Patient Confirmed &amp; Consent: Yes
                          </div>
                        </div>
                        <Button size="md" variant="primary" icon={Send} loading={actionLoading} onClick={() => handleSendClaimToInsurer(readyBill.id)}>
                          Send to Insurance Company
                        </Button>
                      </div>
                    ))}
                </CardContent>
              </Card>
            )}
            <Card>
              <CardHeader style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '10px' }}>
                <div>
                  <CardTitle as="h2" icon={ShieldCheck}>
                    Completed Checkups &mdash; Patient Verification &amp; Generate Bill ({pendingCheckups.length})
                  </CardTitle>
                  <CardSubtitle>
                    Doctor checkups arrive here automatically. Verify physical patient identity and generate fixed-price bills for Doctor, Medicines, and X-Rays.
                  </CardSubtitle>
                </div>
                <Button size="sm" variant="outline" onClick={() => setShowFixedTariff((v) => !v)}>
                  {showFixedTariff ? 'Hide Fixed Price Schedule' : 'View Fixed Price Schedule (Doctor / Medicine / X-Ray)'}
                </Button>
              </CardHeader>
              <CardContent>
                {showFixedTariff && (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', marginBottom: '16px', padding: '12px', borderRadius: '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                    <div>
                      <strong style={{ display: 'block', fontSize: '13px', marginBottom: '6px' }}>Doctor Consultation Fees (Fixed)</strong>
                      {(fixedTariff.doctor || []).map((d) => (
                        <div key={d.code} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12.5px', padding: '2px 0' }}>
                          <span>{d.label}</span>
                          <strong>₹{Number(d.amount).toLocaleString()}</strong>
                        </div>
                      ))}
                    </div>
                    <div>
                      <strong style={{ display: 'block', fontSize: '13px', marginBottom: '6px' }}>Medicine Prices (Fixed)</strong>
                      {(fixedTariff.medicines || []).map((m) => (
                        <div key={m.code} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12.5px', padding: '2px 0' }}>
                          <span>{m.label}</span>
                          <strong>₹{Number(m.amount).toLocaleString()}</strong>
                        </div>
                      ))}
                      {(fixedTariff.default_medicine || []).map((m) => (
                        <div key={m.code} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12.5px', padding: '2px 0', color: 'var(--color-text-muted)' }}>
                          <span>Other Prescribed Medicine</span>
                          <strong>₹{Number(m.amount).toLocaleString()}</strong>
                        </div>
                      ))}
                    </div>
                    <div>
                      <strong style={{ display: 'block', fontSize: '13px', marginBottom: '6px' }}>X-Rays &amp; Scans (Fixed)</strong>
                      {(fixedTariff.xrays || []).map((x) => (
                        <div key={x.code} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12.5px', padding: '2px 0' }}>
                          <span>{x.label}</span>
                          <strong>₹{Number(x.amount).toLocaleString()}</strong>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {pendingCheckups.length === 0 ? (
                  <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted)' }}>
                    No completed doctor checkups waiting for bill generation.
                  </p>
                ) : (
                  <div style={{ display: 'grid', gap: '14px' }}>
                    {pendingCheckups.map((pc) => {
                      const cf = checkupForms[pc.visit_id] || {
                        identityConfirmed: false,
                        consultationType: pc.consultation_type || 'CONSULTATION',
                        extraMedicines: [],
                        extraXrays: [],
                        pickedMedicine: '',
                        pickedXray: '',
                      };
                      const updateCf = (patch) => setCheckupForms((prev) => ({
                        ...prev,
                        [pc.visit_id]: { ...cf, ...patch },
                      }));
                      const selectedDocTariff = (fixedTariff.doctor || []).find((d) => d.code === (cf.consultationType || 'CONSULTATION'));
                      const extraMedObjs = (cf.extraMedicines || []).map((label) => (fixedTariff.medicines || []).find((m) => m.label === label)).filter(Boolean);
                      const extraXrayObjs = (cf.extraXrays || []).map((label) => (fixedTariff.xrays || []).find((x) => x.label === label)).filter(Boolean);
                      const baseDoctorAmount = Number(pc.fixed_items_preview?.[0]?.amount || 500);
                      const adjustedDoctorAmount = selectedDocTariff ? Number(selectedDocTariff.amount) : baseDoctorAmount;
                      const previewSum = Number(pc.preview_total || 0)
                        - baseDoctorAmount
                        + adjustedDoctorAmount
                        + extraMedObjs.reduce((s, m) => s + Number(m.amount), 0)
                        + extraXrayObjs.reduce((s, x) => s + Number(x.amount), 0);

                      return (
                        <div key={pc.visit_id} style={{ padding: '16px', borderRadius: '12px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '10px' }}>
                            <div>
                              <strong style={{ fontSize: '16px' }}>{pc.patient_name}</strong>
                              <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                                Checkup #{pc.visit_id} &bull; NFC: {pc.nfc_id || 'N/A'} &bull; {pc.doctor_name} &bull; {new Date(pc.visit_date).toLocaleDateString()}
                              </div>
                            </div>
                            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }}>
                              <Badge variant={pc.blood_group_mismatch ? 'emergency' : 'success'} size="sm">
                                {pc.blood_group_mismatch ? 'Blood Mismatch (Blocked)' : `Record: ${pc.blood_group_status}`}
                              </Badge>
                              <Badge variant="primary" size="sm">Fixed Total: ₹{previewSum.toLocaleString()}</Badge>
                            </div>
                          </div>

                          <div style={{ fontSize: '13px', marginBottom: '10px', display: 'grid', gap: '4px' }}>
                            <div><strong>Diagnosis:</strong> {pc.diagnosis}</div>
                            <div><strong>Treatment:</strong> {pc.treatment || 'Standard clinical care'}</div>
                          </div>

                          <label style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-surface, #fff)', marginBottom: '12px', cursor: 'pointer' }}>
                            <input
                              type="checkbox"
                              checked={Boolean(cf.identityConfirmed)}
                              onChange={(e) => updateCf({ identityConfirmed: e.target.checked })}
                            />
                            <span style={{ fontSize: '13px' }}>
                              <strong>Identity Check:</strong> Physical patient in front of me matches <strong>{pc.patient_name}</strong> on record.
                            </span>
                          </label>

                          <div className="table-responsive" style={{ marginBottom: '10px' }}>
                            <table className="clinical-table">
                              <thead>
                                <tr>
                                  <th>Category</th>
                                  <th>Fixed Tariff Item</th>
                                  <th style={{ textAlign: 'right' }}>Fixed Price</th>
                                </tr>
                              </thead>
                              <tbody>
                                {pc.fixed_items_preview.map((it, idx) => (
                                  <tr key={idx}>
                                    <td><Badge variant="neutral" size="sm">{it.category}</Badge></td>
                                    <td>{idx === 0 && selectedDocTariff ? `${selectedDocTariff.label} (${pc.doctor_name})` : it.description}</td>
                                    <td style={{ textAlign: 'right' }}>₹{(idx === 0 ? adjustedDoctorAmount : Number(it.amount)).toLocaleString()}</td>
                                  </tr>
                                ))}
                                {extraMedObjs.map((m, i) => (
                                  <tr key={`xm-${i}`}>
                                    <td><Badge variant="neutral" size="sm">MEDICINE</Badge></td>
                                    <td>Medicine: {m.label}</td>
                                    <td style={{ textAlign: 'right' }}>₹{Number(m.amount).toLocaleString()}</td>
                                  </tr>
                                ))}
                                {extraXrayObjs.map((x, i) => (
                                  <tr key={`xx-${i}`}>
                                    <td><Badge variant="neutral" size="sm">{x.category}</Badge></td>
                                    <td>Imaging / Test: {x.label}</td>
                                    <td style={{ textAlign: 'right' }}>₹{Number(x.amount).toLocaleString()}</td>
                                  </tr>
                                ))}
                                <tr>
                                  <td colSpan={2}><strong>Fixed Total</strong></td>
                                  <td style={{ textAlign: 'right' }}><strong>₹{previewSum.toLocaleString()}</strong></td>
                                </tr>
                              </tbody>
                            </table>
                          </div>

                          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '8px', alignItems: 'end', marginBottom: '12px' }}>
                            <Input
                              as="select"
                              label="Doctor Fee (Fixed)"
                              value={cf.consultationType || 'CONSULTATION'}
                              onChange={(e) => updateCf({ consultationType: e.target.value })}
                            >
                              {(fixedTariff.doctor || []).map((d) => (
                                <option key={d.code} value={d.code}>{d.label} (₹{Number(d.amount).toLocaleString()})</option>
                              ))}
                            </Input>
                            <div style={{ display: 'flex', gap: '6px', alignItems: 'end' }}>
                              <Input
                                as="select"
                                label="Add Fixed Medicine"
                                value={cf.pickedMedicine || ''}
                                onChange={(e) => updateCf({ pickedMedicine: e.target.value })}
                              >
                                <option value="">-- Select medicine --</option>
                                {(fixedTariff.medicines || []).map((m) => (
                                  <option key={m.code} value={m.label}>{m.label} (₹{Number(m.amount).toLocaleString()})</option>
                                ))}
                              </Input>
                              <Button
                                size="sm"
                                variant="outline"
                                type="button"
                                onClick={() => {
                                  if (!cf.pickedMedicine) return;
                                  updateCf({ extraMedicines: [...(cf.extraMedicines || []), cf.pickedMedicine], pickedMedicine: '' });
                                }}
                              >
                                + Med
                              </Button>
                            </div>
                            <div style={{ display: 'flex', gap: '6px', alignItems: 'end' }}>
                              <Input
                                as="select"
                                label="Add Fixed X-Ray / Scan"
                                value={cf.pickedXray || ''}
                                onChange={(e) => updateCf({ pickedXray: e.target.value })}
                              >
                                <option value="">-- Select X-Ray --</option>
                                {(fixedTariff.xrays || []).map((x) => (
                                  <option key={x.code} value={x.label}>{x.label} (₹{Number(x.amount).toLocaleString()})</option>
                                ))}
                              </Input>
                              <Button
                                size="sm"
                                variant="outline"
                                type="button"
                                onClick={() => {
                                  if (!cf.pickedXray || (cf.extraXrays || []).includes(cf.pickedXray)) return;
                                  updateCf({ extraXrays: [...(cf.extraXrays || []), cf.pickedXray], pickedXray: '' });
                                }}
                              >
                                + X-Ray
                              </Button>
                            </div>
                          </div>

                          <Button
                            size="md"
                            variant="primary"
                            icon={FileText}
                            loading={actionLoading}
                            disabled={pc.blood_group_mismatch}
                            onClick={() => handleGenerateBillFromCheckup(pc)}
                          >
                            Generate Bill (₹{previewSum.toLocaleString()})
                          </Button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle as="h2" icon={DollarSign}>
                  Bill Verification &amp; Claims Queue ({billingQueue.length})
                </CardTitle>
              <CardSubtitle>
                Shows only patient name, visit date, diagnosis, treatment, and itemized charges (no photo or clinical history). Claims require patient confirmation and Consent=Yes.
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '16px' }}>
                {[
                  { key: 'all', label: 'All Bills' },
                  { key: 'needs_check', label: 'Needs Check' },
                  { key: 'awaiting_patient', label: 'Waiting on Patient' },
                  { key: 'ready_to_send', label: 'Ready for Insurer' },
                  { key: 'submitted', label: 'Sent / Decided' },
                ].map((f) => (
                  <Button
                    key={f.key}
                    size="sm"
                    variant={billFilter === f.key ? 'primary' : 'outline'}
                    onClick={() => setBillFilter(f.key)}
                  >
                    {f.label}
                  </Button>
                ))}
              </div>

              {billingQueue.length === 0 ? (
                <div className="empty-state-box">
                  <FileText size={36} className="text-muted" aria-hidden="true" />
                  <p>No bills queued for verification yet.</p>
                </div>
              ) : (
                <div style={{ display: 'grid', gap: '16px' }}>
                  {billingQueue
                    .filter((qb) => {
                      const st = qb.status === 'DRAFT' ? 'draft' : qb.status;
                      if (billFilter === 'needs_check') return st === 'draft' || st === 'disputed' || st === 'verified';
                      if (billFilter === 'awaiting_patient') return st === 'awaiting_patient' || st === 'confirmed';
                      if (billFilter === 'ready_to_send') return st === 'claim_pending' && !qb.insurer_submission;
                      if (billFilter === 'submitted') return ['sent', 'accepted', 'rejected', 'self_pay', 'PAID'].includes(st) || Boolean(qb.insurer_submission);
                      return true;
                    })
                    .map((qb) => {
                    const isEditing = editingBillId === qb.id;
                    const sub = qb.insurer_submission;
                    const normStatus = qb.status === 'DRAFT' ? 'draft' : qb.status;
                    const isEditable = !['sent', 'accepted', 'rejected', 'rejected_by_receptionist', 'PAID', 'APPROVED', 'REJECTED'].includes(normStatus);
                    const canVerify = normStatus === 'draft' || normStatus === 'disputed';
                    const canReject = normStatus === 'draft' || normStatus === 'verified' || normStatus === 'disputed';
                    const canMergeDischarge = !['sent', 'accepted', 'rejected', 'rejected_by_receptionist', 'PAID', 'APPROVED', 'REJECTED'].includes(normStatus);
                    const canSendClaim = normStatus === 'claim_pending' && Boolean(qb.confirmed_at) && qb.claim_consent?.agreed === true && !sub;
                    const dForm = dischargeForms[qb.id] || {};
                    return (
                      <div key={qb.id} style={{ padding: '16px', borderRadius: '12px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '10px' }}>
                          <div>
                            <strong style={{ fontSize: '16px' }}>{qb.patient_name}</strong>
                            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                              Bill #{qb.id} &bull; Date: {new Date(qb.visit_date).toLocaleDateString()} &bull; {qb.bed_label ? `Bed: ${qb.bed_label} • ` : ''}Verification: {qb.verification_status}
                            </div>
                          </div>
                          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }}>
                            {qb.changed_after_confirmation && (
                              <Badge variant="warning" size="sm">changed after confirmation</Badge>
                            )}
                            <Badge variant={qb.confirmed_at ? 'success' : 'warning'} size="sm">
                              {qb.confirmation_flag}
                            </Badge>
                            <Badge variant={['accepted', 'APPROVED', 'confirmed', 'claim_pending'].includes(normStatus) ? 'success' : ['rejected', 'rejected_by_receptionist', 'disputed'].includes(normStatus) ? 'emergency' : 'primary'} size="sm">
                              {formatWorkflowStatus(normStatus)}
                            </Badge>
                            {qb.claim_consent && (
                              <Badge variant={qb.claim_consent.agreed ? 'success' : 'neutral'} size="sm">
                                Consent: {qb.claim_consent.agreed ? 'Yes' : 'No (Self-Pay)'}
                              </Badge>
                            )}
                            {sub && (
                              <Badge variant={sub.status === 'accepted' ? 'success' : sub.status === 'rejected' ? 'emergency' : sub.status === 'more_info_requested' ? 'warning' : 'primary'} size="sm">
                                Insurer: {sub.review_status || sub.status} ({sub.claim_reference || sub.response_json?.reference_id || 'mock'})
                              </Badge>
                            )}
                          </div>
                        </div>

                        <div style={{ fontSize: '13px', marginBottom: '10px', display: 'grid', gap: '4px' }}>
                          <div><strong>Diagnosis:</strong> {qb.diagnosis}</div>
                          <div><strong>Treatment:</strong> {qb.treatment || 'Standard clinical care'}</div>
                        </div>

                        {sub?.more_info_message && (
                          <Alert variant="warning" style={{ marginBottom: '10px' }}>
                            Insurer Requested Info: {sub.more_info_message}
                          </Alert>
                        )}
                        {sub?.decision_reason && (
                          <Alert variant={sub.status === 'accepted' ? 'success' : 'danger'} style={{ marginBottom: '10px' }}>
                            Insurer Decision Note: {sub.decision_reason}
                          </Alert>
                        )}

                        {qb.dispute_note && (
                          <Alert variant="warning" style={{ marginBottom: '10px' }}>
                            Patient Dispute Note: {qb.dispute_note}
                          </Alert>
                        )}

                        {isEditing ? (
                          <div style={{ display: 'grid', gap: '8px', marginBottom: '10px' }}>
                            {editBillItems.map((it, idx) => (
                              <div key={idx} style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr auto', gap: '8px', alignItems: 'center' }}>
                                <Input
                                  value={it.description}
                                  onChange={(e) => { const n = [...editBillItems]; n[idx].description = e.target.value; setEditBillItems(n); }}
                                />
                                <Input
                                  as="select"
                                  value={it.origin || 'visit'}
                                  onChange={(e) => { const n = [...editBillItems]; n[idx].origin = e.target.value; setEditBillItems(n); }}
                                >
                                  <option value="visit">visit</option>
                                  <option value="discharge">discharge</option>
                                </Input>
                                <Input
                                  type="number"
                                  step="0.01"
                                  value={it.amount}
                                  onChange={(e) => { const n = [...editBillItems]; n[idx].amount = e.target.value; setEditBillItems(n); }}
                                />
                                <button
                                  type="button"
                                  className="ui-btn-icon-danger"
                                  onClick={() => setEditBillItems(editBillItems.filter((_, i) => i !== idx))}
                                  aria-label="Remove item"
                                >
                                  <Trash2 size={14} />
                                </button>
                              </div>
                            ))}
                            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                              <Button size="sm" variant="outline" icon={Plus} onClick={() => setEditBillItems([...editBillItems, { description: '', category: 'OTHER', origin: 'visit', amount: '' }])}>
                                Add Item
                              </Button>
                              <Button size="sm" variant="primary" loading={actionLoading} onClick={() => handleSaveQueueBillItems(qb.id)}>
                                Save Line Items
                              </Button>
                              <Button size="sm" variant="secondary" onClick={() => setEditingBillId(null)}>
                                Cancel
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <div className="table-responsive" style={{ marginBottom: '10px' }}>
                            <table className="clinical-table">
                              <thead>
                                <tr>
                                  <th>Line Item</th>
                                  <th>Origin</th>
                                  <th style={{ textAlign: 'right' }}>Amount</th>
                                </tr>
                              </thead>
                              <tbody>
                                {qb.items.map((it) => (
                                  <tr key={it.id}>
                                    <td>{it.description}</td>
                                    <td>
                                      <Badge variant={it.origin === 'discharge' ? 'warning' : 'neutral'} size="sm">
                                        {it.origin || 'visit'}
                                      </Badge>
                                    </td>
                                    <td style={{ textAlign: 'right' }}>₹{Number(it.amount).toLocaleString()}</td>
                                  </tr>
                                ))}
                                <tr>
                                  <td colSpan={2}><strong>Combined Total</strong></td>
                                  <td style={{ textAlign: 'right' }}><strong>₹{Number(qb.total_amount).toLocaleString()}</strong></td>
                                </tr>
                              </tbody>
                            </table>
                          </div>
                        )}

                        {/* Step Actions: Verify, Edit, Reject */}
                        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center', marginBottom: '10px' }}>
                          {canVerify && (
                            <Button size="sm" variant="primary" icon={Check} loading={actionLoading} onClick={() => handleVerifyQueueBill(qb.id)}>
                              Verify Bill
                            </Button>
                          )}
                          {(normStatus === 'draft' || normStatus === 'verified') && (
                            <Button size="sm" variant="primary" icon={Send} loading={actionLoading} onClick={() => handleSendBillToPatient(qb.id)}>
                              Send to Patient
                            </Button>
                          )}
                          {isEditable && !isEditing && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => {
                                setEditingBillId(qb.id);
                                setEditBillItems(qb.items.map((i) => ({ description: i.description, category: i.category || 'OTHER', origin: i.origin || 'visit', amount: i.amount })));
                              }}
                            >
                              Edit Items
                            </Button>
                          )}
                          {canReject && (
                            <>
                              <Input
                                placeholder="Rejection reason (required)"
                                value={rejectReasons[qb.id] || ''}
                                onChange={(e) => setRejectReasons({ ...rejectReasons, [qb.id]: e.target.value })}
                              />
                              <Button size="sm" variant="danger" loading={actionLoading} onClick={() => handleRejectQueueBill(qb.id)}>
                                Reject
                              </Button>
                            </>
                          )}
                        </div>

                        {/* Step 4: Collapsible Discharge Charges */}
                        {canMergeDischarge && (
                          <div style={{ marginBottom: '10px' }}>
                            <Button
                              size="sm"
                              variant="outline"
                              icon={Plus}
                              onClick={() => setOpenDischargeBillId(openDischargeBillId === qb.id ? null : qb.id)}
                            >
                              {openDischargeBillId === qb.id ? 'Hide Discharge Form' : 'Add Discharge / Ward Charges'}
                            </Button>
                            {openDischargeBillId === qb.id && (
                              <div style={{ marginTop: '8px', padding: '12px', borderRadius: '8px', border: '1px dashed var(--color-border)', display: 'grid', gap: '8px' }}>
                                <strong style={{ fontSize: '12.5px' }}>Merge Discharge Charges into Combined Bill #{qb.id}</strong>
                                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '8px', alignItems: 'end' }}>
                                  <Input
                                    type="number"
                                    min="1"
                                    label="Days Stayed"
                                    placeholder="e.g. 2"
                                    value={dForm.days_stayed || ''}
                                    onChange={(e) => setDischargeForms((p) => ({ ...p, [qb.id]: { ...dForm, days_stayed: e.target.value } }))}
                                  />
                                  <Input
                                    label="Procedure / Med Item"
                                    placeholder="e.g. Discharge Rx Kit"
                                    value={dForm.description || ''}
                                    onChange={(e) => setDischargeForms((p) => ({ ...p, [qb.id]: { ...dForm, description: e.target.value } }))}
                                  />
                                  <Input
                                    type="number"
                                    step="0.01"
                                    label="Amount (₹)"
                                    placeholder="e.g. 950"
                                    value={dForm.amount || ''}
                                    onChange={(e) => setDischargeForms((p) => ({ ...p, [qb.id]: { ...dForm, amount: e.target.value } }))}
                                  />
                                  <Button size="sm" variant="primary" icon={Plus} loading={actionLoading} onClick={() => handleAddDischargeToBill(qb.id)}>
                                    Merge &amp; Notify Patient
                                  </Button>
                                </div>
                              </div>
                            )}
                          </div>
                        )}

                        {/* Step 7: Send to Insurance Company (After Patient Confirmation + Consent=Yes) */}
                        {canSendClaim ? (
                          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center', marginTop: '4px' }}>
                            <Button size="sm" variant="primary" icon={Send} loading={actionLoading} onClick={() => handleSendClaimToInsurer(qb.id)}>
                              Send to Insurance Company
                            </Button>
                            <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                              Routes to Insurer Claims Queue for Step 1 AI &amp; Step 2 review.
                            </span>
                          </div>
                        ) : (normStatus === 'awaiting_patient' || normStatus === 'confirmed') && !sub && (
                          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center', marginTop: '4px' }}>
                            <Button size="sm" variant="outline" icon={Send} disabled>
                              Send to Insurance Company
                            </Button>
                            <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                              {normStatus === 'awaiting_patient'
                                ? 'Waiting for patient to confirm bill and answer insurance claim consent in Patient Portal.'
                                : 'Waiting for patient to select Yes on Insurance Claim Consent in Patient Portal.'}
                            </span>
                          </div>
                        )}

                        {sub?.status === 'rejected' && sub.response_json?.reason && (
                          <Alert variant="danger" style={{ marginTop: '8px' }}>
                            Insurer Rejection Reason: {sub.response_json.reason}
                          </Alert>
                        )}
                        {normStatus === 'rejected_by_receptionist' && qb.rejection_reason && (
                          <Alert variant="danger" style={{ marginTop: '8px' }}>
                            Rejected by Receptionist: {qb.rejection_reason}
                          </Alert>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
          </div>
        )}

        {/* TAB 4: BED MANAGEMENT GRID */}
        {activeTab === 'beds' && (
          <Card>
            <CardHeader>
              <CardTitle as="h2" icon={BedDouble}>
                Hospital Bed Management
              </CardTitle>
              <CardSubtitle>
                Assign patients to free beds, transfer, discharge (moves bed to cleaning), and mark beds cleaned.
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '16px' }}>
                {['all', 'free', 'occupied', 'cleaning'].map((st) => (
                  <Button
                    key={st}
                    size="sm"
                    variant={bedFilter === st ? 'primary' : 'outline'}
                    onClick={() => setBedFilter(st)}
                  >
                    {st.charAt(0).toUpperCase() + st.slice(1)}
                  </Button>
                ))}
              </div>

              {assignBed && (
                <div style={{ padding: '14px', borderRadius: '10px', border: '1px solid var(--color-primary)', background: 'var(--color-bg-subtle)', marginBottom: '16px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                    <strong>Assign Patient to {assignBed.ward_name} — {assignBed.label}</strong>
                    <Button size="sm" variant="outline" onClick={() => setAssignBed(null)}>Cancel</Button>
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '8px', marginBottom: '8px' }}>
                    <Input
                      label="Search Patient by Name or NFC Token"
                      placeholder="e.g. Alice or anWsFn..."
                      value={assignTokenOrName}
                      onChange={(e) => handleAssignBedLookup(e.target.value)}
                    />
                    <Input
                      label="Admission Diagnosis"
                      value={assignDiagnosis}
                      onChange={(e) => setAssignDiagnosis(e.target.value)}
                    />
                  </div>
                  {assignMatches.length > 0 && (
                    <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                      {assignMatches.map((pat) => (
                        <Button key={pat.id} size="sm" variant="primary" loading={actionLoading} onClick={() => handleAssignBedSubmit(pat)}>
                          Assign {pat.name} ({pat.blood_group})
                        </Button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {wards.length === 0 ? (
                <p style={{ margin: 0, color: 'var(--color-text-muted)' }}>No wards or beds configured.</p>
              ) : (
                <div style={{ display: 'grid', gap: '18px' }}>
                  {wards.map((ward) => {
                    const visibleBeds = ward.beds.filter((b) => bedFilter === 'all' || b.status === bedFilter);
                    const allFreeBeds = wards.flatMap((w) => w.beds.filter((b) => b.status === 'free'));
                    return (
                      <div key={ward.id}>
                        <h3 style={{ fontSize: '15px', marginBottom: '10px' }}>{ward.name}</h3>
                        {visibleBeds.length === 0 ? (
                          <p style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>No beds match filter &quot;{bedFilter}&quot;.</p>
                        ) : (
                          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '12px' }}>
                            {visibleBeds.map((bed) => {
                              const adm = bed.active_admission;
                              const badgeVar = bed.status === 'free' ? 'success' : bed.status === 'occupied' ? 'emergency' : 'warning';
                              return (
                                <div key={bed.id} style={{ padding: '12px', borderRadius: '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)', display: 'grid', gap: '8px' }}>
                                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                    <strong>{bed.label}</strong>
                                    <Badge variant={badgeVar} size="sm">{bed.status}</Badge>
                                  </div>
                                  {adm && (
                                    <div style={{ fontSize: '12px' }}>
                                      <div><strong>Patient:</strong> {adm.patient_name}</div>
                                      <div style={{ color: 'var(--color-text-muted)' }}>
                                        Admitted: {new Date(adm.admitted_at).toLocaleDateString()}
                                      </div>
                                    </div>
                                  )}
                                  {bed.status === 'free' && (
                                    <Button size="sm" variant="primary" onClick={() => setAssignBed(bed)}>
                                      Assign Patient
                                    </Button>
                                  )}
                                  {bed.status === 'occupied' && adm && (
                                    <div style={{ display: 'grid', gap: '6px' }}>
                                      <div style={{ display: 'flex', gap: '6px' }}>
                                        <select
                                          className="ui-input-control"
                                          style={{ fontSize: '12px', padding: '4px 6px' }}
                                          value={transferTargets[adm.id] || ''}
                                          onChange={(e) => setTransferTargets((p) => ({ ...p, [adm.id]: e.target.value }))}
                                        >
                                          <option value="">Transfer to…</option>
                                          {allFreeBeds.map((fb) => (
                                            <option key={fb.id} value={fb.id}>{fb.ward_name} - {fb.label}</option>
                                          ))}
                                        </select>
                                        <Button size="sm" variant="outline" loading={actionLoading} onClick={() => handleTransferBed(adm.id)}>
                                          Move
                                        </Button>
                                      </div>
                                      <Button size="sm" variant="danger" loading={actionLoading} onClick={() => handleDischargeFromBed(adm.id)}>
                                        Discharge Bed
                                      </Button>
                                    </div>
                                  )}
                                  {bed.status === 'cleaning' && (
                                    <Button size="sm" variant="secondary" loading={actionLoading} onClick={() => handleMarkBedCleaned(bed.id)}>
                                      Mark Cleaned (Free)
                                    </Button>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </main>
  );
}
