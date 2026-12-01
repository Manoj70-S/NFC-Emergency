import React, { useEffect, useState } from 'react';
import { apiRequest } from '../../api/client';
import { User } from 'lucide-react';

/**
 * ProtectedImage fetches images that require authentication headers (Bearer token)
 * via the API client, creating a temporary object URL for rendering.
 */
export default function ProtectedImage({
  src,
  alt = 'Protected Image',
  className = '',
  fallback = null,
  style = {},
}) {
  const [blobUrl, setBlobUrl] = useState(null);
  const [loading, setLoading] = useState(Boolean(src));
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    let isMounted = true;
    let createdUrl = null;

    if (!src) {
      setBlobUrl(null);
      setLoading(false);
      return;
    }

    if (src.startsWith('blob:') || src.startsWith('data:')) {
      setBlobUrl(src);
      setLoading(false);
      return;
    }

    async function fetchImage() {
      setLoading(true);
      setHasError(false);

      try {
        const response = await apiRequest(src);
        if (!isMounted) return;

        if (response.ok) {
          const blob = await response.blob();
          if (!isMounted) return;
          createdUrl = URL.createObjectURL(blob);
          setBlobUrl(createdUrl);
        } else {
          setHasError(true);
        }
      } catch {
        if (isMounted) setHasError(true);
      } finally {
        if (isMounted) setLoading(false);
      }
    }

    fetchImage();

    return () => {
      isMounted = false;
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [src]);

  if (loading) {
    return (
      <div
        className={`protected-img-loading ${className}`}
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: 'var(--color-bg-subtle, #f1f5f9)',
          minHeight: '120px',
          borderRadius: 'var(--radius-lg, 12px)',
          ...style,
        }}
      >
        <span style={{ fontSize: '12px', color: 'var(--color-text-muted, #64748b)' }}>Loading photo...</span>
      </div>
    );
  }

  if (hasError || !blobUrl) {
    if (fallback) return fallback;
    return (
      <div
        className={`protected-img-placeholder ${className}`}
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: 'var(--color-bg-subtle, #f1f5f9)',
          color: 'var(--color-text-muted, #64748b)',
          border: '1px dashed var(--color-border, #cbd5e1)',
          minHeight: '120px',
          borderRadius: 'var(--radius-lg, 12px)',
          padding: '12px',
          textAlign: 'center',
          ...style,
        }}
      >
        <User size={32} style={{ opacity: 0.5, marginBottom: '6px' }} />
        <span style={{ fontSize: '12px', fontWeight: 500 }}>No Photo Uploaded</span>
      </div>
    );
  }

  return (
    <img
      src={blobUrl}
      alt={alt}
      className={className}
      style={{
        objectFit: 'cover',
        ...style,
      }}
    />
  );
}
