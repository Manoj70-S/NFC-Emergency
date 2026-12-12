import React, { createContext, useContext, useState, useEffect } from 'react';
import {
  getUserData,
  setAuthSession,
  clearAuthSession,
  apiRequest,
  getAuthToken,
  getDeviceId,
  getDeviceName,
} from '../api/client';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => getUserData());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // Check if token is still valid on startup
    const currentUser = getUserData();
    setUser(currentUser);
    setLoading(false);

    // Sync email verification requirement for existing stored sessions
    if (
      currentUser &&
      (currentUser.role === 'patient' || currentUser.role === 'doctor') &&
      currentUser.email_verification_required === undefined &&
      getAuthToken()
    ) {
      apiRequest('/auth/email-verification/')
        .then((res) => (res.ok ? res.json() : null))
        .then((st) => {
          if (!st || !st.supported) return;
          setUser((prev) => {
            if (!prev) return null;
            const next = {
              ...prev,
              email_verified: Boolean(st.is_verified),
              email_verification_required: Boolean(!st.is_verified && !st.exempt),
            };
            localStorage.setItem('user_data', JSON.stringify(next));
            return next;
          });
        })
        .catch(() => {});
    }

    const handleSessionExpired = () => setUser(null);
    window.addEventListener('auth-session-expired', handleSessionExpired);
    return () => window.removeEventListener('auth-session-expired', handleSessionExpired);
  }, []);

  const login = async (username, password) => {
    const res = await apiRequest('/auth/login/', {
      method: 'POST',
      body: JSON.stringify({
        username,
        password,
        device_id: getDeviceId(),
        device_name: getDeviceName(),
      }),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || 'Login failed. Please check your credentials.');
    }

    const data = await res.json();
    setAuthSession(data);
    const updatedUser = {
      user_id: data.user_id,
      username: data.username,
      first_name: data.first_name,
      last_name: data.last_name,
      role: data.role,
      is_verified: data.is_verified ?? false,
      face_verified: Boolean(data.face_verified),
      email_verified: Boolean(data.email_verified),
      email_verification_required: Boolean(data.email_verification_required),
    };
    setUser(updatedUser);
    return updatedUser;
  };

  const loginWithSession = (data) => {
    setAuthSession(data);
    const updatedUser = {
      user_id: data.user_id,
      username: data.username,
      first_name: data.first_name,
      last_name: data.last_name,
      role: data.role,
      is_verified: data.is_verified ?? false,
      face_verified: Boolean(data.face_verified),
      email_verified: Boolean(data.email_verified),
      email_verification_required: Boolean(data.email_verification_required),
    };
    setUser(updatedUser);
    return updatedUser;
  };

  const markEmailVerified = () => {
    setUser((prev) => {
      if (!prev) return null;
      const next = { ...prev, email_verified: true, email_verification_required: false };
      localStorage.setItem('user_data', JSON.stringify(next));
      return next;
    });
  };

  const logout = async () => {
    try {
      const refresh = localStorage.getItem('refresh_token');
      if (refresh) {
        await apiRequest('/auth/logout/', {
          method: 'POST',
          body: JSON.stringify({ refresh }),
        });
      }
    } catch {
      // Best-effort logout
    } finally {
      clearAuthSession();
      setUser(null);
    }
  };

  const refreshDoctorStatus = async () => {
    if (!getAuthToken() || user?.role !== 'doctor') return;
    try {
      const res = await apiRequest('/doctor/profile/');
      if (res.ok) {
        const data = await res.json();
        setUser((prev) => {
          if (!prev) return null;
          const next = { ...prev, is_verified: data.is_verified };
          localStorage.setItem('user_data', JSON.stringify(next));
          return next;
        });
      }
    } catch (e) {
      console.error('Failed to refresh doctor profile', e);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        isDoctor: user?.role === 'doctor',
        isVerifiedDoctor: user?.role === 'doctor' && user?.is_verified,
        isVerifiedStaff: Boolean(user?.is_verified),
        isPatient: user?.role === 'patient',
        isReceptionist: user?.role === 'receptionist',
        isClaimsOfficer: user?.role === 'claims_officer',
        isInsurerReviewer: user?.role === 'insurer_reviewer',
        isAdmin: user?.role === 'admin',
        login,
        loginWithSession,
        markEmailVerified,
        logout,
        refreshDoctorStatus,
        loading,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
};
