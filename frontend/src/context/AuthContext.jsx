import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { getCurrentUser, logoutAccount, SESSION_EXPIRED_EVENT } from '../services/api';

const AuthContext = createContext(null);
const AUTH_STORAGE_KEY = 'docusense-auth';

export function AuthProvider({ children }) {
  const [session, setSession] = useState(() => {
    try {
      return JSON.parse(window.localStorage.getItem(AUTH_STORAGE_KEY) || 'null');
    } catch {
      return null;
    }
  });
  const [loading, setLoading] = useState(true);
  const [authNotice, setAuthNotice] = useState('');

  useEffect(() => {
    let active = true;
    if (!session?.access_token) {
      setLoading(false);
      return () => { active = false; };
    }
    getCurrentUser()
      .then((user) => {
        if (active) setSession((current) => current ? { ...current, user } : current);
      })
      .catch(() => {
        if (active) {
          window.localStorage.removeItem(AUTH_STORAGE_KEY);
          setSession(null);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    function handleSessionExpired() {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
      setSession(null);
      setAuthNotice('Your session has expired. Sign in again to continue.');
    }

    window.addEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
  }, []);

  const saveSession = (value) => {
    window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(value));
    setAuthNotice('');
    setSession(value);
  };

  const logout = async () => {
    try {
      await logoutAccount();
    } finally {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
      setSession(null);
    }
  };

  const value = useMemo(() => ({
    session,
    user: session?.user || null,
    isAuthenticated: Boolean(session?.access_token),
    loading,
    authNotice,
    saveSession,
    logout,
  }), [session, loading, authNotice]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
}
