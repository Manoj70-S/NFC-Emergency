import React from 'react';

/**
 * Accessible Status & Role Badge Component
 * Pairs clear text with optional semantic icons (never relying on color alone).
 */
export default function Badge({
  children,
  variant = 'neutral',
  size = 'md',
  icon: Icon,
  className = '',
  ...props
}) {
  return (
    <span
      className={`ui-badge ui-badge--${variant} ui-badge--${size} ${className}`}
      {...props}
    >
      {Icon && <Icon size={size === 'sm' ? 12 : 14} className="ui-badge__icon" aria-hidden="true" />}
      <span className="ui-badge__text">{children}</span>
    </span>
  );
}
