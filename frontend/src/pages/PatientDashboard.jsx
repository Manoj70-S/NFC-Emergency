import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiRequest, API_BASE, getAuthenticatedDownloadUrl } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  User,
  Heart,
  Phone,
  MapPin,
  RefreshCw,
  Plus,
  Trash2,
  Lock,
  ExternalLink,
  Copy,
  Check,
  AlertTriangle,
  FileText,
  Activity,
  ShieldCheck,
  Building2,
  CreditCard,
  CheckCircle2,
  Bot,
  Bell,
  Eye,
  EyeOff,
  AlertCircle,
  ShieldAlert,
  ChevronDown,
  ChevronUp,
  Upload,
  Camera,
  Download,
  Image as ImageIcon,
  Pencil,
  X,
} from 'lucide-react';

import Button from '../components/ui/Button';
import { formatWorkflowStatus, formatOriginLabel } from '../utils/statusLabels';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import StatusChip from '../components/ui/StatusChip';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';
import ProtectedImage from '../components/ui/ProtectedImage';
import EmailVerificationBanner from '../components/EmailVerificationBanner';
import { Skeleton } from '../components/ui/Skeleton';

function maskPhoneNumber(phone) {
  if (!phone) return '';
  const trimmed = phone.trim();
  if (trimmed.length <= 4) return trimmed;
  const last4 = trimmed.slice(-4);
  const prefixMatch = trimmed.match(/^(\+\d{1,3}\s?)/);
  const prefix = prefixMatch ? prefixMatch[0] : '';
  return `${prefix}•••••• ${last4}`;
}

function maskName(name) {
  if (!name || typeof name !== 'string') return '';
  const parts = name.trim().split(/\s+/);
  return parts
    .map((w) => {
      const clean = w.replace(/[.,;:?!]/g, '');
      if (!clean) return '';
      if (clean.length <= 1) return `${clean}*****`;
      return `${clean[0]}*****${clean[clean.length - 1]}`;
    })
    .filter(Boolean)
    .join(' ');
}

export default function PatientDashboard() {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState('health');

  const [profile, setProfile] = useState(null);
  const [contacts, setContacts] = useState([]);
  const [records, setRecords] = useState([]);
  const [admissions, setAdmissions] = useState([]);
  const [meBills, setMeBills] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [showNotifs, setShowNotifs] = useState(false);
  const [disputeNotes, setDisputeNotes] = useState({});
  const [billActionLoading, setBillActionLoading] = useState(false);
  const [payLoading, setPayLoading] = useState(false);
  const [expandedBillId, setExpandedBillId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saveLoading, setSaveLoading] = useState(false);
  const [regenLoading, setRegenLoading] = useState(false);
  const [lostLoading, setLostLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [copiedNfcId, setCopiedNfcId] = useState(false);
  const [message, setMessage] = useState(null);
  const [error, setError] = useState(null);

  // Photo management state
  const [photoFile, setPhotoFile] = useState(null);
  const [photoPreview, setPhotoPreview] = useState(null);
  const [photoLoading, setPhotoLoading] = useState(false);
  const [photoError, setPhotoError] = useState(null);

  // Privacy settings, Scan alerts, Access History & AI health summary
  const [scanAlerts, setScanAlerts] = useState([]);
  const [scanFromDate, setScanFromDate] = useState('');
  const [scanToDate, setScanToDate] = useState('');
  const [showAllAlerts, setShowAllAlerts] = useState(false);
  const [accessLogs, setAccessLogs] = useState([]);
  const [showAllAuditLogs, setShowAllAuditLogs] = useState(false);
  const [documents, setDocuments] = useState([]);
  const [docFile, setDocFile] = useState(null);
  const [docTitle, setDocTitle] = useState('');
  const [uploadingDoc, setUploadingDoc] = useState(false);
  const [docError, setDocError] = useState(null);
  const [bgProofFile, setBgProofFile] = useState(null);
  const [bgProofLoading, setBgProofLoading] = useState(false);
  const [bgProofError, setBgProofError] = useState(null);
  const [dashboard, setDashboard] = useState(null);
  const [nimDocFile, setNimDocFile] = useState(null);
  const [nimDocType, setNimDocType] = useState('lab_report');
  const [nimDocTitle, setNimDocTitle] = useState('');
  const [nimUploadProgress, setNimUploadProgress] = useState(0);
  const [nimUploading, setNimUploading] = useState(false);
  const [nimError, setNimError] = useState(null);
  const [pendingActionId, setPendingActionId] = useState(null);
  const [healthEdit, setHealthEdit] = useState({ blood_group: '', height_cm: '', weight_kg: '' });
  const [healthSaving, setHealthSaving] = useState(false);
  const [editingMetricKey, setEditingMetricKey] = useState(null);
  const [privacySettings, setPrivacySettings] = useState({
    show_blood_group: true,
    show_allergies: false,
    show_conditions: false,
    is_tag_active: true,
  });
  const [privacyLoading, setPrivacyLoading] = useState(false);
  const [aiSummary, setAiSummary] = useState(null);
  const [aiSummaryLoading, setAiSummaryLoading] = useState(false);
  const [showAiSummary, setShowAiSummary] = useState(false);

  // New Contact form
  const [newContact, setNewContact] = useState({ name: '', phone: '', relation: '' });
  const [showAddContact, setShowAddContact] = useState(false);

  // New Medical Record form
  const [newRecord, setNewRecord] = useState({
    conditions: '',
    allergies: '',
    medications: '',
    past_surgeries: '',
    notes: '',
  });
  const [showAddRecord, setShowAddRecord] = useState(false);

  const handleSelectPhoto = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setPhotoError(null);

    // 1. Enforce 2 MB limit
    const MAX_SIZE = 2 * 1024 * 1024;
    if (file.size > MAX_SIZE) {
      setPhotoError(`Selected photo is ${(file.size / (1024 * 1024)).toFixed(2)} MB. Maximum allowed limit is 2 MB.`);
      return;
    }

    // 2. Enforce JPEG / PNG format
    const validTypes = ['image/jpeg', 'image/png', 'image/jpg'];
    if (!validTypes.includes(file.type.toLowerCase())) {
      setPhotoError('Invalid image format. Only JPEG and PNG image files are supported.');
      return;
    }

    setPhotoFile(file);
    if (photoPreview) URL.revokeObjectURL(photoPreview);
    setPhotoPreview(URL.createObjectURL(file));
  };

  const handleUploadPhoto = async () => {
    if (!photoFile) return;
    setPhotoLoading(true);
    setPhotoError(null);
    setMessage(null);

    try {
      const formData = new FormData();
      formData.append('photo', photoFile);

      const res = await apiRequest('/me/photo/', {
        method: 'POST',
        body: formData,
      });

      if (res.ok) {
        setMessage('Identification photograph uploaded, resized, and sanitized successfully.');
        setProfile((prev) => ({ ...prev, photo: '/api/me/photo/' }));
        setPhotoFile(null);
        if (photoPreview) {
          URL.revokeObjectURL(photoPreview);
          setPhotoPreview(null);
        }
      } else {
        const err = await res.json().catch(() => ({}));
        setPhotoError(err.detail || 'Failed to upload photo.');
      }
    } catch {
      setPhotoError('Network error uploading photo.');
    } finally {
      setPhotoLoading(false);
    }
  };

  const handleDeletePhoto = async () => {
    if (!window.confirm('Are you sure you want to remove your identification photo? Emergency doctors will see a generic placeholder instead.')) return;
    setPhotoLoading(true);
    setPhotoError(null);
    setMessage(null);

    try {
      const res = await apiRequest('/me/photo/', {
        method: 'DELETE',
      });

      if (res.ok) {
        setProfile((prev) => ({ ...prev, photo: null }));
        if (photoPreview) {
          URL.revokeObjectURL(photoPreview);
          setPhotoPreview(null);
        }
        setPhotoFile(null);
        setMessage('Identification photo removed from your profile.');
      } else {
        const err = await res.json().catch(() => ({}));
        setPhotoError(err.detail || 'Failed to remove photo.');
      }
    } catch {
      setPhotoError('Network error removing photo.');
    } finally {
      setPhotoLoading(false);
    }
  };

  const fetchAllData = async () => {
    setLoading(true);
    try {
      const results = await Promise.allSettled([
        apiRequest('/me/'),
        apiRequest('/patient/contacts/'),
        apiRequest('/patient/records/'),
        apiRequest('/patient/admissions/'),
        apiRequest('/patient/documents/'),
        apiRequest('/me/dashboard/'),
        apiRequest('/me/bills/'),
        apiRequest('/notifications/'),
      ]);

      const [profRes, contRes, recRes, admRes, docRes, dashRes, meBillsRes, notifRes] = results;

      if (profRes.status === 'fulfilled' && profRes.value.ok) {
        const profData = await profRes.value.json();
        setProfile(profData);
        setPrivacySettings({
          show_blood_group: profData.show_blood_group !== undefined ? Boolean(profData.show_blood_group) : true,
          show_allergies: Boolean(profData.show_allergies),
          show_conditions: Boolean(profData.show_conditions),
          is_tag_active: profData.is_tag_active !== undefined ? Boolean(profData.is_tag_active) : true,
        });
      }
      if (contRes.status === 'fulfilled' && contRes.value.ok) {
        setContacts(await contRes.value.json());
      }
      if (recRes.status === 'fulfilled' && recRes.value.ok) {
        setRecords(await recRes.value.json());
      }
      if (admRes.status === 'fulfilled' && admRes.value.ok) {
        setAdmissions(await admRes.value.json());
      }
      if (docRes.status === 'fulfilled' && docRes.value.ok) {
        setDocuments(await docRes.value.json());
      }
      if (dashRes.status === 'fulfilled' && dashRes.value.ok) {
        const dashData = await dashRes.value.json();
        setDashboard(dashData);
        setHealthEdit({
          blood_group: dashData.basic_health?.blood_group?.value || '',
          height_cm: dashData.basic_health?.height_cm?.value ?? '',
          weight_kg: dashData.basic_health?.weight_kg?.value ?? '',
        });
      }
      if (meBillsRes?.status === 'fulfilled' && meBillsRes.value.ok) {
        setMeBills(await meBillsRes.value.json());
      }
      if (notifRes?.status === 'fulfilled' && notifRes.value.ok) {
        setNotifications(await notifRes.value.json());
      }
    } catch {
      setError('Failed to load profile data.');
    } finally {
      setLoading(false);
      // Load secondary audit history tabs after core paint to avoid connection bursts
      Promise.allSettled([apiRequest('/patient/scan-alerts/'), apiRequest('/patient/access-log/')])
        .then(async ([alertRes, logRes]) => {
          if (alertRes.status === 'fulfilled' && alertRes.value.ok) {
            setScanAlerts(await alertRes.value.json());
          }
          if (logRes.status === 'fulfilled' && logRes.value.ok) {
            setAccessLogs(await logRes.value.json());
          }
        })
        .catch(() => {});
    }
  };

  const handleSavePrivacy = async (e) => {
    e.preventDefault();
    setPrivacyLoading(true);
    setMessage(null);
    setError(null);
    try {
      const res = await apiRequest('/patient/profile/', {
        method: 'PATCH',
        body: JSON.stringify(privacySettings),
      });
      if (res.ok) {
        const updated = await res.json();
        setProfile(updated);
        setMessage('Emergency card privacy preferences updated successfully.');
      } else {
        const err = await res.json();
        setError(err.detail || 'Failed to update privacy settings.');
      }
    } catch {
      setError('Network error saving privacy preferences.');
    } finally {
      setPrivacyLoading(false);
    }
  };

  const handleExportAuditLogs = () => {
    if (!accessLogs || accessLogs.length === 0) return;
    const headers = ['Accessor Name', 'Role', 'Purpose', 'Timestamp', 'IP Address'];
    const rows = accessLogs.map((log) => [
      `"${(log.accessor_name || log.doctor_name || 'Verified Staff').replace(/"/g, '""')}"`,
      `"${(log.role || 'doctor').replace(/"/g, '""')}"`,
      `"${(log.purpose || 'Clinical record review').replace(/"/g, '""')}"`,
      `"${new Date(log.timestamp).toISOString()}"`,
      `"${log.ip_address || '127.0.0.1'}"`,
    ]);
    const csvContent = 'data:text/csv;charset=utf-8,' + [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `healthtag_access_audit_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const handleUploadBloodGroupProof = async () => {
    if (!bgProofFile) {
      setBgProofError('Please choose a blood group report file (PDF, JPG, PNG, WEBP, or TXT).');
      return;
    }
    setBgProofLoading(true);
    setBgProofError(null);
    setMessage(null);
    setError(null);
    try {
      const formData = new FormData();
      formData.append('file', bgProofFile);
      formData.append('blood_group', profile?.blood_group || 'UNKNOWN');

      const res = await apiRequest('/me/blood-group-proof/', {
        method: 'POST',
        body: formData,
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setProfile((prev) => ({ ...prev, ...data }));
        setBgProofFile(null);
        if (data.blood_group_verified) {
          setMessage(data.blood_group_proof_note || 'Blood group verified and enabled on emergency card.');
        } else {
          setBgProofError(data.blood_group_proof_note || 'Proof report does not match selected blood group.');
        }
      } else {
        setBgProofError(data.detail || 'Failed to verify blood group proof.');
      }
    } catch {
      setBgProofError('Network error uploading blood group proof.');
    } finally {
      setBgProofLoading(false);
    }
  };

  const handleDeleteBloodGroupProof = async () => {
    setBgProofLoading(true);
    setBgProofError(null);
    try {
      const res = await apiRequest('/me/blood-group-proof/', { method: 'DELETE' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setProfile((prev) => ({ ...prev, ...data }));
        setMessage('Blood group proof removed. Blood group is now hidden from emergency card.');
      } else {
        setBgProofError(data.detail || 'Failed to remove proof.');
      }
    } catch {
      setBgProofError('Network error removing blood group proof.');
    } finally {
      setBgProofLoading(false);
    }
  };

  const refreshDashboardOnly = async () => {
    try {
      const res = await apiRequest('/me/dashboard/');
      if (res.ok) {
        const dashData = await res.json();
        setDashboard(dashData);
        setHealthEdit({
          blood_group: dashData.basic_health?.blood_group?.value || '',
          height_cm: dashData.basic_health?.height_cm?.value ?? '',
          weight_kg: dashData.basic_health?.weight_kg?.value ?? '',
        });
      }
    } catch {
      // ignore background refresh error
    }
  };

  const handleSaveBasicHealth = async (e, singleKey = null) => {
    if (e) e.preventDefault();
    setHealthSaving(true);
    setError(null);
    setMessage(null);
    try {
      const payload = {};
      if (singleKey === 'height_cm') {
        if (healthEdit.height_cm !== '') payload.height_cm = Number(healthEdit.height_cm);
      } else if (singleKey === 'weight_kg') {
        if (healthEdit.weight_kg !== '') payload.weight_kg = Number(healthEdit.weight_kg);
      } else {
        if (healthEdit.blood_group) payload.blood_group = healthEdit.blood_group;
        if (healthEdit.height_cm !== '') payload.height_cm = Number(healthEdit.height_cm);
        if (healthEdit.weight_kg !== '') payload.weight_kg = Number(healthEdit.weight_kg);
      }
      const res = await apiRequest('/me/dashboard/', {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        const dashData = await res.json();
        setDashboard(dashData);
        setProfile((prev) => (prev ? { ...prev, blood_group: dashData.basic_health?.blood_group?.value } : prev));
        setEditingMetricKey(null);
        setMessage('Basic health details updated as self-reported.');
      } else {
        const err = await res.json().catch(() => ({}));
        setError(err.detail || 'Failed to update health details.');
      }
    } catch {
      setError('Network error updating health details.');
    } finally {
      setHealthSaving(false);
    }
  };

  const handleNimDocumentUpload = (e) => {
    e.preventDefault();
    if (!nimDocFile) {
      setNimError('Please select a PDF, JPG, or PNG file (max 5 MB).');
      return;
    }
    if (nimDocFile.size > 5 * 1024 * 1024) {
      setNimError('File exceeds 5 MB maximum allowed size.');
      return;
    }

    setNimUploading(true);
    setNimUploadProgress(0);
    setNimError(null);
    setMessage(null);

    const formData = new FormData();
    formData.append('file', nimDocFile);
    formData.append('doc_type', nimDocType);
    if (nimDocTitle.trim()) formData.append('title', nimDocTitle.trim());

    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE}/me/documents/`);
    const token = localStorage.getItem('access_token');
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);

    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable) {
        setNimUploadProgress(Math.round((evt.loaded / evt.total) * 100));
      }
    };

    xhr.onload = async () => {
      setNimUploading(false);
      try {
        const data = JSON.parse(xhr.responseText || '{}');
        if (xhr.status >= 200 && xhr.status < 300) {
          setNimDocFile(null);
          setNimDocTitle('');
          setNimUploadProgress(100);
          await refreshDashboardOnly();
          const st = data.document?.verification_status || 'needs review';
          if (data.nim_status === 'not_configured' || data.nim_status === 'error') {
            setNimError(data.nim_message || 'NVIDIA NIM verification unavailable.');
          } else if (st === 'needs review' && (!data.pending_changes || data.pending_changes.length === 0)) {
            setNimError(data.nim_message || 'Document marked as needs review.');
          } else {
            setMessage(data.nim_message || `Document verified (status: ${st}).`);
          }
        } else {
          setNimError(data.detail || 'Document upload failed.');
        }
      } catch {
        setNimError('Unexpected response from document verification service.');
      }
    };

    xhr.onerror = () => {
      setNimUploading(false);
      setNimError('Network error uploading document.');
    };

    xhr.send(formData);
  };

  const handleResolvePendingChange = async (pendingId, action) => {
    setPendingActionId(pendingId);
    setError(null);
    setMessage(null);
    try {
      const res = await apiRequest(`/me/pending-changes/${pendingId}/${action}/`, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        if (data.dashboard) {
          setDashboard(data.dashboard);
        } else {
          await refreshDashboardOnly();
        }
        setMessage(`Change ${action === 'confirm' ? 'confirmed' : 'rejected'} and logged in your audit history.`);
      } else {
        setError(data.detail || `Failed to ${action} pending change.`);
      }
    } catch {
      setError(`Network error during ${action}.`);
    } finally {
      setPendingActionId(null);
    }
  };

  const handleUploadDocument = async (e) => {
    e.preventDefault();
    if (!docFile) {
      setDocError('Please select a medical report file (PDF, JPG, PNG, WEBP, TXT).');
      return;
    }
    setUploadingDoc(true);
    setDocError(null);
    setMessage(null);
    try {
      const formData = new FormData();
      formData.append('file', docFile);
      if (docTitle.trim()) formData.append('title', docTitle.trim());

      const res = await apiRequest('/patient/documents/', {
        method: 'POST',
        body: formData,
      });
      if (res.ok) {
        const newDoc = await res.json();
        setDocuments((prev) => [newDoc, ...prev]);
        setDocFile(null);
        setDocTitle('');
        setMessage(`Medical report '${newDoc.title}' uploaded and analyzed with AI successfully! Highlighted ${newDoc.highlighted_diseases?.length || 0} condition(s).`);
      } else {
        const err = await res.json().catch(() => ({}));
        setDocError(err.detail || 'Failed to upload and analyze medical report.');
      }
    } catch {
      setDocError('Network error uploading medical report.');
    } finally {
      setUploadingDoc(false);
    }
  };

  const handleDeleteDocument = async (docId) => {
    if (!window.confirm('Are you sure you want to delete this medical report? It will no longer be visible to attending emergency doctors.')) return;
    try {
      const res = await apiRequest(`/patient/documents/${docId}/`, {
        method: 'DELETE',
      });
      if (res.ok) {
        setDocuments((prev) => prev.filter((d) => d.id !== docId));
        setMessage('Medical report removed.');
      } else {
        const err = await res.json().catch(() => ({}));
        setError(err.detail || 'Failed to delete report.');
      }
    } catch {
      setError('Network error deleting document.');
    }
  };

  const handleToggleAiSummary = async () => {
    if (aiSummary) {
      setShowAiSummary(!showAiSummary);
      return;
    }
    setAiSummaryLoading(true);
    try {
      const res = await apiRequest('/patient/ai-summary/');
      if (res.ok) {
        const data = await res.json();
        setAiSummary(data);
        setShowAiSummary(true);
      } else {
        setError('Failed to generate AI health summary.');
      }
    } catch {
      setError('Network error loading AI health summary.');
    } finally {
      setAiSummaryLoading(false);
    }
  };

  const handlePayBill = async (billId) => {
    if (!window.confirm('Simulate paying your remaining hospital bill balance?')) return;
    setPayLoading(true);
    setError(null);
    try {
      const res = await apiRequest(`/patient/bills/${billId}/pay/`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setMessage(data.detail || 'Bill settled successfully!');
        const admRes = await apiRequest('/patient/admissions/');
        if (admRes.ok) setAdmissions(await admRes.json());
      } else {
        const err = await res.json();
        setError(err.detail || 'Failed to process payment.');
      }
    } catch {
      setError('Network error processing payment.');
    } finally {
      setPayLoading(false);
    }
  };

  const refreshBillsAndNotifs = async () => {
    const [bRes, nRes] = await Promise.all([apiRequest('/me/bills/'), apiRequest('/notifications/')]);
    if (bRes.ok) setMeBills(await bRes.json());
    if (nRes.ok) setNotifications(await nRes.json());
  };

  const handleConfirmCombinedBill = async (billId) => {
    setBillActionLoading(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiRequest(`/me/bills/${billId}/confirm/`, { method: 'POST', body: '{}' });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await refreshBillsAndNotifs();
        setMessage(`Bill #${billId} confirmed. Please answer the insurance claim consent question.`);
      } else {
        setError(data.detail || 'Could not confirm bill.');
      }
    } catch {
      setError('Network error confirming bill.');
    } finally {
      setBillActionLoading(false);
    }
  };

  const handleDisputeCombinedBill = async (billId) => {
    const note = (disputeNotes[billId] || '').trim();
    if (!note) {
      setError('Please enter a dispute note before disputing the bill.');
      return;
    }
    setBillActionLoading(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiRequest(`/me/bills/${billId}/dispute/`, {
        method: 'POST',
        body: JSON.stringify({ note }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await refreshBillsAndNotifs();
        setMessage(`Bill #${billId} disputed and returned to receptionist.`);
      } else {
        setError(data.note?.[0] || data.detail || 'Could not dispute bill.');
      }
    } catch {
      setError('Network error disputing bill.');
    } finally {
      setBillActionLoading(false);
    }
  };

  const handleClaimConsent = async (billId, agreed) => {
    setBillActionLoading(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiRequest(`/me/bills/${billId}/claim-consent/`, {
        method: 'POST',
        body: JSON.stringify({ agreed }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        await refreshBillsAndNotifs();
        setMessage(
          agreed
            ? `Insurance claim consent recorded (Yes) for Bill #${billId}.`
            : `Self-pay selected (No) for Bill #${billId}. Nothing was sent to an insurer.`
        );
      } else {
        setError(data.detail || 'Could not save insurance consent.');
      }
    } catch {
      setError('Network error recording claim consent.');
    } finally {
      setBillActionLoading(false);
    }
  };

  const handleMarkNotifRead = async (id) => {
    const res = await apiRequest(`/notifications/${id}/read/`, { method: 'POST', body: '{}' });
    if (res.ok) {
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, read: true } : n)));
    }
  };

  useEffect(() => {
    fetchAllData();
  }, []);

  const handleProfileChange = (e) => {
    const { name, value } = e.target;
    setProfile((prev) => ({ ...prev, [name]: value }));
  };

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    setSaveLoading(true);
    setMessage(null);
    setError(null);

    try {
      const res = await apiRequest('/me/', {
        method: 'PATCH',
        body: JSON.stringify({
          first_name: profile.first_name,
          last_name: profile.last_name,
          email: profile.email,
          dob: profile.dob || null,
          gender: profile.gender || '',
          blood_group: profile.blood_group,
          phone: profile.phone,
          address: profile.address,
          city: profile.city,
          abha_id: profile.abha_id || '',
          emergency_name_1: profile.emergency_name_1 || '',
          emergency_relation_1: profile.emergency_relation_1 || '',
          emergency_phone_1: profile.emergency_phone_1 || '',
          emergency_name_2: profile.emergency_name_2 || '',
          emergency_relation_2: profile.emergency_relation_2 || '',
          emergency_phone_2: profile.emergency_phone_2 || '',
          identification_marks: profile.identification_marks || '',
          appearance_notes: profile.appearance_notes || '',
        }),
      });

      if (res.ok) {
        const updated = await res.json();
        setProfile((prev) => ({ ...prev, ...updated }));
        setMessage('Medical profile, emergency contacts, and physical identifiers saved successfully.');
      } else {
        const err = await res.json();
        setError(Object.values(err).flat().join(' '));
      }
    } catch {
      setError('Network error saving profile.');
    } finally {
      setSaveLoading(false);
    }
  };

  const handleRegenToken = async () => {
    if (!window.confirm('Generate a new NFC Tag Token? Your old physical tag will be immediately deactivated.')) return;
    setRegenLoading(true);
    setMessage(null);
    setError(null);
    try {
      const res = await apiRequest('/patient/regen-token/', { method: 'POST', body: '{}' });
      if (res.ok) {
        const data = await res.json();
        setProfile((prev) => ({ ...prev, tag_token: data.tag_token }));
        await refreshDashboardOnly();
        setMessage('New NFC Tag Token generated! Reprogram your physical NFC wristband or sticker.');
      } else {
        const err = await res.json().catch(() => ({}));
        setError(
          res.status === 401
            ? 'Your session expired. Please sign out and sign in again.'
            : (err.detail || 'Failed to regenerate NFC token.')
        );
      }
    } catch {
      setError('Network error regenerating token.');
    } finally {
      setRegenLoading(false);
    }
  };

  const handleReportLostTag = async () => {
    if (!window.confirm('CRITICAL ACTION: Report your physical NFC tag as LOST? The lost token will be revoked immediately.')) return;
    setLostLoading(true);
    setMessage(null);
    setError(null);
    try {
      const res = await apiRequest('/patient/report-lost/', { method: 'POST', body: '{}' });
      if (res.ok) {
        const data = await res.json();
        setProfile((prev) => ({ ...prev, tag_token: data.tag_token || data.new_token }));
        await refreshDashboardOnly();
        setMessage('LOST TAG REVOKED! Your old tag is now dead. A new token has been generated for your replacement tag.');
      } else {
        const err = await res.json().catch(() => ({}));
        setError(
          res.status === 401
            ? 'Your session expired. Please sign out and sign in again.'
            : (err.detail || 'Failed to report lost tag.')
        );
      }
    } catch {
      setError('Network error reporting lost tag.');
    } finally {
      setLostLoading(false);
    }
  };

  const handleAddContact = async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest('/patient/contacts/', {
        method: 'POST',
        body: JSON.stringify(newContact),
      });
      if (res.ok) {
        const created = await res.json();
        setContacts([...contacts, created]);
        setNewContact({ name: '', phone: '', relation: '' });
        setShowAddContact(false);
        setMessage('Emergency contact added.');
      }
    } catch {
      setError('Failed to add contact.');
    }
  };

  const handleDeleteContact = async (id) => {
    try {
      const res = await apiRequest(`/patient/contacts/${id}/`, { method: 'DELETE' });
      if (res.ok) {
        setContacts(contacts.filter((c) => c.id !== id));
        setMessage('Emergency contact removed.');
      }
    } catch {
      setError('Failed to delete contact.');
    }
  };

  const handleAddRecord = async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest('/patient/records/', {
        method: 'POST',
        body: JSON.stringify(newRecord),
      });
      if (res.ok) {
        const created = await res.json();
        setRecords([created, ...records]);
        setNewRecord({ conditions: '', allergies: '', medications: '', past_surgeries: '', notes: '' });
        setShowAddRecord(false);
        setMessage('New clinical snapshot logged.');
      }
    } catch {
      setError('Failed to save record snapshot.');
    }
  };

  const copyUrl = () => {
    const url = `${window.location.origin}/t/${profile?.tag_token}`;
    navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const copyNfcId = () => {
    const val = dashboard?.healthtag?.nfc_id || profile?.nfc_id;
    if (!val) return;
    navigator.clipboard.writeText(val);
    setCopiedNfcId(true);
    setTimeout(() => setCopiedNfcId(false), 2000);
  };

  if (loading) {
    return (
      <main className="dashboard-page" role="main">
        <div className="dashboard-page__container">
          <Skeleton width="260px" height="32px" style={{ marginBottom: '16px' }} />
          <Skeleton width="100%" height="120px" borderRadius="12px" style={{ marginBottom: '20px' }} />
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 300px), 1fr))', gap: '20px' }}>
            <Skeleton height="320px" borderRadius="12px" />
            <Skeleton height="320px" borderRadius="12px" />
          </div>
        </div>
      </main>
    );
  }

  const publicUrl = profile?.tag_token ? `${window.location.origin}/t/${profile.tag_token}` : '';

  // Compute live preview of anonymized Public Emergency Card from local state
  const collectPreviewField = (fieldName) => {
    const items = [];
    const seen = new Set();
    for (const r of records) {
      const raw = r[fieldName] || '';
      for (const part of raw.split(',')) {
        const val = part.trim();
        if (val && !seen.has(val.toLowerCase())) {
          seen.add(val.toLowerCase());
          items.push(val);
        }
      }
    }
    return items.join(', ') || 'None reported';
  };

  const previewContacts = [];
  if (profile?.emergency_phone_1) {
    previewContacts.push({
      relation: profile.emergency_relation_1?.trim() || contacts[0]?.relation?.trim() || 'Primary Contact',
      phone: profile.emergency_phone_1,
      masked_name: maskName(profile.emergency_name_1 || contacts[0]?.name),
    });
  }
  if (profile?.emergency_phone_2) {
    previewContacts.push({
      relation: profile.emergency_relation_2?.trim() || contacts[1]?.relation?.trim() || 'Secondary Contact',
      phone: profile.emergency_phone_2,
      masked_name: maskName(profile.emergency_name_2 || contacts[1]?.name),
    });
  }
  if (previewContacts.length === 0 && contacts.length > 0) {
    contacts.slice(0, 2).forEach((c, idx) => {
      previewContacts.push({
        relation: c.relation?.trim() || (idx === 0 ? 'Primary Contact' : 'Secondary Contact'),
        phone: c.phone,
        masked_name: maskName(c.name),
      });
    });
  }

  const filteredScanAlerts = scanAlerts.filter((alt) => {
    const ts = new Date(alt.timestamp || alt.scanned_at).getTime();
    if (Number.isNaN(ts)) return true;
    if (scanFromDate && ts < new Date(`${scanFromDate}T00:00:00`).getTime()) return false;
    if (scanToDate && ts > new Date(`${scanToDate}T23:59:59.999`).getTime()) return false;
    return true;
  });

  const portalTabs = [
    { id: 'health', label: 'Health & Records', icon: Heart, badge: dashboard?.pending_changes?.length || 0 },
    { id: 'nfc', label: 'NFC & Privacy', icon: CreditCard },
    { id: 'profile', label: 'Profile & Contacts', icon: User },
    { id: 'claims', label: `Bills & Claims (${admissions.length + meBills.length})`, icon: Building2 },
  ];

  return (
    <main className="dashboard-page" role="main">
      <div className="dashboard-page__container">
        {/* Header Banner */}
        <div className="dashboard-page__header">
          <div>
            <h1 className="dashboard-page__title">
              <User size={28} className="text-primary" aria-hidden="true" />
              <span>Patient Medical ID Portal</span>
            </h1>
            <p className="dashboard-page__subtitle">
              Welcome, <strong>{profile?.first_name || user?.username}</strong> &bull; Manage your NFC wristband, emergency contacts, privacy settings, and hospital claims.
            </p>
          </div>

          <div className="dashboard-page__actions" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <Button
              variant={showNotifs ? 'primary' : 'outline'}
              size="sm"
              icon={Bell}
              onClick={() => setShowNotifs((v) => !v)}
            >
              Notifications ({notifications.filter((n) => !n.read).length})
            </Button>
            <Button
              variant="outline"
              size="sm"
              icon={Bot}
              loading={aiSummaryLoading}
              onClick={handleToggleAiSummary}
            >
              {showAiSummary ? 'Hide Health Assistant' : 'AI Health Assistant'}
            </Button>
            <Link to={`/t/${profile?.tag_token}`} className="ui-btn ui-btn--primary ui-btn--sm" target="_blank" rel="noreferrer">
              <ExternalLink size={14} aria-hidden="true" />
              <span>Preview My Emergency Details</span>
            </Link>
          </div>
        </div>

        {/* Feature Switcher Options below Patient Medical ID Portal */}
        <div className="dashboard-tabs dashboard-tabs--compact" role="tablist" aria-label="Patient Portal Features">
          {portalTabs.map((tab) => {
            const TabIcon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => setActiveTab(tab.id)}
                className={`dashboard-tab ${isActive ? 'is-active' : ''}`}
              >
                <TabIcon size={15} aria-hidden="true" />
                <span>{tab.label}</span>
                {tab.badge > 0 && (
                  <Badge variant="warning" size="sm">{tab.badge}</Badge>
                )}
              </button>
            );
          })}
        </div>

        {/* Global Feedback Notifications */}
        {message && (
          <Alert variant="success" onClose={() => setMessage(null)} className="dashboard-alert">
            {message}
          </Alert>
        )}
        {error && (
          <Alert variant="danger" onClose={() => setError(null)} className="dashboard-alert">
            {error}
          </Alert>
        )}

        <EmailVerificationBanner />

        {/* AI Health Assistant Panel */}
        {showAiSummary && aiSummary && (
          <Card className="ai-summary-card">
            <CardHeader className="ai-summary-card__header">
              <div className="ai-summary-card__title-group">
                <Bot size={22} className="text-primary" aria-hidden="true" />
                <CardTitle as="h3">AI Health Triage & Wellness Assistant</CardTitle>
              </div>
              <Badge variant="primary">{aiSummary.triage_priority}</Badge>
            </CardHeader>
            <CardContent>
              <p className="ai-summary-card__summary">{aiSummary.summary}</p>
              {aiSummary.clinical_warnings?.length > 0 && (
                <div className="ai-summary-warnings">
                  <h4 className="ai-summary-section-heading text-emergency">Important Health Directives</h4>
                  {aiSummary.clinical_warnings.map((w, i) => (
                    <div key={i} className="ai-warning-pill">
                      <AlertCircle size={15} aria-hidden="true" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* ─────────────────────────────────────────────────────────────
            5-SECTION PATIENT DASHBOARD & DOCUMENT VERIFICATION
           ───────────────────────────────────────────────────────────── */}
        {activeTab === 'health' && dashboard && (
          <div style={{ display: 'grid', gap: '16px', marginBottom: '24px' }}>
            {/* Section 1: Patient Name Banner */}
            <Card>
              <CardContent style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', paddingTop: '18px' }}>
                <div>
                  <span style={{ fontSize: '12px', textTransform: 'uppercase', letterSpacing: '0.5px', color: 'var(--color-text-muted)' }}>
                    Verified Patient Account
                  </span>
                  <h2 style={{ margin: '2px 0 4px', fontSize: '1.45rem' }}>{dashboard.name}</h2>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', fontSize: '12px', color: 'var(--color-text-muted)' }}>
                    <span>
                      NFC ID:{' '}
                      <code style={{ fontWeight: 700, color: 'var(--color-text-primary)', fontSize: '13px' }}>
                        {dashboard.healthtag?.nfc_id || profile?.nfc_id || '...'}
                      </code>
                    </span>
                    {(dashboard.healthtag?.nfc_id || profile?.nfc_id) && (
                      <button
                        type="button"
                        onClick={copyNfcId}
                        className="ui-btn ui-btn--outline ui-btn--sm"
                        style={{ padding: '2px 8px', minHeight: '24px', fontSize: '11px', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
                        aria-label="Copy NFC ID"
                      >
                        {copiedNfcId ? <Check size={12} /> : <Copy size={12} />}
                        <span>{copiedNfcId ? 'Copied' : 'Copy'}</span>
                      </button>
                    )}
                  </div>
                </div>
                <Badge variant={dashboard.healthtag?.status === 'active' ? 'success' : 'emergency'}>
                  HealthTag: {dashboard.healthtag?.status || 'active'}
                </Badge>
              </CardContent>
            </Card>

            {/* Section 2: Basic Health Details (Blood Group, Height, Weight + Status Badges) */}
            <Card>
              <CardHeader className="card-header-flex">
                <div>
                  <CardTitle as="h2" icon={Heart}>
                    Basic Health Details &amp; Document Verification
                  </CardTitle>
                </div>
                <Badge variant={dashboard.nim?.configured ? 'success' : 'warning'} size="sm">
                  {dashboard.nim?.configured
                    ? `NVIDIA NIM Active (${dashboard.nim.model})`
                    : 'NIM API Key Needed (backend/.env)'}
                </Badge>
              </CardHeader>
              <CardContent>
                {!dashboard.nim?.configured && (
                  <Alert variant="warning" className="mb-3" style={{ marginBottom: '12px', fontSize: '12px' }}>
                    NVIDIA NIM scanning is inactive because <code>NIM_API_KEY</code> is not set in <code>backend/.env</code>. Add your key there and re-upload your report to scan automatically.
                  </Alert>
                )}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: '12px', marginBottom: '16px' }}>
                  {[
                    { key: 'blood_group', label: 'Blood Group', unit: '', metric: dashboard.basic_health?.blood_group },
                    { key: 'height_cm', label: 'Height', unit: ' cm', metric: dashboard.basic_health?.height_cm },
                    { key: 'weight_kg', label: 'Weight', unit: ' kg', metric: dashboard.basic_health?.weight_kg },
                  ].map(({ key, label, unit, metric }) => {
                    const st = metric?.verification_status || 'self-reported';
                    const variant = st === 'document-verified' ? 'success' : st === 'needs review' ? 'warning' : 'neutral';
                    const isEditable = key === 'height_cm' || key === 'weight_kg';
                    const isEditing = editingMetricKey === key;
                    return (
                      <div key={key} style={{ padding: '12px', borderRadius: '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '6px', marginBottom: '6px' }}>
                          <strong style={{ fontSize: '13px' }}>{label}</strong>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                            <Badge variant={variant} size="sm">{st}</Badge>
                            {isEditable && !isEditing && (
                              <button
                                type="button"
                                aria-label={`Edit ${label}`}
                                title={`Edit ${label}`}
                                onClick={() => setEditingMetricKey(key)}
                                style={{
                                  background: 'transparent',
                                  border: '1px solid var(--color-border)',
                                  borderRadius: '6px',
                                  padding: '3px 5px',
                                  cursor: 'pointer',
                                  color: 'var(--color-text-muted)',
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                }}
                              >
                                <Pencil size={12} aria-hidden="true" />
                              </button>
                            )}
                          </div>
                        </div>
                        {isEditing ? (
                          <form
                            onSubmit={(e) => handleSaveBasicHealth(e, key)}
                            style={{ display: 'flex', gap: '6px', alignItems: 'center', marginTop: '4px' }}
                          >
                            <input
                              type="number"
                              step="0.1"
                              min={key === 'height_cm' ? '30' : '1'}
                              max={key === 'height_cm' ? '300' : '500'}
                              aria-label={`${label}${unit}`}
                              value={healthEdit[key]}
                              onChange={(e) => setHealthEdit({ ...healthEdit, [key]: e.target.value })}
                              className="ui-input-control"
                              style={{ width: '96px', padding: '4px 8px', fontSize: '14px' }}
                              autoFocus
                            />
                            <Button type="submit" variant="primary" size="sm" loading={healthSaving} icon={Check} aria-label={`Save ${label}`} />
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              icon={X}
                              aria-label={`Cancel ${label}`}
                              onClick={() => setEditingMetricKey(null)}
                            />
                          </form>
                        ) : (
                          <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>
                            {metric?.value !== null && metric?.value !== undefined && metric?.value !== '' ? `${metric.value}${unit}` : 'Not set'}
                          </div>
                        )}
                        <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                          {metric?.verified_at ? `Verified: ${new Date(metric.verified_at).toLocaleDateString()}` : 'Not yet document-verified'}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Self-reported update row — removed once Blood Group is document-verified */}
                {dashboard.basic_health?.blood_group?.verification_status !== 'document-verified' && (
                <form onSubmit={handleSaveBasicHealth} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '10px', alignItems: 'end', marginBottom: '18px' }}>
                  <Input
                    as="select"
                    label="Update Blood Group"
                    value={healthEdit.blood_group}
                    onChange={(e) => setHealthEdit({ ...healthEdit, blood_group: e.target.value })}
                  >
                    {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-', 'UNKNOWN'].map((bg) => (
                      <option key={bg} value={bg}>{bg}</option>
                    ))}
                  </Input>
                  <Input
                    label="Height (cm)"
                    type="number"
                    step="0.1"
                    min="30"
                    max="300"
                    value={healthEdit.height_cm}
                    onChange={(e) => setHealthEdit({ ...healthEdit, height_cm: e.target.value })}
                    placeholder="e.g. 165"
                  />
                  <Input
                    label="Weight (kg)"
                    type="number"
                    step="0.1"
                    min="1"
                    max="500"
                    value={healthEdit.weight_kg}
                    onChange={(e) => setHealthEdit({ ...healthEdit, weight_kg: e.target.value })}
                    placeholder="e.g. 62.5"
                  />
                  <Button type="submit" variant="secondary" size="md" loading={healthSaving}>
                    Save Self-Reported
                  </Button>
                </form>
                )}

                {/* Document Upload & NVIDIA NIM Extraction Form */}
                <form onSubmit={handleNimDocumentUpload} style={{ padding: '14px', borderRadius: '10px', border: '1px dashed var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                  <strong style={{ display: 'block', fontSize: '13px', marginBottom: '8px' }}>
                    Upload Lab / Clinical Document for Verification (PDF, JPG, PNG only, max 5 MB)
                  </strong>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '10px', alignItems: 'end' }}>
                    <Input
                      as="select"
                      label="Document Type"
                      value={nimDocType}
                      onChange={(e) => setNimDocType(e.target.value)}
                    >
                      <option value="blood_group_report">Blood Group Report</option>
                      <option value="lab_report">General Lab Report</option>
                      <option value="discharge_summary">Discharge Summary</option>
                    </Input>
                    <Input
                      label="Title (Optional)"
                      value={nimDocTitle}
                      onChange={(e) => setNimDocTitle(e.target.value)}
                      placeholder="e.g. ABO Typing Lab Report"
                    />
                    <div>
                      <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, marginBottom: '4px' }}>
                        Document File
                      </label>
                      <input
                        type="file"
                        accept=".pdf,.jpg,.jpeg,.png"
                        onChange={(e) => {
                          setNimDocFile(e.target.files?.[0] || null);
                          setNimError(null);
                        }}
                        style={{ fontSize: '12px', width: '100%' }}
                      />
                    </div>
                    <Button type="submit" variant="primary" size="md" loading={nimUploading} disabled={nimUploading || !nimDocFile} icon={Upload}>
                      {nimUploading ? `Uploading (${nimUploadProgress}%)` : 'Upload & Verify'}
                    </Button>
                  </div>
                  {nimUploading && (
                    <div style={{ marginTop: '8px', height: '6px', background: '#e2e8f0', borderRadius: '999px', overflow: 'hidden' }}>
                      <div style={{ width: `${nimUploadProgress}%`, height: '100%', background: 'var(--color-primary)' }} />
                    </div>
                  )}
                  {nimError && (
                    <p style={{ margin: '8px 0 0', fontSize: '12px', color: '#dc2626', fontWeight: 600 }}>{nimError}</p>
                  )}
                </form>

                {/* Pending Changes Confirmation Queue (Rule 2) */}
                {dashboard.pending_changes?.length > 0 && (
                  <div style={{ marginTop: '16px' }}>
                    <h4 style={{ margin: '0 0 8px', fontSize: '14px', color: '#b45309' }}>
                      Pending Changes Requiring Your Confirmation ({dashboard.pending_changes.length})
                    </h4>
                    <div style={{ display: 'grid', gap: '8px' }}>
                      {dashboard.pending_changes.map((pc) => (
                        <div key={pc.id} style={{ padding: '12px', borderRadius: '10px', border: '1px solid #fcd34d', background: '#fffbeb', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
                          <div style={{ fontSize: '13px' }}>
                            <strong>{pc.field.replace('_', ' ').toUpperCase()}</strong> ({pc.source})
                            <div>
                              {pc.old_value ? (
                                <span>Saved: <strong>{pc.old_value}</strong> &rarr; Extracted/New: <strong>{pc.new_value}</strong></span>
                              ) : (
                                <span>New entry: <strong>{pc.new_value}</strong></span>
                              )}
                            </div>
                            {pc.document_title && (
                              <div style={{ fontSize: '11px', color: '#64748b' }}>
                                Source: {pc.document_title} &bull; {new Date(pc.created_at).toLocaleDateString()}
                              </div>
                            )}
                          </div>
                          <div style={{ display: 'flex', gap: '8px' }}>
                            <Button
                              variant="primary"
                              size="sm"
                              disabled={pendingActionId === pc.id}
                              onClick={() => handleResolvePendingChange(pc.id, 'confirm')}
                            >
                              Confirm
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              disabled={pendingActionId === pc.id}
                              onClick={() => handleResolvePendingChange(pc.id, 'reject')}
                            >
                              Reject
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Confirmed Allergies (Rule 3 & Rule 4) */}
                <div style={{ marginTop: '16px' }}>
                  <h4 style={{ margin: '0 0 8px', fontSize: '14px' }}>
                    Confirmed Allergies ({dashboard.allergies?.length || 0})
                  </h4>
                  {(!dashboard.allergies || dashboard.allergies.length === 0) ? (
                    <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', margin: 0 }}>
                      No confirmed allergies recorded.
                    </p>
                  ) : (
                    <div style={{ display: 'grid', gap: '8px' }}>
                      {dashboard.allergies.map((alg) => (
                        <div key={alg.id} style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                          <div>
                            <strong style={{ color: '#dc2626' }}>{alg.name}</strong>
                            <div style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                              {alg.document_title ? `Source: ${alg.document_title} • ` : ''}
                              Added: {new Date(alg.added_at).toLocaleDateString()}
                            </div>
                          </div>
                          <Badge variant={alg.source_label === 'document-verified' ? 'success' : 'primary'} size="sm">
                            {alg.source_label}
                          </Badge>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                {/* Recent Verification Scans */}
                {dashboard.documents?.length > 0 && (
                  <div style={{ marginTop: '16px' }}>
                    <h4 style={{ margin: '0 0 8px', fontSize: '14px' }}>
                      Verification Scans ({dashboard.documents.length})
                    </h4>
                    <div style={{ display: 'grid', gap: '8px' }}>
                      {dashboard.documents.slice(0, 5).map((vdoc) => {
                        const vst = vdoc.verification_status || 'needs review';
                        const vVar = vst === 'document-verified' ? 'success' : vst === 'needs review' ? 'warning' : 'neutral';
                        const sum = vdoc.extraction_summary;
                        return (
                          <div key={vdoc.id} style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', fontSize: '12px' }}>
                            <div>
                              <strong>{vdoc.title || vdoc.file_name}</strong> ({vdoc.doc_type})
                              <div style={{ color: 'var(--color-text-muted)', marginTop: '2px' }}>
                                {sum
                                  ? `NIM Extracted — Blood: ${sum.blood_group || 'n/a'} | Height: ${sum.height_cm ?? 'n/a'} | Weight: ${sum.weight_kg ?? 'n/a'} | Allergies: ${sum.allergies?.length ? sum.allergies.join(', ') : 'none'}`
                                  : 'No NIM extraction stored for this document'}
                              </div>
                            </div>
                            <Badge variant={vVar} size="sm">{vst}</Badge>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {/* Section 3: Recent Clinical Visits (Timeline, newest first) */}
        {activeTab === 'health' && dashboard && (
            <Card style={{ marginBottom: '24px' }}>
              <CardHeader>
                <CardTitle as="h2" icon={Activity}>
                  Recent Clinical Visits ({dashboard.clinical_visits?.length || 0})
                </CardTitle>
              </CardHeader>
              <CardContent>
                {(!dashboard.clinical_visits || dashboard.clinical_visits.length === 0) ? (
                  <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted)' }}>No recent clinical visits recorded.</p>
                ) : (
                  <div style={{ display: 'grid', gap: '10px' }}>
                    {dashboard.clinical_visits.map((v) => (
                      <div key={v.id} style={{ padding: '12px', borderRadius: '10px', borderLeft: '4px solid var(--color-primary)', background: 'var(--color-bg-subtle)' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '6px', marginBottom: '6px' }}>
                          <strong>Disease / Diagnosis: {v.diagnosis}</strong>
                          <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                            {new Date(v.visit_date).toLocaleDateString()} &bull; {v.doctor_name}
                          </span>
                        </div>
                        {v.symptoms && (
                          <p style={{ margin: '0 0 4px', fontSize: '13px', color: 'var(--color-text-secondary)' }}>
                            <strong>Symptoms:</strong> {v.symptoms}
                          </p>
                        )}
                        <p style={{ margin: '0 0 4px', fontSize: '13px', color: 'var(--color-text-secondary)' }}>
                          <strong>Treatment:</strong> {v.treatment || 'Standard follow-up'}
                        </p>
                        {v.notes && (
                          <p style={{ margin: '0 0 4px', fontSize: '13px', color: 'var(--color-text-muted)' }}>
                            <strong>Clinical Notes:</strong> {v.notes}
                          </p>
                        )}
                        {v.prescriptions?.length > 0 && (
                          <div style={{ marginTop: '6px', fontSize: '13px' }}>
                            <strong>Prescribed Medications:</strong>
                            <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
                              {v.prescriptions.map((rx) => (
                                <li key={rx.id}>
                                  <strong>{rx.drug}</strong>
                                  {rx.dose ? ` — ${rx.dose}` : ''}
                                  {(rx.frequency || rx.duration) ? ` (${[rx.frequency, rx.duration].filter(Boolean).join(', ')})` : ''}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
        )}

        {/* ─────────────────────────────────────────────────────────────
            NFC HARDWARE TOKEN MANAGEMENT
           ───────────────────────────────────────────────────────────── */}
        {activeTab === 'nfc' && (
        <Card className="nfc-management-card">
          <CardHeader>
            <CardTitle as="h2" icon={Activity}>
              NFC Medical ID Hardware Link & Token Security
            </CardTitle>
            <CardSubtitle>
              This cryptographic token is embedded into your physical NFC wristband or emergency card.
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            <div className="nfc-management-grid">
              <div className="nfc-token-details">
                <label className="ui-input-label">Live Emergency Card URL:</label>
                <div className="nfc-copy-row">
                  <input
                    type="text"
                    readOnly
                    value={publicUrl || 'Generating live emergency link...'}
                    className="ui-input-control nfc-token-input"
                  />
                  <Button
                    variant="secondary"
                    size="md"
                    icon={copied ? Check : Copy}
                    onClick={copyUrl}
                    disabled={!publicUrl}
                  >
                    {copied ? 'Copied' : 'Copy'}
                  </Button>
                </div>

                <div className="emergency-token-badge-row" style={{ marginTop: 'var(--space-2)', display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <span className="emergency-token-label">Patient NFC ID:</span>
                  <code className="emergency-token-code">{profile?.nfc_id || dashboard?.healthtag?.nfc_id || '...'}</code>
                  {(profile?.nfc_id || dashboard?.healthtag?.nfc_id) && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      icon={copiedNfcId ? Check : Copy}
                      onClick={copyNfcId}
                    >
                      {copiedNfcId ? 'Copied' : 'Copy NFC ID'}
                    </Button>
                  )}
                </div>

                <div className="emergency-token-badge-row" style={{ marginTop: 'var(--space-2)' }}>
                  <span className="emergency-token-label">NFC Chip Token:</span>
                  <code className="emergency-token-code">{profile?.tag_token || '...'}</code>
                </div>

                <div className="nfc-action-buttons">
                  <Button
                    variant="outline"
                    size="md"
                    icon={RefreshCw}
                    loading={regenLoading}
                    onClick={handleRegenToken}
                  >
                    Regenerate Token
                  </Button>
                  <Button
                    variant="danger"
                    size="md"
                    icon={ShieldAlert}
                    loading={lostLoading}
                    onClick={handleReportLostTag}
                  >
                    Report Tag Lost / Stolen
                  </Button>
                </div>

                <p className="nfc-security-hint">
                  <Lock size={14} className="text-primary" aria-hidden="true" />
                  <span>Reporting a tag lost revokes its physical chip immediately so no one can access your card.</span>
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
        )}

        {/* ─────────────────────────────────────────────────────────────
            PUBLIC EMERGENCY CARD PRIVACY TOGGLES + LIVE PREVIEW
           ───────────────────────────────────────────────────────────── */}
        {activeTab === 'nfc' && (
        <Card className="privacy-controls-card">
          <CardHeader>
            <CardTitle as="h2" icon={Eye}>
              Public Emergency Card Privacy Controls &amp; Live Preview
            </CardTitle>
            <CardSubtitle>
              Your name, contact names, photo, DOB, address, ABHA ID, and insurance are NEVER public. Opt in below if you want allergies or critical conditions visible on tap.
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            <div className="dashboard-grid-duo" style={{ alignItems: 'start' }}>
              {/* Left: Privacy Toggles Form */}
              <form onSubmit={handleSavePrivacy} className="privacy-toggles-form">
                <div className="privacy-toggles-grid" style={{ gridTemplateColumns: '1fr' }}>
                  {/* Emergency Card Active / Paused Freeze Toggle */}
                  <label className="privacy-toggle-item" style={{ borderLeft: privacySettings.is_tag_active ? '4px solid var(--color-success, #16a34a)' : '4px solid var(--color-danger, #dc2626)' }}>
                    <input
                      type="checkbox"
                      checked={privacySettings.is_tag_active}
                      onChange={(e) => setPrivacySettings({ ...privacySettings, is_tag_active: e.target.checked })}
                      className="ui-checkbox"
                    />
                    <div>
                      <strong>Emergency NFC Card Active ({privacySettings.is_tag_active ? 'Online' : 'Paused / Frozen'})</strong>
                      <p>When paused, scanning your wristband returns a privacy notice with zero clinical details.</p>
                    </div>
                  </label>

                  {/* Blood Group */}
                  <label className="privacy-toggle-item">
                    <input
                      type="checkbox"
                      checked={privacySettings.show_blood_group}
                      onChange={(e) => setPrivacySettings({ ...privacySettings, show_blood_group: e.target.checked })}
                      className="ui-checkbox"
                    />
                    <div>
                      <strong>Show Blood Group ({profile?.blood_group || 'UNKNOWN'})</strong>
                      <p>
                        {profile?.blood_group_verified
                          ? 'Verified via proof report. Displays blood type on the public emergency card (or “Confidential” if off).'
                          : 'Requires a matching Proof of Blood Group Report under Health & Verification or Profile & Contacts before it can display on your emergency card.'}
                      </p>
                    </div>
                  </label>

                  {/* Opt-in Allergies (default False) */}
                  <label className="privacy-toggle-item">
                    <input
                      type="checkbox"
                      checked={privacySettings.show_allergies}
                      onChange={(e) => setPrivacySettings({ ...privacySettings, show_allergies: e.target.checked })}
                      className="ui-checkbox"
                    />
                    <div>
                      <strong>Opt-In: Show Allergies on Public Card</strong>
                      <p>Off by default. Enable to show known drug/food allergies without login.</p>
                    </div>
                  </label>

                  {/* Opt-in Critical Conditions (default False) */}
                  <label className="privacy-toggle-item">
                    <input
                      type="checkbox"
                      checked={privacySettings.show_conditions}
                      onChange={(e) => setPrivacySettings({ ...privacySettings, show_conditions: e.target.checked })}
                      className="ui-checkbox"
                    />
                    <div>
                      <strong>Opt-In: Show Critical Conditions on Public Card</strong>
                      <p>Off by default. Enable to show chronic conditions (e.g., diabetes, asthma) without login.</p>
                    </div>
                  </label>

                  {/* Optional Emergency Access Passcode / Duress PIN */}
                  <div style={{ padding: '12px', borderRadius: '8px', backgroundColor: 'var(--color-bg-subtle, #f8fafc)', border: '1px solid var(--color-border, #e2e8f0)', marginTop: '6px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                      <Lock size={16} className="text-primary" />
                      <strong>Doctor Access 4-Digit PIN (Optional)</strong>
                    </div>
                    <p style={{ margin: '0 0 8px', fontSize: '12px', color: 'var(--color-text-muted, #64748b)' }}>
                      Locks medical history during routine visits until entered. Emergency doctors can still override via break-glass.
                    </p>
                    <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                      <input
                        type="password"
                        maxLength={4}
                        placeholder={profile?.has_pin ? "PIN is active (enter 4 digits to change)" : "Set 4-digit PIN (e.g. 1234)"}
                        value={privacySettings.access_pin || ''}
                        onChange={(e) => setPrivacySettings({ ...privacySettings, access_pin: e.target.value.replace(/\D/g, '') })}
                        className="ui-input"
                        style={{ width: '100%', maxWidth: '280px', minWidth: 0, letterSpacing: '4px', fontWeight: 700 }}
                      />
                      {profile?.has_pin && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setPrivacySettings({ ...privacySettings, access_pin: '' })}
                        >
                          Clear PIN
                        </Button>
                      )}
                    </div>
                  </div>
                </div>

                <div style={{ marginTop: '16px', display: 'flex', justifyContent: 'flex-start' }}>
                  <Button
                    type="submit"
                    variant="primary"
                    size="md"
                    loading={privacyLoading}
                    icon={ShieldCheck}
                  >
                    Save Privacy Preferences
                  </Button>
                </div>
              </form>

              {/* Right: Live Public Card Preview */}
              <div
                aria-label="Live preview of public emergency card"
                style={{
                  border: '2px dashed var(--color-danger, #dc2626)',
                  borderRadius: '12px',
                  padding: '16px',
                  backgroundColor: 'var(--color-bg-subtle, #f8fafc)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px', flexWrap: 'wrap', gap: '6px' }}>
                  <Badge variant="emergency" size="sm">LIVE PUBLIC PREVIEW</Badge>
                  <span style={{ fontSize: '11px', color: 'var(--color-text-muted, #64748b)' }}>Unauthenticated view</span>
                </div>

                <h3 style={{ margin: '0 0 8px', fontSize: '18px', fontWeight: 700 }}>HealthTag Emergency Details</h3>
                <p style={{ margin: '0 0 12px', fontSize: '12px', color: 'var(--color-text-muted, #64748b)' }}>
                  Patient name, contact names, photo, DOB, address, ABHA ID &amp; insurance are withheld.
                </p>

                {!privacySettings.is_tag_active ? (
                  <div style={{ padding: '24px 16px', borderRadius: '8px', backgroundColor: '#eff6ff', border: '1px solid #bfdbfe', marginBottom: '12px', textAlign: 'center' }}>
                    <ShieldCheck size={32} style={{ color: '#0284c7', margin: '0 auto 8px' }} />
                    <strong style={{ display: 'block', color: '#1e40af', fontSize: '15px' }}>EMERGENCY CARD PAUSED</strong>
                    <p style={{ margin: '6px 0 0', fontSize: '12px', color: '#475569' }}>
                      Visitors scanning your NFC card will see a privacy notice and national ambulance hotline (108) only.
                    </p>
                  </div>
                ) : (
                  <>
                    {/* Recognizable masked person name (e.g. A*****e J*****n) */}
                    <div style={{ padding: '8px 12px', borderRadius: '8px', backgroundColor: '#f0fdf4', border: '1px solid #bbf7d0', marginBottom: '10px' }}>
                      <span style={{ fontSize: '11px', fontWeight: 600, color: '#166534', display: 'block' }}>RECOGNIZABLE MASKED PERSON NAME (PUBLIC)</span>
                      <strong style={{ fontSize: '15px', color: '#15803d', fontFamily: 'monospace' }}>
                        {maskName(profile?.full_name || `${profile?.first_name || ''} ${profile?.last_name || ''}`.trim() || user?.username) || 'Not set'}
                      </strong>
                    </div>

                    <div style={{ padding: '10px 12px', borderRadius: '8px', backgroundColor: '#ffffff', border: '1px solid var(--color-border, #e2e8f0)', marginBottom: '10px' }}>
                      <span style={{ fontSize: '11px', fontWeight: 600, color: '#64748b', display: 'block' }}>BLOOD GROUP (PUBLIC EMERGENCY)</span>
                      {!privacySettings.show_blood_group ? (
                        <strong style={{ fontSize: '18px', color: '#64748b' }}>Confidential</strong>
                      ) : profile?.blood_group_verified && profile?.blood_group && profile?.blood_group !== 'UNKNOWN' ? (
                        <strong style={{ fontSize: '18px', color: '#dc2626' }}>
                          {profile.blood_group} <span style={{ fontSize: '12px', color: '#16a34a', fontWeight: 600 }}>(Verified)</span>
                        </strong>
                      ) : (
                        <span style={{ fontSize: '13px', fontWeight: 600, color: '#b45309' }}>
                          Hidden on emergency card (upload a matching blood group proof report)
                        </span>
                      )}
                    </div>

                    <div style={{ display: 'grid', gap: '8px', marginBottom: '10px' }}>
                      {previewContacts.length > 0 ? (
                        previewContacts.map((c, idx) => (
                          <div
                            key={idx}
                            style={{
                              display: 'flex',
                              justifyContent: 'space-between',
                              alignItems: 'center',
                              flexWrap: 'wrap',
                              gap: '8px',
                              padding: '8px 12px',
                              borderRadius: '8px',
                              backgroundColor: '#ffffff',
                              border: '1px solid var(--color-border, #e2e8f0)',
                            }}
                          >
                            <div>
                              <span style={{ fontSize: '11px', fontWeight: 600, color: '#64748b', display: 'block' }}>
                                CONTACT #{idx + 1}
                              </span>
                              <strong>{c.relation}</strong>{c.masked_name ? ` · ${c.masked_name}` : ''} &bull; <span className="text-muted">{maskPhoneNumber(c.phone)}</span>
                            </div>
                            <Badge variant="primary" size="sm">Tap to Call</Badge>
                          </div>
                        ))
                      ) : (
                        <div style={{ fontSize: '13px', color: '#64748b' }}>No emergency phone configured yet.</div>
                      )}
                    </div>

                    {privacySettings.show_allergies ? (
                      <div style={{ padding: '8px 12px', borderRadius: '8px', backgroundColor: '#fef2f2', border: '1px solid #fecaca', marginBottom: '8px', fontSize: '13px' }}>
                        <strong>Allergies (Opt-in):</strong> {collectPreviewField('allergies')}
                      </div>
                    ) : (
                      <div style={{ fontSize: '12px', color: '#64748b', marginBottom: '4px' }}>
                        <EyeOff size={12} style={{ verticalAlign: 'middle', marginRight: '4px' }} />
                        Allergies: Hidden by privacy setting
                      </div>
                    )}

                    {privacySettings.show_conditions ? (
                      <div style={{ padding: '8px 12px', borderRadius: '8px', backgroundColor: '#fffbeb', border: '1px solid #fde68a', fontSize: '13px' }}>
                        <strong>Critical Conditions (Opt-in):</strong> {collectPreviewField('conditions')}
                      </div>
                    ) : (
                      <div style={{ fontSize: '12px', color: '#64748b' }}>
                        <EyeOff size={12} style={{ verticalAlign: 'middle', marginRight: '4px' }} />
                        Critical Conditions: Hidden by privacy setting
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          </CardContent>
        </Card>
        )}

        {showNotifs && (
          <Card style={{ marginBottom: '16px' }}>
            <CardHeader>
              <CardTitle as="h2" icon={Bell}>Billing &amp; Claim Notifications</CardTitle>
            </CardHeader>
            <CardContent>
              {notifications.length === 0 ? (
                <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted)' }}>No notifications yet.</p>
              ) : (
                <div style={{ display: 'grid', gap: '8px' }}>
                  {notifications.map((n) => (
                    <div key={n.id} style={{ padding: '10px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', background: n.read ? 'transparent' : 'var(--color-bg-subtle)' }}>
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

        {/* ─────────────────────────────────────────────────────────────
            IN-PATIENT ADMISSIONS & INSURANCE CLAIMS RECONCILIATION
           ───────────────────────────────────────────────────────────── */}
        {activeTab === 'claims' && (
        <div style={{ display: 'grid', gap: '16px' }}>
        <Card>
          <CardHeader>
            <CardTitle as="h2" icon={CreditCard}>
              Combined Bills, Confirmation &amp; Insurance Consent ({meBills.length})
            </CardTitle>
            <CardSubtitle>
              Confirm your combined visit &amp; discharge bill, then choose whether to submit an insurance claim.
            </CardSubtitle>
          </CardHeader>
          <CardContent>
            {meBills.length === 0 ? (
              <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted)' }}>No combined bills awaiting action.</p>
            ) : (
              <div style={{ display: 'grid', gap: '14px' }}>
                {meBills.map((mb) => {
                  const st = mb.status === 'DRAFT' ? 'draft' : mb.status;
                  const sub = mb.insurer_submission;
                  return (
                    <div key={mb.id} style={{ padding: '14px', borderRadius: '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-subtle)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
                        <div>
                          <strong>Bill #{mb.id} &bull; ₹{Number(mb.total_amount).toLocaleString()}</strong>
                          <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                            {mb.diagnosis || 'Clinical episode'} &bull; {new Date(mb.visit_date || mb.created_at).toLocaleDateString()}
                          </div>
                        </div>
                        <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }}>
                          {mb.changed_after_confirmation && (
                            <Badge variant="warning" size="sm">changed after confirmation</Badge>
                          )}
                          <Badge variant={st === 'accepted' || st === 'confirmed' ? 'success' : st === 'rejected' || st === 'disputed' ? 'emergency' : 'primary'} size="sm">
                            {formatWorkflowStatus(st)}
                          </Badge>
                          {sub && (
                            <Badge variant={sub.status === 'accepted' ? 'success' : sub.status === 'rejected' ? 'emergency' : 'warning'} size="sm">
                              Insurer: {formatWorkflowStatus(sub.review_status || sub.status)} ({sub.claim_reference || 'Pending Ref'})
                            </Badge>
                          )}
                        </div>
                      </div>

                      {sub?.decision_reason && (
                        <Alert variant={sub.status === 'accepted' ? 'success' : 'danger'} style={{ marginBottom: '10px' }}>
                          {sub.status === 'rejected'
                            ? `Claim rejected (${sub.decision_reason}). The bill remains payable as self-pay.`
                            : `Insurer note: ${sub.decision_reason}`}
                        </Alert>
                      )}

                      <div className="table-responsive" style={{ marginBottom: '10px' }}>
                        <table className="clinical-table">
                          <thead>
                            <tr>
                              <th>Item</th>
                              <th>Origin</th>
                              <th style={{ textAlign: 'right' }}>Amount</th>
                            </tr>
                          </thead>
                          <tbody>
                            {mb.items?.map((it) => (
                              <tr key={it.id}>
                                <td>{it.description}</td>
                                <td>
                                  <Badge variant={it.origin === 'discharge' ? 'warning' : 'neutral'} size="sm">
                                    {formatOriginLabel(it.origin)}
                                  </Badge>
                                </td>
                                <td style={{ textAlign: 'right' }}>₹{Number(it.amount).toLocaleString()}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>

                      {st === 'awaiting_patient' && (
                        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                          <Button size="sm" variant="primary" icon={Check} loading={billActionLoading} onClick={() => handleConfirmCombinedBill(mb.id)}>
                            Confirm Combined Bill
                          </Button>
                          <Input
                            placeholder="Dispute note (if disputing)"
                            value={disputeNotes[mb.id] || ''}
                            onChange={(e) => setDisputeNotes((p) => ({ ...p, [mb.id]: e.target.value }))}
                          />
                          <Button size="sm" variant="danger" loading={billActionLoading} onClick={() => handleDisputeCombinedBill(mb.id)}>
                            Dispute
                          </Button>
                        </div>
                      )}

                      {st === 'confirmed' && (
                        <div style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--color-primary)', background: 'var(--color-bg-surface, #fff)' }}>
                          <strong style={{ display: 'block', marginBottom: '8px', fontSize: '13.5px' }}>
                            Do you want to claim insurance for this bill?
                          </strong>
                          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                            <Button size="sm" variant="primary" loading={billActionLoading} onClick={() => handleClaimConsent(mb.id, true)}>
                              Yes, Claim Insurance
                            </Button>
                            <Button size="sm" variant="outline" loading={billActionLoading} onClick={() => handleClaimConsent(mb.id, false)}>
                              No, Self-Pay
                            </Button>
                          </div>
                        </div>
                      )}

                      {st === 'claim_pending' && (
                        <Alert variant="info" style={{ marginTop: '8px' }}>
                          Insurance claim consent recorded (Yes). Waiting for Receptionist Desk to click &ldquo;Send to Insurance Company&rdquo; so the insurer can review it.
                        </Alert>
                      )}
                      {st === 'rejected' && (
                        <Alert variant="danger" style={{ marginTop: '8px' }}>
                          Claim rejected ({sub?.response_json?.reason || 'see insurer notice'}). This bill remains payable as self-pay.
                        </Alert>
                      )}
                      {st === 'self_pay' && (
                        <Alert variant="info" style={{ marginTop: '8px' }}>
                          Self-pay selected. No claim was sent to an insurer.
                        </Alert>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="admissions-reconciliation-card">
          <CardHeader>
            <CardTitle as="h2" icon={Building2}>
              In-Patient Hospital Admissions & Insurance Claims
            </CardTitle>
            <CardSubtitle>
              Review itemized hospital episode charges, carrier payouts, and settle remaining patient balances.
            </CardSubtitle>
          </CardHeader>

          <CardContent>
            {admissions.length === 0 ? (
              <div className="empty-state-box">
                <Building2 size={36} className="text-muted" aria-hidden="true" />
                <p>No hospital in-patient admissions on file.</p>
              </div>
            ) : (
              <div className="patient-episodes-list">
                {admissions.map((adm) => {
                  const bill = adm.bill;
                  const claim = adm.claim;
                  const isExpanded = expandedBillId === adm.id;
                  const isPaid = bill?.status === 'PAID';

                  return (
                    <div key={adm.id} className="patient-episode-card">
                      <div className="patient-episode-card__top">
                        <div>
                          <div className="patient-episode-card__badges">
                            <StatusChip status={adm.status} size="sm" />
                            {bill && (
                              <Badge variant={isPaid ? 'success' : 'warning'}>
                                Ledger: {bill.status}
                              </Badge>
                            )}
                          </div>
                          <strong className="patient-episode-card__diagnosis">{adm.diagnosis}</strong>
                          <span className="patient-episode-card__date">
                            Admitted: {new Date(adm.admission_date).toLocaleDateString()} &bull; Doctor: {adm.doctor_name || 'ER Attending'}
                          </span>
                        </div>

                        {bill && (
                          <div className="patient-episode-card__financials">
                            <div className="financial-col">
                              <span className="clinical-label">GROSS BILL</span>
                              <strong>₹{Number(bill.total_amount).toLocaleString()}</strong>
                            </div>
                            <div className="financial-col">
                              <span className="clinical-label">INSURER PAYOUT</span>
                              <strong className="text-success">₹{Number(adm.claim?.settlement_amount || 0).toLocaleString()}</strong>
                            </div>
                            <div className="financial-col">
                              <span className="clinical-label">YOUR BALANCE</span>
                              <strong className={isPaid ? 'text-success' : 'text-emergency'}>
                                ₹{Number(adm.patient_balance ?? bill.total_amount ?? 0).toLocaleString()}
                              </strong>
                            </div>
                          </div>
                        )}
                      </div>

                      {/* Financial Math Summary Invariant */}
                      {bill && (
                        <div className="patient-financial-formula-box">
                          <span className="formula-item">
                            Gross Total: <strong>₹{Number(bill.total_amount).toLocaleString()}</strong>
                          </span>
                          <span className="formula-operator">=</span>
                          <span className="formula-item text-success">
                            Insurer Settlement: <strong>₹{Number(adm.claim?.settlement_amount || 0).toLocaleString()}</strong>
                          </span>
                          <span className="formula-operator">+</span>
                          <span className="formula-item text-emergency">
                            Patient Balance: <strong>₹{Number(adm.patient_balance ?? bill.total_amount ?? 0).toLocaleString()}</strong>
                          </span>
                        </div>
                      )}

                      {/* Pay / Settle Button */}
                      {bill && !isPaid && (
                        <div className="patient-episode-card__actions">
                          <Button
                            variant="primary"
                            size="md"
                            icon={CreditCard}
                            loading={payLoading}
                            onClick={() => handlePayBill(bill.id)}
                          >
                            Pay &amp; Settle Remaining Balance (₹{Number(adm.patient_balance ?? bill.total_amount ?? 0).toLocaleString()})
                          </Button>
                        </div>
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

        {/* ─────────────────────────────────────────────────────────────
            PATIENT UPLOADED MEDICAL REPORTS & AI DISEASE SCANNER
           ───────────────────────────────────────────────────────────── */}
        {activeTab === 'health' && (
        <Card className="patient-medical-reports-card">
          <CardHeader>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '8px' }}>
              <div>
                <CardTitle as="h2" icon={FileText}>
                  Medical Reports & AI Disease Scanner ({documents.length})
                </CardTitle>
                <CardSubtitle>
                  Upload past clinical prescriptions, discharge summaries, lab PDFs or photo scans. AI extracts text, highlights important diseases, and provides an instant clinical synthesis to attending doctors.
                </CardSubtitle>
              </div>
              <Badge variant="primary" icon={Bot}>AI Clinical Engine v2.1</Badge>
            </div>
          </CardHeader>

          <CardContent>
            {/* Upload Box Form */}
            <form onSubmit={handleUploadDocument} style={{ background: 'var(--color-bg-subtle)', padding: '16px', borderRadius: '12px', border: '1px dashed var(--color-border)', marginBottom: '20px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', alignItems: 'flex-end' }}>
                <div>
                  <label style={{ display: 'block', fontSize: '13px', fontWeight: '600', marginBottom: '6px' }}>
                    Report Title (Optional)
                  </label>
                  <Input
                    placeholder="e.g. Cardiology Echo, Blood Test 2026, Discharge Summary"
                    value={docTitle}
                    onChange={(e) => setDocTitle(e.target.value)}
                  />
                </div>
                <div>
                  <label style={{ display: 'block', fontSize: '13px', fontWeight: '600', marginBottom: '6px' }}>
                    Select Document / Scan (PDF, JPG, PNG, WEBP, TXT)
                  </label>
                  <input
                    type="file"
                    accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.doc,.docx"
                    onChange={(e) => {
                      setDocFile(e.target.files?.[0] || null);
                      setDocError(null);
                    }}
                    style={{ fontSize: '13px', padding: '6px', width: '100%' }}
                  />
                </div>
                <div>
                  <Button
                    type="submit"
                    variant="primary"
                    disabled={uploadingDoc || !docFile}
                    icon={uploadingDoc ? RefreshCw : Upload}
                    style={{ width: '100%' }}
                  >
                    {uploadingDoc ? 'Analyzing with AI...' : 'Upload & Scan with AI'}
                  </Button>
                </div>
              </div>
              {docError && (
                <div style={{ marginTop: '10px', color: '#dc2626', fontSize: '12px', fontWeight: '500' }}>
                  ⚠️ {docError}
                </div>
              )}
            </form>

            {/* List of Analyzed Reports */}
            {documents.length === 0 ? (
              <div className="empty-state-box">
                <FileText size={36} className="text-muted" aria-hidden="true" />
                <p>No medical reports uploaded yet. Upload a PDF or scan to test AI disease recognition.</p>
              </div>
            ) : (
              <div className="clinical-docs-grid">
                {documents.map((doc) => (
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

                    {/* Highlighted Diseases Badges */}
                    {doc.highlighted_diseases && doc.highlighted_diseases.length > 0 && (
                      <div className="clinical-doc-diseases">
                        <span className="clinical-doc-diseases__label">Highlighted Important Diseases:</span>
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

                    {/* Medications & Allergies if detected */}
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

                    {/* Actions: View and Delete */}
                    <div className="clinical-doc-card__actions" style={{ justifyContent: 'space-between' }}>
                      <a
                        href={getAuthenticatedDownloadUrl(doc.download_url)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="ui-btn ui-btn--sm ui-btn--secondary"
                      >
                        <ExternalLink size={14} /> View Original Document
                      </a>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => handleDeleteDocument(doc.id)}
                        icon={Trash2}
                        style={{ color: '#ef4444' }}
                      >
                        Delete Report
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
        )}

        {/* ─────────────────────────────────────────────────────────────
            EMERGENCY SCAN ALERTS AUDIT LOG
           ───────────────────────────────────────────────────────────── */}
        {activeTab === 'nfc' && (
        <>
        <Card className="scan-alerts-card">
          <CardHeader className="card-header-flex">
            <div>
              <CardTitle as="h2" icon={Bell}>
                Emergency NFC Tap & Scan Alerts Log ({filteredScanAlerts.length}
                {(scanFromDate || scanToDate) ? ` of ${scanAlerts.length}` : ''})
              </CardTitle>
              <CardSubtitle>
                Real-time telemetry recorded whenever your NFC wristband is tapped or scanned in an emergency.
              </CardSubtitle>
            </div>
            {scanAlerts.length > 0 && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--color-text-muted)', fontWeight: 600 }}>
                  <span>From</span>
                  <input
                    type="date"
                    aria-label="Filter scan alerts from date"
                    value={scanFromDate}
                    max={scanToDate || undefined}
                    onChange={(e) => setScanFromDate(e.target.value)}
                    className="ui-input"
                    style={{ width: 'auto', minHeight: '34px', padding: '4px 8px', fontSize: '12.5px' }}
                  />
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--color-text-muted)', fontWeight: 600 }}>
                  <span>To</span>
                  <input
                    type="date"
                    aria-label="Filter scan alerts to date"
                    value={scanToDate}
                    min={scanFromDate || undefined}
                    onChange={(e) => setScanToDate(e.target.value)}
                    className="ui-input"
                    style={{ width: 'auto', minHeight: '34px', padding: '4px 8px', fontSize: '12.5px' }}
                  />
                </label>
                {(scanFromDate || scanToDate) && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setScanFromDate('');
                      setScanToDate('');
                    }}
                  >
                    Clear
                  </Button>
                )}
              </div>
            )}
          </CardHeader>

          <CardContent>
            {scanAlerts.length === 0 ? (
              <p className="clinical-empty-text">No emergency scan events recorded yet.</p>
            ) : filteredScanAlerts.length === 0 ? (
              <p className="clinical-empty-text">No scan alerts found in the selected date range.</p>
            ) : (
              <div className="table-responsive">
                <table className="clinical-table" role="table">
                  <thead>
                    <tr>
                      <th scope="col">Event Timestamp</th>
                      <th scope="col">Scanner IP</th>
                      <th scope="col">Alert Recipient</th>
                      <th scope="col">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(showAllAlerts ? filteredScanAlerts : filteredScanAlerts.slice(0, 25)).map((alt) => (
                      <tr key={alt.id}>
                        <td>{new Date(alt.timestamp || alt.scanned_at).toLocaleString()}</td>
                        <td>
                          <code>{alt.ip_address || '127.0.0.1'}</code>
                          {alt.latitude && alt.longitude && (
                            <div style={{ marginTop: '4px' }}>
                              <a
                                href={`https://maps.google.com/?q=${alt.latitude},${alt.longitude}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                style={{
                                  fontSize: '11px',
                                  color: 'var(--color-primary, #0284c7)',
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  gap: '4px',
                                  textDecoration: 'none',
                                  fontWeight: 500,
                                }}
                              >
                                <MapPin size={12} /> GPS Pin ({Number(alt.latitude).toFixed(4)}, {Number(alt.longitude).toFixed(4)})
                              </a>
                            </div>
                          )}
                        </td>
                        <td>{alt.recipient_name} ({alt.recipient_phone})</td>
                        <td>
                          <Badge variant="success" size="sm" icon={CheckCircle2}>Dispatched</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {filteredScanAlerts.length > 25 && (
                  <div style={{ marginTop: '10px', textAlign: 'center' }}>
                    <Button type="button" variant="outline" size="sm" onClick={() => setShowAllAlerts((v) => !v)}>
                      {showAllAlerts ? 'Show Recent 25' : `Show All (${filteredScanAlerts.length})`}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        {/* ─────────────────────────────────────────────────────────────
            VERIFIED PROFILE ACCESS HISTORY (AUDIT LOG)
           ───────────────────────────────────────────────────────────── */}
        <Card className="scan-alerts-card" style={{ marginBottom: 'var(--space-6, 24px)' }}>
          <CardHeader className="card-header-flex">
            <div>
              <CardTitle as="h2" icon={ShieldCheck}>
                Protected Profile Access History (Audit Log) ({accessLogs.length})
              </CardTitle>
              <CardSubtitle>
                Records every time a verified doctor, receptionist, claims officer, or administrator views your name or protected records.
              </CardSubtitle>
            </div>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
              <Button
                variant="outline"
                size="sm"
                icon={Download}
                onClick={handleExportAuditLogs}
                disabled={accessLogs.length === 0}
              >
                Export Audit CSV
              </Button>
              <Link to="/patient/access-log" className="ui-btn ui-btn--outline ui-btn--sm">
                Full Audit Log View
              </Link>
            </div>
          </CardHeader>

          <CardContent>
            {accessLogs.length === 0 ? (
              <p className="clinical-empty-text">No verified user has accessed your protected profile yet.</p>
            ) : (
              <div className="table-responsive">
                <table className="clinical-table" role="table">
                  <thead>
                    <tr>
                      <th scope="col">Verified User</th>
                      <th scope="col">Role</th>
                      <th scope="col">Purpose</th>
                      <th scope="col">Timestamp</th>
                      <th scope="col">IP Address</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(showAllAuditLogs ? accessLogs : accessLogs.slice(0, 25)).map((log) => (
                      <tr key={log.id}>
                        <td><strong>{log.accessor_name || log.doctor_name}</strong></td>
                        <td><Badge variant="neutral" size="sm">{log.role || 'doctor'}</Badge></td>
                        <td>{log.purpose || 'Clinical record review'}</td>
                        <td>{new Date(log.timestamp).toLocaleString()}</td>
                        <td>
                          <code>{log.ip_address || '127.0.0.1'}</code>
                          {log.latitude && log.longitude && (
                            <div style={{ marginTop: '4px' }}>
                              <a
                                href={`https://maps.google.com/?q=${log.latitude},${log.longitude}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                style={{
                                  fontSize: '11px',
                                  color: 'var(--color-primary, #0284c7)',
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  gap: '4px',
                                  textDecoration: 'none',
                                  fontWeight: 500,
                                }}
                              >
                                <MapPin size={12} /> Clinic Pin ({Number(log.latitude).toFixed(4)}, {Number(log.longitude).toFixed(4)})
                              </a>
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {accessLogs.length > 25 && (
                  <div style={{ marginTop: '10px', textAlign: 'center' }}>
                    <Button type="button" variant="outline" size="sm" onClick={() => setShowAllAuditLogs((v) => !v)}>
                      {showAllAuditLogs ? 'Show Recent 25' : `Show All (${accessLogs.length})`}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>
        </>
        )}

        {/* Section 5: Who Accessed My Data (Role + Purpose + Timestamp, NO staff names) */}
        {activeTab === 'nfc' && dashboard && (
            <Card style={{ marginBottom: '20px' }}>
              <CardHeader>
                <CardTitle as="h2" icon={ShieldCheck}>
                  Who Accessed My Data ({dashboard.access_history?.length || 0})
                </CardTitle>
                <CardSubtitle>
                  Newest first — displays accessing role, purpose, and timestamp without staff names.
                </CardSubtitle>
              </CardHeader>
              <CardContent>
                {(!dashboard.access_history || dashboard.access_history.length === 0) ? (
                  <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted)' }}>No access events logged yet.</p>
                ) : (
                  <div style={{ display: 'grid', gap: '8px' }}>
                    {dashboard.access_history.slice(0, 15).map((item) => (
                      <div key={item.id} style={{ padding: '8px 12px', borderRadius: '8px', border: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', fontSize: '13px' }}>
                        <div>
                          <Badge variant="neutral" size="sm" style={{ marginRight: '8px' }}>{item.role}</Badge>
                          <span>{item.purpose}</span>
                        </div>
                        <span style={{ color: 'var(--color-text-muted)', fontSize: '12px' }}>
                          {new Date(item.timestamp).toLocaleString()}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
        )}

        {/* ─────────────────────────────────────────────────────────────
            IDENTIFICATION PHOTO UPLOAD & "WHAT DOCTORS WILL SEE" PREVIEW
           ───────────────────────────────────────────────────────────── */}
        {activeTab === 'profile' && (
        <>
        <div className="dashboard-grid-duo" style={{ marginBottom: 'var(--space-6, 24px)' }}>
          {/* Card 1: Photo Upload */}
          <Card className="patient-photo-card">
            <CardHeader>
              <CardTitle as="h2" icon={Camera}>
                Identification Photograph
              </CardTitle>
              <CardSubtitle>
                Secure clinical photo for verified physician identity verification.
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              {photoError && (
                <Alert variant="danger" onClose={() => setPhotoError(null)} className="mb-4">
                  {photoError}
                </Alert>
              )}

              <div style={{ display: 'flex', gap: '20px', alignItems: 'center', flexWrap: 'wrap', marginBottom: '16px' }}>
                <div style={{ width: '120px', height: '120px', borderRadius: '12px', overflow: 'hidden', border: '2px solid var(--color-border, #cbd5e1)', flexShrink: 0, position: 'relative' }}>
                  {photoPreview ? (
                    <img
                      src={photoPreview}
                      alt="Selected preview"
                      style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                    />
                  ) : profile?.photo ? (
                    <ProtectedImage
                      src={profile.photo}
                      alt={`${profile.first_name} ${profile.last_name}`}
                      style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                    />
                  ) : (
                    <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', backgroundColor: 'var(--color-bg-subtle, #f1f5f9)', color: 'var(--color-text-muted, #64748b)' }}>
                      <User size={36} style={{ opacity: 0.5 }} />
                      <span style={{ fontSize: '11px', marginTop: '4px' }}>No Photo</span>
                    </div>
                  )}
                </div>

                <div style={{ flex: 1, minWidth: '220px' }}>
                  <label className="ui-input-label" htmlFor="patient-photo-file-input">
                    Upload or Replace Photo (JPEG/PNG, max 2 MB):
                  </label>
                  <input
                    id="patient-photo-file-input"
                    type="file"
                    accept="image/jpeg,image/png"
                    onChange={handleSelectPhoto}
                    className="ui-input-control"
                    style={{ padding: '6px 10px', fontSize: '13px' }}
                  />

                  <div style={{ display: 'flex', gap: '8px', marginTop: '12px', flexWrap: 'wrap' }}>
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      icon={Upload}
                      loading={photoLoading}
                      disabled={!photoFile || photoLoading}
                      onClick={handleUploadPhoto}
                    >
                      {profile?.photo ? 'Save New Photo' : 'Upload Photo'}
                    </Button>

                    {profile?.photo && (
                      <Button
                        type="button"
                        variant="danger"
                        size="sm"
                        icon={Trash2}
                        loading={photoLoading}
                        disabled={photoLoading}
                        onClick={handleDeletePhoto}
                      >
                        Remove Photo
                      </Button>
                    )}
                  </div>
                </div>
              </div>

              {/* Mandatory Consent Notice */}
              <Alert variant="info" title="Privacy & Consent Notice" className="photo-consent-notice" style={{ fontSize: '13px' }}>
                By uploading this photo, you authorize registered emergency physicians to view your photograph during emergency intake and clinical identity verification. Your photo is strictly protected and never shown on public tags.
              </Alert>
            </CardContent>
          </Card>

          {/* Card 2: "What Doctors Will See" Live Preview */}
          <Card className="doctor-preview-card" style={{ border: '2px dashed var(--color-primary, #0284c7)', backgroundColor: 'var(--color-bg-subtle, #f8fafc)' }}>
            <CardHeader>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', flexWrap: 'wrap', gap: '8px' }}>
                <CardTitle as="h2" icon={Eye}>
                  What Doctors Will See
                </CardTitle>
                <Badge variant="primary" icon={Lock}>
                  Restricted Doctor View
                </Badge>
              </div>
              <CardSubtitle>
                Live simulation of the identity card visible to verified doctors during ER intake.
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              <div className="clinical-identity-box" style={{ margin: 0, padding: '16px', backgroundColor: '#ffffff', borderRadius: '12px', border: '1px solid var(--color-border, #e2e8f0)' }}>
                <div style={{ display: 'flex', gap: '16px', alignItems: 'flex-start', flexWrap: 'wrap' }}>
                  <div style={{ width: '88px', height: '88px', borderRadius: '10px', overflow: 'hidden', border: '1px solid #cbd5e1', flexShrink: 0, backgroundColor: '#f1f5f9' }}>
                    {photoPreview ? (
                      <img src={photoPreview} alt="Doctor preview" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                    ) : profile?.photo ? (
                      <ProtectedImage src={profile.photo} alt="Doctor preview" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                    ) : (
                      <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: '#64748b' }}>
                        <User size={28} style={{ opacity: 0.5 }} />
                        <span style={{ fontSize: '10px' }}>Placeholder</span>
                      </div>
                    )}
                  </div>

                  <div style={{ flex: 1, minWidth: '180px' }}>
                    <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--color-text, #0f172a)' }}>
                      {profile?.first_name} {profile?.last_name}
                    </div>
                    <div style={{ display: 'inline-block', marginTop: '4px' }}>
                      <Badge variant="emergency" size="sm">
                        Blood: {profile?.blood_group || 'UNKNOWN'}
                      </Badge>
                    </div>

                    <div style={{ marginTop: '8px', fontSize: '12px', color: 'var(--color-text-muted, #475569)' }}>
                      <div><strong>Primary:</strong> {profile?.emergency_name_1 || 'Not set'} {profile?.emergency_phone_1 ? `(${profile.emergency_phone_1})` : ''}</div>
                      {profile?.emergency_name_2 && (
                        <div style={{ marginTop: '2px' }}><strong>Secondary:</strong> {profile.emergency_name_2} ({profile.emergency_phone_2})</div>
                      )}
                    </div>
                  </div>
                </div>

                <div style={{ marginTop: '12px', paddingTop: '10px', borderTop: '1px solid #f1f5f9', fontSize: '12px' }}>
                  <div style={{ marginBottom: '6px' }}>
                    <span style={{ fontWeight: 600, color: '#475569', fontSize: '11px', textTransform: 'uppercase', display: 'block' }}>Identification Marks:</span>
                    <span style={{ color: '#0f172a' }}>{profile?.identification_marks || 'No distinct marks recorded'}</span>
                  </div>
                  <div>
                    <span style={{ fontWeight: 600, color: '#475569', fontSize: '11px', textTransform: 'uppercase', display: 'block' }}>Appearance Description:</span>
                    <span style={{ color: '#0f172a' }}>{profile?.appearance_notes || 'No appearance notes recorded'}</span>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* ─────────────────────────────────────────────────────────────
            TWO-COLUMN: PERSONAL PROFILE & EMERGENCY CONTACTS
           ───────────────────────────────────────────────────────────── */}
        <div className="dashboard-grid-duo">
          {/* Profile Form */}
          <Card>
            <CardHeader>
              <CardTitle as="h2" icon={User}>
                Profile, Emergency Contacts & Identifiers
              </CardTitle>
              <CardSubtitle>
                Manage your primary and secondary contacts, plus physical traits for doctors.
              </CardSubtitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSaveProfile} className="patient-profile-form">
                <h4 style={{ fontSize: '13px', fontWeight: 600, color: 'var(--color-primary, #0284c7)', marginBottom: '8px', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                  Emergency Contacts (Name is Private; Relation &amp; Phone are Public)
                </h4>

                <div className="form-row-duo">
                  <Input
                    label="Primary Contact Name (Private — Never Public)"
                    name="emergency_name_1"
                    placeholder="e.g. Priya Kumar"
                    value={profile?.emergency_name_1 || ''}
                    onChange={handleProfileChange}
                  />
                  <Input
                    label="Primary Contact Relation (Public)"
                    name="emergency_relation_1"
                    placeholder="e.g. Spouse / Mother"
                    value={profile?.emergency_relation_1 || ''}
                    onChange={handleProfileChange}
                  />
                </div>
                <Input
                  label="Primary Contact Phone (Public)"
                  name="emergency_phone_1"
                  placeholder="e.g. +91-98765-43211"
                  value={profile?.emergency_phone_1 || ''}
                  onChange={handleProfileChange}
                />

                <div className="form-row-duo">
                  <Input
                    label="Secondary Contact Name (Optional, Private)"
                    name="emergency_name_2"
                    placeholder="e.g. Anand Kumar"
                    value={profile?.emergency_name_2 || ''}
                    onChange={handleProfileChange}
                  />
                  <Input
                    label="Secondary Contact Relation (Optional, Public)"
                    name="emergency_relation_2"
                    placeholder="e.g. Brother / Friend"
                    value={profile?.emergency_relation_2 || ''}
                    onChange={handleProfileChange}
                  />
                </div>
                <Input
                  label="Secondary Contact Phone (Optional, Public)"
                  name="emergency_phone_2"
                  placeholder="e.g. +91-98765-43212"
                  value={profile?.emergency_phone_2 || ''}
                  onChange={handleProfileChange}
                />

                <h4 style={{ fontSize: '13px', fontWeight: 600, color: 'var(--color-primary, #0284c7)', marginTop: '16px', marginBottom: '8px', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                  Doctor-Only Physical Identifiers
                </h4>

                <Input
                  as="textarea"
                  rows={2}
                  label="Identification Marks (Moles, Scars, Tattoos, Birthmarks)"
                  name="identification_marks"
                  placeholder="e.g. Mole below right eye, 2-inch surgical scar on left forearm"
                  value={profile?.identification_marks || ''}
                  onChange={handleProfileChange}
                  helperText="Restricted to verified medical staff. Never revealed on public NFC cards."
                />

                <Input
                  as="textarea"
                  rows={2}
                  label="Appearance Notes (Height, Build, Hair, Glasses, Complexion)"
                  name="appearance_notes"
                  placeholder="e.g. Height 5 ft 9 in, athletic build, dark hair, spectacles"
                  value={profile?.appearance_notes || ''}
                  onChange={handleProfileChange}
                  helperText="Helps attending ER trauma physicians visually confirm unconscious patients."
                />

                <h4 style={{ fontSize: '13px', fontWeight: 600, color: 'var(--color-primary, #0284c7)', marginTop: '16px', marginBottom: '8px', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                  Demographics & Registration
                </h4>

                <div className="form-row-duo">
                  <Input
                    label="First Name"
                    name="first_name"
                    required
                    value={profile?.first_name || ''}
                    onChange={handleProfileChange}
                  />
                  <Input
                    label="Last Name"
                    name="last_name"
                    required
                    value={profile?.last_name || ''}
                    onChange={handleProfileChange}
                  />
                </div>

                <div className="form-row-duo">
                  <Input
                    as="select"
                    label="Blood Group"
                    name="blood_group"
                    value={profile?.blood_group || ''}
                    onChange={handleProfileChange}
                  >
                    {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-', 'UNKNOWN'].map((bg) => (
                      <option key={bg} value={bg}>{bg}</option>
                    ))}
                  </Input>

                  <Input
                    label="Personal Contact Phone"
                    name="phone"
                    value={profile?.phone || ''}
                    onChange={handleProfileChange}
                  />
                </div>

                {/* Proof of Blood Group Verification Panel */}
                <div
                  style={{
                    padding: '14px',
                    borderRadius: '10px',
                    marginBottom: '14px',
                    backgroundColor: profile?.blood_group_verified ? '#f0fdf4' : '#fffbeb',
                    border: `1px solid ${profile?.blood_group_verified ? '#86efac' : '#fcd34d'}`,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '6px' }}>
                    <strong style={{ fontSize: '13px', color: profile?.blood_group_verified ? '#166534' : '#92400e' }}>
                      Proof of Blood Group Report (Required for Emergency Display)
                    </strong>
                    <Badge variant={profile?.blood_group_verified ? 'success' : 'warning'} size="sm">
                      {profile?.blood_group_verified ? 'Verified Match' : 'Not Verified'}
                    </Badge>
                  </div>
                  <p style={{ margin: '0 0 10px', fontSize: '12px', color: '#475569' }}>
                    {profile?.blood_group_proof_note ||
                      'Choose your blood group above and upload an official blood group lab report (PDF, JPG, PNG, WEBP, TXT). Blood group appears on emergency card only when both match.'}
                  </p>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'center' }}>
                    <input
                      type="file"
                      aria-label="Proof of Blood Group Report"
                      accept=".pdf,.png,.jpg,.jpeg,.webp,.bmp,.txt"
                      onChange={(e) => {
                        setBgProofFile(e.target.files?.[0] || null);
                        setBgProofError(null);
                      }}
                      style={{ fontSize: '12px', flex: '1 1 200px' }}
                    />
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      loading={bgProofLoading}
                      disabled={!bgProofFile || bgProofLoading}
                      onClick={handleUploadBloodGroupProof}
                    >
                      Verify &amp; Upload Proof
                    </Button>
                    {profile?.blood_group_proof_url && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={bgProofLoading}
                        onClick={handleDeleteBloodGroupProof}
                      >
                        Remove Proof
                      </Button>
                    )}
                  </div>
                  {bgProofError && (
                    <div style={{ marginTop: '8px', fontSize: '12px', fontWeight: 600, color: '#dc2626' }}>
                      {bgProofError}
                    </div>
                  )}
                </div>

                <div className="form-row-duo">
                  <Input
                    label="City / Municipality"
                    name="city"
                    value={profile?.city || ''}
                    onChange={handleProfileChange}
                  />
                  <Input
                    label="Gender"
                    name="gender"
                    value={profile?.gender || ''}
                    onChange={handleProfileChange}
                  />
                </div>

                <div className="form-row-duo">
                  <Input
                    label="Residential Street Address (Restricted to Doctors)"
                    name="address"
                    value={profile?.address || ''}
                    onChange={handleProfileChange}
                  />
                  <Input
                    label="ABHA Health ID (Private — Doctors Only)"
                    name="abha_id"
                    placeholder="e.g. 91-0000-0000-0001"
                    value={profile?.abha_id || ''}
                    onChange={handleProfileChange}
                  />
                </div>

                <div style={{ marginTop: '16px' }}>
                  <Button
                    type="submit"
                    variant="primary"
                    size="md"
                    loading={saveLoading}
                    icon={ShieldCheck}
                  >
                    Save Profile & Identifiers
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          {/* Emergency Contacts Manager */}
          <Card>
            <CardHeader className="card-header-flex">
              <div>
                <CardTitle as="h2" icon={Phone}>
                  Emergency Contacts ({contacts.length})
                </CardTitle>
                <CardSubtitle>First responders dial these numbers in an emergency.</CardSubtitle>
              </div>
              <Button
                variant="outline"
                size="sm"
                icon={Plus}
                onClick={() => setShowAddContact(!showAddContact)}
              >
                {showAddContact ? 'Cancel' : 'Add Contact'}
              </Button>
            </CardHeader>

            <CardContent>
              {showAddContact && (
                <form onSubmit={handleAddContact} className="add-contact-box">
                  <Input
                    label="Contact Full Name"
                    required
                    placeholder="e.g. Bob Sharma"
                    value={newContact.name}
                    onChange={(e) => setNewContact({ ...newContact, name: e.target.value })}
                  />
                  <div className="form-row-duo">
                    <Input
                      label="Phone Number"
                      required
                      placeholder="+1-555-0102"
                      value={newContact.phone}
                      onChange={(e) => setNewContact({ ...newContact, phone: e.target.value })}
                    />
                    <Input
                      label="Relationship"
                      placeholder="e.g. Spouse / Parent"
                      value={newContact.relation}
                      onChange={(e) => setNewContact({ ...newContact, relation: e.target.value })}
                    />
                  </div>
                  <Button type="submit" variant="primary" size="md" icon={Plus}>
                    Save Emergency Contact
                  </Button>
                </form>
              )}

              <div className="contacts-stack">
                {contacts.length === 0 ? (
                  <p className="clinical-empty-text">No emergency contacts registered yet.</p>
                ) : (
                  contacts.map((c, idx) => (
                    <div key={c.id} className="patient-contact-row">
                      <div>
                        <strong>{c.name}</strong>
                        {c.relation && <span className="ui-badge ui-badge--neutral ui-badge--sm ml-2">{c.relation}</span>}
                        {idx === 0 && <span className="ui-badge ui-badge--primary ui-badge--sm ml-2">Primary Next-of-Kin</span>}
                        <p className="patient-contact-phone">{c.phone}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteContact(c.id)}
                        className="ui-btn-icon-danger"
                        aria-label={`Delete contact ${c.name}`}
                      >
                        <Trash2 size={16} aria-hidden="true" />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </CardContent>
          </Card>
        </div>
        </>
        )}
      </div>
    </main>
  );
}
