/**
 * Plain-English labels for internal workflow, claim, and bill-item origin codes
 * so patients, students, doctors, receptionists, and reviewers understand every status.
 */

export const WORKFLOW_STATUS_LABELS = {
  DRAFT: 'Draft (Needs Reception Check)',
  draft: 'Draft (Needs Reception Check)',
  verified: 'Verified by Reception',
  awaiting_patient: 'Waiting for Patient Confirmation',
  confirmed: 'Confirmed by Patient',
  disputed: 'Disputed by Patient',
  claim_pending: 'Consented — Awaiting Reception Dispatch',
  self_pay: 'Self-Pay (No Insurance Claim)',
  sent: 'Sent to Insurer (In Queue)',
  received: 'New in Insurer Queue',
  ai_checking: 'Running AI Check…',
  ai_checked: 'AI Suggestion Ready',
  ai_unavailable: 'AI Unavailable (Manual Review Ready)',
  in_manual_review: 'Under Human Review',
  more_info_requested: 'More Info Requested by Insurer',
  accepted: 'Approved by Insurer',
  rejected: 'Rejected by Insurer',
  rejected_by_receptionist: 'Returned to Doctor by Reception',
  APPROVED: 'Approved',
  REJECTED: 'Rejected',
  PAID: 'Paid',
};

export function formatWorkflowStatus(status) {
  if (!status) return 'Pending';
  return WORKFLOW_STATUS_LABELS[status] || status.replace(/_/g, ' ');
}

export function formatOriginLabel(origin) {
  if (origin === 'discharge') return 'Discharge / Ward';
  return 'Doctor Visit';
}
