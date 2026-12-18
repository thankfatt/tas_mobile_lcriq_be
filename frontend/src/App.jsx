import { useCallback, useEffect, useState } from 'react';
import Dashboard from './components/Dashboard.jsx';
import Login from './components/Login.jsx';
import { DispatcherView } from './components/Registration.jsx';
import { apiRequest } from './api/client.js';

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('lcr_access_token') || '');
  const [user, setUser] = useState(null);
  const [checkingSession, setCheckingSession] = useState(Boolean(sessionStorage.getItem('lcr_access_token')));
  const [sessionError, setSessionError] = useState('');

  const logout = useCallback(() => {
    sessionStorage.removeItem('lcr_access_token');
    sessionStorage.removeItem('lcr_user');
    setToken('');
    setUser(null);
    setSessionError('');
  }, []);

  const acceptLogin = useCallback(async (result) => {
    const profile = await apiRequest('/api/v1/auth/me', { token: result.access_token });
    sessionStorage.setItem('lcr_access_token', result.access_token);
    sessionStorage.setItem('lcr_user', JSON.stringify(profile));
    setToken(result.access_token);
    setUser(profile);
  }, []);

  useEffect(() => {
    let active = true;
    if (!token) {
      setCheckingSession(false);
      return () => { active = false; };
    }
    apiRequest('/api/v1/auth/me', { token }).then((profile) => {
      if (!active) return;
      sessionStorage.setItem('lcr_user', JSON.stringify(profile));
      setUser(profile);
    }).catch(() => {
      if (!active) return;
      logout();
      setSessionError('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
    }).finally(() => {
      if (active) setCheckingSession(false);
    });
    return () => { active = false; };
  }, [token, logout]);

  if (checkingSession) return <div className="session-loading"><span className="spinner spinner-dark" /> Đang khôi phục phiên làm việc</div>;
  if (!token || !user) return <Login onLogin={acceptLogin} initialMessage={sessionError} />;
  // Dispatchers only book trips; they have no access to device data.
  if (user.role === 'DISPATCHER') return <DispatcherView token={token} user={user} onLogout={logout} />;
  return <Dashboard token={token} user={user} onLogout={logout} />;
}
