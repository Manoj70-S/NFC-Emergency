/**
 * API client with JWT storage, Bearer authentication headers,
 * and automatic refresh token rotation.
 */
export const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';


export const getAuthToken = () => localStorage.getItem('access_token');
export const getRefreshToken = () => localStorage.getItem('refresh_token');
export const getUserData = () => {
  try {
    const raw = localStorage.getItem('user_data');
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
};

export const getDeviceId = () => {
  let id = localStorage.getItem('doctor_device_id');
  if (!id) {
    id = 'dev_' + Math.random().toString(36).substring(2, 10) + '_' + Date.now().toString(36);
    localStorage.setItem('doctor_device_id', id);
  }
  return id;
};

export const getDeviceName = () => {
  const ua = navigator.userAgent;
  if (/iPhone|iPad/i.test(ua)) return 'Apple iOS Device';
  if (/Android/i.test(ua)) return 'Android Device';
  if (/Mac/i.test(ua)) return 'macOS Workstation';
  if (/Windows/i.test(ua)) return 'Windows Workstation';
  return 'Web Browser';
};

export const getStoredDoctorToken = () => {
  const token = getAuthToken();
  const user = getUserData();
  if (token && user?.role === 'doctor' && user?.is_verified) {
    return token;
  }
  return null;
};

export const setAuthSession = (data) => {
  if (data.access) localStorage.setItem('access_token', data.access);
  if (data.refresh) localStorage.setItem('refresh_token', data.refresh);
  const userData = {
    user_id: data.user_id,
    username: data.username,
    first_name: data.first_name,
    last_name: data.last_name,
    role: data.role,
    is_verified: data.is_verified ?? false,
    face_verified: Boolean(data.face_verified),
    email_verified: Boolean(data.email_verified),
    email_verification_required: Boolean(data.email_verification_required),
    device_id: data.device_id || getDeviceId(),
  };
  localStorage.setItem('user_data', JSON.stringify(userData));
};

export const clearAuthSession = () => {
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  localStorage.removeItem('user_data');
};

function buildApiUrl(endpoint) {
  if (endpoint.startsWith('http://') || endpoint.startsWith('https://')) {
    return endpoint;
  }
  // Strip trailing /api or /api/ from API_BASE to prevent /api/api double prefix
  const base = API_BASE.replace(/\/api\/?$/, '');
  const cleanPath = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;
  const normalizedPath = cleanPath.startsWith('/api/') ? cleanPath : `/api${cleanPath}`;
  return `${base}${normalizedPath}`;
}

export async function apiRequest(endpoint, options = {}) {
  const url = buildApiUrl(endpoint);
  const headers = {
    'Content-Type': 'application/json',
    'X-Device-Id': getDeviceId(),
    'X-Device-Name': getDeviceName(),
    ...(options.headers || {}),
  };

  if (options.body instanceof FormData) {
    delete headers['Content-Type'];
  }

  const token = getAuthToken();
  if (token && !headers['Authorization']) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let response = await fetch(url, {
    ...options,
    headers,
  });

  // Attempt refresh if 401 Unauthorized and refresh token exists
  if (response.status === 401 && getRefreshToken() && !options._isRetry) {
    const refreshed = await attemptTokenRefresh();
    if (refreshed) {
      headers['Authorization'] = `Bearer ${getAuthToken()}`;
      response = await fetch(url, {
        ...options,
        _isRetry: true,
        headers,
      });
    }
  }

  return response;
}

let activeRefreshPromise = null;

async function attemptTokenRefresh() {
  if (activeRefreshPromise) return activeRefreshPromise;

  const refresh = getRefreshToken();
  if (!refresh) return false;

  activeRefreshPromise = (async () => {
    try {
      const res = await fetch(buildApiUrl('/auth/refresh/'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh }),
      });

      if (res.ok) {
        const data = await res.json();
        if (data.access) {
          localStorage.setItem('access_token', data.access);
          if (data.refresh) localStorage.setItem('refresh_token', data.refresh);
          return true;
        }
      }
    } catch (err) {
      console.error('Token refresh failed', err);
    }

    clearAuthSession();
    window.dispatchEvent(new Event('auth-session-expired'));
    return false;
  })().finally(() => {
    activeRefreshPromise = null;
  });

  return activeRefreshPromise;
}

export function getAuthenticatedDownloadUrl(url) {
  if (!url) return '#';
  let targetUrl = url;
  if (!targetUrl.startsWith('http://') && !targetUrl.startsWith('https://')) {
    const base = API_BASE.replace(/\/api\/?$/, '');
    if (base) {
      targetUrl = `${base}${targetUrl.startsWith('/') ? '' : '/'}${targetUrl}`;
    }
  }
  const token = getAuthToken();
  const separator = targetUrl.includes('?') ? '&' : '?';
  const deviceId = getDeviceId();
  let finalUrl = token ? `${targetUrl}${separator}token=${encodeURIComponent(token)}` : targetUrl;
  if (deviceId && token) {
    finalUrl += `&device_id=${encodeURIComponent(deviceId)}`;
  }
  return finalUrl;
}

let lastBackendWarmAt = 0;

/**
 * Wake Render backend & pre-establish TLS in the background before interactive login/actions.
 */
export function warmBackend() {
  const now = Date.now();
  if (now - lastBackendWarmAt < 120000) return;
  lastBackendWarmAt = now;
  const base = API_BASE.replace(/\/api\/?$/, '');
  fetch(`${base}/api/health/`, { method: 'GET', keepalive: true }).catch(() => {});
}
