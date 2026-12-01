import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  AlertCircle,
  Info,
  ShieldAlert,
  X,
} from 'lucide-react';

const ALERT_ICONS = {
  info: Info,
  success: CheckCircle2,
  warning: AlertTriangle,
  danger: AlertCircle,
  emergency: ShieldAlert,
};

/**
 * Clinical Alert Banner
 * High contrast, legible alerts for emergency warnings, HIPAA notices, and transaction feedback.
 */
export default function Alert({
  children,
  variant = 'info',
  title,
  icon: CustomIcon,
  onClose,
  className = '',
  ...props
}) {
  const Icon = CustomIcon || ALERT_ICONS[variant] || Info;

  return (
    <div
      role={variant === 'emergency' || variant === 'danger' ? 'alert' : 'status'}
      className={`ui-alert ui-alert--${variant} ${className}`}
      {...props}
    >
      <div className="ui-alert__icon-wrap">
        <Icon size={20} className="ui-alert__icon" aria-hidden="true" />
      </div>

      <div className="ui-alert__body">
        {title && <h4 className="ui-alert__title">{title}</h4>}
        <div className="ui-alert__content">{children}</div>
      </div>

      {onClose && (
        <button
          type="button"
          onClick={onClose}
          className="ui-alert__close"
          aria-label="Dismiss alert"
        >
          <X size={16} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
