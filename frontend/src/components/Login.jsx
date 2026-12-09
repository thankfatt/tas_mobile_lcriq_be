import { useState } from 'react';
import { apiRequest, displayApiError } from '../api/client.js';
import { Brand, Icon } from './ui.jsx';

export default function Login({ onLogin, initialMessage = '' }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(initialMessage);
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      const result = await apiRequest('/api/v1/auth/token', {
        method: 'POST',
        body: JSON.stringify({ username: username.trim(), password }),
      });
      await onLogin(result);
    } catch (failure) {
      setError(failure.status === 401 ? 'Tên đăng nhập hoặc mật khẩu không đúng.' : displayApiError(failure, 'login'));
    } finally {
      setBusy(false);
    }
  }

  return <main className="login-layout">
    <section className="login-aside">
      <div className="login-aside-top"><Brand /></div>
      <div className="login-copy"><div className="eyebrow"><span className="eyebrow-line" /> OPERATIONS CONSOLE</div>
        <h1>Kiểm soát vận hành<br /><em>trong một tầm nhìn.</em></h1>
        <p>Theo dõi dữ liệu đo và phiên nạp LCR.iQ trong một giao diện tập trung, rõ ràng.</p>
      </div>
      <div className="aside-device" aria-hidden="true"><div className="device-orbit orbit-one" /><div className="device-orbit orbit-two" /><div className="device-glow" /><div className="device-core"><Icon name="waves" size={38} /></div><div className="device-caption">LCR.iQ · FIELD DEVICE</div></div>
      <div className="login-aside-footer"><span>SECURE ACCESS</span><span>JWT AUTHENTICATION</span><span>© LCR.iQ</span></div>
    </section>
    <section className="login-panel"><div className="login-form-wrap">
      <div className="mobile-brand"><Brand compact /></div>
      <div className="form-kicker">CHÀO MỪNG TRỞ LẠI</div><h2>Đăng nhập</h2>
      <p className="form-intro">Nhập tài khoản đã được cấp để tiếp tục vào hệ thống.</p>
      <form onSubmit={submit}>
        <label htmlFor="username">Tên đăng nhập</label>
        <div className="input-wrap"><span className="input-icon">@</span><input id="username" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} placeholder="Ví dụ: operator01" required /></div>
        <label htmlFor="password">Mật khẩu</label>
        <div className="input-wrap"><Icon name="lock" size={18} /><input id="password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Nhập mật khẩu" required /></div>
        {error && <div className="login-error" role="alert"><Icon name="alert" size={17} /><span>{error}</span></div>}
        <button className="primary-button login-button" type="submit" disabled={busy}>{busy ? <><span className="spinner" /> Đang xác thực...</> : <>Đăng nhập <Icon name="arrow" size={18} /></>}</button>
      </form>
      <div className="security-note"><span className="security-shield"><Icon name="lock" size={15} /></span><span>Kết nối được bảo vệ bằng xác thực JWT.<br />Phiên làm việc sẽ tự kết thúc khi bạn đăng xuất.</span></div>
    </div><div className="login-footer">LCR.iQ Integration API <span>·</span> Giao diện vận hành nội bộ</div></section>
  </main>;
}
