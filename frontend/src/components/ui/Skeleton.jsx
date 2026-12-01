import React from 'react';

/**
 * Fast, lightweight CSS-only Skeleton Loader
 * Prevents layout shift and feels instantaneous on 3G/poor connections under stress.
 */
export function Skeleton({
  width,
  height,
  borderRadius,
  className = '',
  style = {},
  ...props
}) {
  return (
    <div
      className={`ui-skeleton ${className}`}
      style={{
        width: width || '100%',
        height: height || '1rem',
        borderRadius: borderRadius || 'var(--radius-sm)',
        ...style,
      }}
      aria-hidden="true"
      {...props}
    />
  );
}

export function SkeletonText({ lines = 3, className = '' }) {
  return (
    <div className={`ui-skeleton-text ${className}`} aria-hidden="true">
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton
          key={i}
          height="14px"
          width={i === lines - 1 ? '60%' : '100%'}
          style={{ marginBottom: '8px' }}
        />
      ))}
    </div>
  );
}

export function SkeletonEmergencyCard() {
  return (
    <div className="ui-skeleton-emergency" aria-label="Loading emergency information...">
      <div className="ui-skeleton-emergency__header">
        <Skeleton width="180px" height="28px" borderRadius="999px" style={{ margin: '0 auto 12px' }} />
        <Skeleton width="240px" height="36px" style={{ margin: '0 auto 8px' }} />
        <Skeleton width="140px" height="18px" style={{ margin: '0 auto' }} />
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginTop: '16px' }}>
        <Skeleton height="88px" borderRadius="12px" />
        <Skeleton height="88px" borderRadius="12px" />
      </div>

      <div style={{ marginTop: '16px' }}>
        <Skeleton height="96px" borderRadius="14px" />
      </div>

      <div style={{ marginTop: '16px' }}>
        <Skeleton height="52px" borderRadius="12px" />
      </div>
    </div>
  );
}

export default Skeleton;
