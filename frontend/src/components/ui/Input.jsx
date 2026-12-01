import React from 'react';
import { AlertCircle } from 'lucide-react';

/**
 * Accessible Clinical Input Component
 * Enforces visible labels, >=44px touch targets, error validation text, and focus states.
 */
export default function Input({
  id,
  name,
  label,
  type = 'text',
  value,
  onChange,
  placeholder,
  required = false,
  disabled = false,
  error,
  helperText,
  icon: Icon,
  className = '',
  as = 'input',
  rows = 3,
  children,
  ...props
}) {
  const inputId = id || name || `input-${Math.random().toString(36).substring(2, 9)}`;
  const errorId = error ? `${inputId}-error` : undefined;
  const helperId = helperText ? `${inputId}-helper` : undefined;
  const Component = as;

  return (
    <div className={`ui-input-group ${error ? 'ui-input-group--error' : ''} ${className}`}>
      {label && (
        <label htmlFor={inputId} className="ui-input-label">
          {label}
          {required && <span className="ui-input-required" aria-hidden="true"> *</span>}
        </label>
      )}

      <div className="ui-input-wrapper">
        {Icon && <Icon size={18} className="ui-input-icon" aria-hidden="true" />}
        <Component
          id={inputId}
          name={name}
          type={as === 'input' ? type : undefined}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          required={required}
          disabled={disabled}
          rows={as === 'textarea' ? rows : undefined}
          aria-invalid={Boolean(error)}
          aria-describedby={[errorId, helperId].filter(Boolean).join(' ') || undefined}
          className={`ui-input-control ${Icon ? 'ui-input-control--with-icon' : ''}`}
          {...props}
        >
          {as === 'select' ? children : null}
        </Component>
      </div>

      {error && (
        <p id={errorId} className="ui-input-error" role="alert">
          <AlertCircle size={14} aria-hidden="true" />
          <span>{error}</span>
        </p>
      )}

      {!error && helperText && (
        <p id={helperId} className="ui-input-helper">
          {helperText}
        </p>
      )}
    </div>
  );
}
