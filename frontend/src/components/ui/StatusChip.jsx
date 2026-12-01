import React from 'react';
import {
  Clock,
  Eye,
  CheckCircle2,
  XCircle,
  Check,
  Building2,
  UserCheck,
  FileText,
  AlertCircle,
  CreditCard,
} from 'lucide-react';

const STATUS_CONFIGS = {
  SUBMITTED: {
    label: 'Submitted',
    variant: 'warning',
    icon: Clock,
  },
  UNDER_REVIEW: {
    label: 'Under Review',
    variant: 'primary',
    icon: Eye,
  },
  APPROVED: {
    label: 'Approved',
    variant: 'success',
    icon: CheckCircle2,
  },
  PARTIAL: {
    label: 'Partially Approved',
    variant: 'warning',
    icon: AlertCircle,
  },
  REJECTED: {
    label: 'Rejected',
    variant: 'emergency',
    icon: XCircle,
  },
  SETTLED: {
    label: 'Settled & Paid',
    variant: 'success',
    icon: Check,
  },
  ADMITTED: {
    label: 'Active In-Patient',
    variant: 'primary',
    icon: Building2,
  },
  DISCHARGED: {
    label: 'Discharged',
    variant: 'neutral',
    icon: UserCheck,
  },
  FINALIZED: {
    label: 'Bill Locked',
    variant: 'neutral',
    icon: FileText,
  },
  PAID: {
    label: 'Settled & Paid',
    variant: 'success',
    icon: CreditCard,
  },
  PENDING: {
    label: 'Pending',
    variant: 'warning',
    icon: Clock,
  },
};

/**
 * StatusChip Component
 * Clinical status indicator with icons + human-readable labels for non-technical users.
 */
export default function StatusChip({ status, label, className = '', size = 'md' }) {
  const normStatus = (status || '').toUpperCase();
  const config = STATUS_CONFIGS[normStatus] || {
    label: label || status || 'Unknown',
    variant: 'neutral',
    icon: FileText,
  };

  const Icon = config.icon;
  const displayLabel = label || config.label;

  return (
    <span className={`ui-status-chip ui-status-chip--${config.variant} ui-status-chip--${size} ${className}`}>
      <Icon size={size === 'sm' ? 12 : 14} className="ui-status-chip__icon" aria-hidden="true" />
      <span className="ui-status-chip__label">{displayLabel}</span>
    </span>
  );
}
