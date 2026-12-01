import React from 'react';

/**
 * Clinical Card Component
 * Clean, calm, structured container for medical sections and vital stats.
 */
export function Card({
  children,
  variant = 'default',
  className = '',
  role,
  ariaLabel,
  ...props
}) {
  const variantClass = `ui-card--${variant}`;
  return (
    <div
      className={`ui-card ${variantClass} ${className}`}
      role={role}
      aria-label={ariaLabel}
      {...props}
    >
      {children}
    </div>
  );
}

export function CardHeader({ children, className = '', ...props }) {
  return (
    <div className={`ui-card__header ${className}`} {...props}>
      {children}
    </div>
  );
}

export function CardTitle({ children, className = '', as = 'h3', icon: Icon, ...props }) {
  const Component = as;
  return (
    <Component className={`ui-card__title ${className}`} {...props}>
      {Icon && <Icon size={18} className="ui-card__title-icon" />}
      <span>{children}</span>
    </Component>
  );
}

export function CardSubtitle({ children, className = '', ...props }) {
  return (
    <p className={`ui-card__subtitle ${className}`} {...props}>
      {children}
    </p>
  );
}

export function CardContent({ children, className = '', ...props }) {
  return (
    <div className={`ui-card__content ${className}`} {...props}>
      {children}
    </div>
  );
}

export function CardFooter({ children, className = '', ...props }) {
  return (
    <div className={`ui-card__footer ${className}`} {...props}>
      {children}
    </div>
  );
}

export default Card;
