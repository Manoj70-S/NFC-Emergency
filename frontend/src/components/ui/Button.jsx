import React from 'react';

/**
 * Accessible Clinical Button Component
 * - Minimum 44px touch targets on mobile
 * - High-contrast WCAG AA compliance
 * - Dedicated 'emergency' and 'danger' variants
 */
export default function Button({
  children,
  variant = 'primary',
  size = 'md',
  fullWidth = false,
  loading = false,
  disabled = false,
  icon: Icon,
  iconPosition = 'left',
  type = 'button',
  onClick,
  className = '',
  as = 'button',
  href,
  ...props
}) {
  const Component = href ? 'a' : as;

  const baseClass = 'ui-btn';
  const variantClass = `ui-btn--${variant}`;
  const sizeClass = `ui-btn--${size}`;
  const widthClass = fullWidth ? 'ui-btn--full' : '';
  const loadingClass = loading ? 'ui-btn--loading' : '';

  const combinedClasses = [
    baseClass,
    variantClass,
    sizeClass,
    widthClass,
    loadingClass,
    className,
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <Component
      type={href ? undefined : type}
      href={href}
      onClick={disabled || loading ? undefined : onClick}
      disabled={disabled || loading}
      aria-busy={loading}
      className={combinedClasses}
      {...props}
    >
      {loading ? (
        <span className="ui-btn__loader" aria-hidden="true" />
      ) : Icon && iconPosition === 'left' ? (
        <Icon size={size === 'sm' ? 14 : size === 'lg' ? 20 : 18} className="ui-btn__icon" />
      ) : null}

      <span className="ui-btn__content">{children}</span>

      {!loading && Icon && iconPosition === 'right' && (
        <Icon size={size === 'sm' ? 14 : size === 'lg' ? 20 : 18} className="ui-btn__icon" />
      )}
    </Component>
  );
}
