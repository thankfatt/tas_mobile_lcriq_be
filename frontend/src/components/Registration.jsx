import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '../api/client.js';
import { Brand, Icon } from './ui.jsx';

export const STATUS_LABELS = {
  REGISTERED: 'Đã đăng ký', IN_PROGRESS: 'Đang thực hiện', COMPLETED: 'Đã hoàn thành',
  CANCELLED: 'Đã hủy', REVIEW_REQUIRED: 'Cần rà soát',
};
export const STEP_LABELS = {
  NONE: 'Chưa nạp preset', PRESET_LOADED: 'Đã nạp preset', STARTED: 'Đang xuất', ENDED: 'Đã kết thúc xuất',
};

const dateFormat = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' });
const formatTime = (value) => (value ? dateFormat.format(new Date(value)) : '—');
const quantityText = (session) => (session.target_quantity === null || session.target_quantity === undefined
  ? '—'
  : `${Number(session.target_quantity).toLocaleString('vi-VN')}${session.target_quantity_unit ? ` ${session.target_quantity_unit}` : ''}`);

/** Drivers and vehicles by id, for showing names instead of ids. */
export function useReferenceData(token) {
  const [drivers, setDrivers] = useState([]);
  const [vehicles, setVehicles] = useState([]);
  const load = useCallback(async () => {
    const [d, v] = await Promise.allSettled([
      apiRequest('/api/v1/drivers?limit=500', { token }),
      apiRequest('/api/v1/vehicles?limit=500', { token }),
    ]);
    if (d.status === 'fulfilled') setDrivers(d.value.items || []);
    if (v.status === 'fulfilled') setVehicles(v.value.items || []);
  }, [token]);
  useEffect(() => { load(); }, [load]);
  const driverName = (id) => { const row = drivers.find((item) => item.id === id); return row ? row.full_name || row.driver_code : `ID ${id}`; };
  const vehiclePlate = (id) => { const row = vehicles.find((item) => item.id === id); return row ? row.license_plate : `ID ${id}`; };
  return { drivers, vehicles, driverName, vehiclePlate };
}

function StepMessage({ message }) {
  if (!message) return null;
  return <p className={`step-message step-message-${message.kind}`} role="status">{message.text}</p>;
}

/** Bay operator buttons: Nạp preset → Start → End → Chốt số → Hoàn tất. */
export function DeliverySteps({ session, token, onChanged, onAuthError }) {
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState(null);
  useEffect(() => { setMessage(null); }, [session.id]);

  const step = session.delivery_step || 'NONE';
  const open = session.status === 'IN_PROGRESS' && session.capture_status === 'NOT_CAPTURED';
  const fromRegistration = session.registered_by !== null && session.registered_by !== undefined;
  const actions = [
    { key: 'load-preset', label: 'Nạp preset', enabled: open && (step === 'NONE' || step === 'PRESET_LOADED') && session.target_quantity != null,
      confirm: `Ghi preset ${quantityText(session)} (Gross) xuống thiết bị?` },
    { key: 'start', label: 'Start', enabled: open && step === 'PRESET_LOADED', confirm: 'Bắt đầu xuất hàng trên thiết bị?' },
    // End also from PRESET_LOADED: if Start ran on the device but was not
    // confirmed in time, the server reads the device first and only sends End
    // when a delivery is really open.
    { key: 'end', label: 'End', enabled: open && (step === 'PRESET_LOADED' || step === 'STARTED'), confirm: 'Kết thúc lần xuất trên thiết bị?' },
    { key: 'capture', label: 'Chốt số', enabled: open && (!fromRegistration || step === 'ENDED') },
    { key: 'complete', label: 'Hoàn tất', enabled: session.status === 'IN_PROGRESS' && session.capture_status === 'CAPTURED' },
    { key: 'sync', label: 'Đồng bộ thiết bị', enabled: open && step !== 'NONE', secondary: true },
  ];

  async function run(action) {
    if (action.confirm && !window.confirm(action.confirm)) return;
    setBusy(action.key);
    setMessage(null);
    try {
      const body = await apiRequest(`/api/v1/measurements/sessions/${session.id}/${action.key}`, { token, method: 'POST' });
      // Device steps return {success, result}; a non-success result (REJECTED,
      // QUEUED, UNKNOWN) is not an HTTP error, so show the device's message.
      const deviceText = body?.device?.label ? `Thiết bị: ${body.device.label}` : '';
      if (body?.result) setMessage({ kind: body.success ? 'ok' : 'warn', text: [body.result.message, deviceText].filter(Boolean).join(' ') });
      else if (action.key === 'sync') setMessage({ kind: 'ok', text: `${body.changed ? 'Đã cập nhật bước theo thiết bị. ' : 'Bước đã khớp với thiết bị. '}${deviceText}` });
      else setMessage({ kind: 'ok', text: `${action.label}: thành công.` });
      await onChanged();
    } catch (error) {
      if (error.status === 401) { onAuthError(); return; }
      setMessage({ kind: 'error', text: error.message || 'Thao tác không thành công.' });
    } finally {
      setBusy('');
    }
  }

  return <div className="step-block">
    <div className="step-bar">
      <span className="step-current">Bước thiết bị: <strong>{STEP_LABELS[step] || step}</strong></span>
      {actions.map((action) => <button key={action.key} type="button" className={`plan-save-button step-button${action.secondary ? ' step-button-secondary' : ''}`}
        disabled={!action.enabled || Boolean(busy)} onClick={() => run(action)}>
        {busy === action.key ? 'Đang gửi…' : action.label}
      </button>)}
    </div>
    <StepMessage message={message} />
  </div>;
}

/** Bookings waiting for a bay operator, with a "Nhận xe" button each. */
export function PendingRegistrations({ sessions, token, onChanged, onAuthError }) {
  const { driverName, vehiclePlate } = useReferenceData(token);
  const [busy, setBusy] = useState(null);
  const [message, setMessage] = useState(null);

  async function accept(session) {
    setBusy(session.id);
    setMessage(null);
    try {
      await apiRequest(`/api/v1/measurements/sessions/${session.id}/accept`, { token, method: 'POST' });
      await onChanged();
    } catch (error) {
      if (error.status === 401) { onAuthError(); return; }
      setMessage({ kind: 'error', text: error.message || 'Không nhận được xe.' });
    } finally {
      setBusy(null);
    }
  }

  return <section className="panel">
    <div className="panel-heading"><div className="panel-icon"><Icon name="list" size={18} /></div><div className="panel-title-group"><h3>Đăng ký chờ nhận xe</h3><p>Do điều độ công ty tạo trước; bấm "Nhận xe" khi xe đã tới giàn.</p></div></div>
    <StepMessage message={message} />
    {!sessions.length ? <p className="registration-empty">Không có đăng ký nào đang chờ.</p> : <table className="registration-table">
      <thead><tr><th>Mã</th><th>Tài xế</th><th>Xe</th><th>Lượng cần lấy</th><th>Đăng ký lúc</th><th /></tr></thead>
      <tbody>{sessions.map((session) => <tr key={session.id}>
        <td>{session.session_code}</td><td>{driverName(session.driver_id)}</td><td>{vehiclePlate(session.vehicle_id)}</td>
        <td>{quantityText(session)}</td><td>{formatTime(session.created_at)}</td>
        <td><button type="button" className="plan-save-button" disabled={busy !== null} onClick={() => accept(session)}>{busy === session.id ? 'Đang nhận…' : 'Nhận xe'}</button></td>
      </tr>)}</tbody>
    </table>}
  </section>;
}

/** Whole page for DISPATCHER accounts: book trips and follow their status. */
export function DispatcherView({ token, user, onLogout }) {
  const { drivers, vehicles, driverName, vehiclePlate } = useReferenceData(token);
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState({ driver_id: '', vehicle_id: '', target_quantity: '', target_quantity_unit: 'litre', preset: '' });
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  const load = useCallback(async () => {
    try {
      const body = await apiRequest('/api/v1/measurements/sessions?limit=200', { token });
      setRows(body.items || []);
    } catch (error) {
      if (error.status === 401) onLogout();
      else setMessage({ kind: 'error', text: error.message });
    }
  }, [token, onLogout]);
  useEffect(() => { load(); }, [load]);

  const update = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }));

  async function submit(event) {
    event.preventDefault();
    setMessage(null);
    const quantity = String(form.target_quantity).trim().replace(',', '.');
    if (!form.driver_id || !form.vehicle_id || !(Number(quantity) > 0)) {
      setMessage({ kind: 'error', text: 'Chọn tài xế, xe và nhập lượng cần lấy lớn hơn 0.' });
      return;
    }
    setSaving(true);
    try {
      const created = await apiRequest('/api/v1/measurements/registrations', {
        token, method: 'POST',
        body: JSON.stringify({
          driver_id: Number(form.driver_id), vehicle_id: Number(form.vehicle_id), target_quantity: quantity,
          target_quantity_unit: form.target_quantity_unit.trim() || null, preset: form.preset.trim() || null,
        }),
      });
      setMessage({ kind: 'ok', text: `Đã đăng ký chuyến ${created.session_code}. Báo tài xế mã này khi tới kho.` });
      setForm((current) => ({ ...current, target_quantity: '', preset: '' }));
      await load();
    } catch (error) {
      if (error.status === 401) { onLogout(); return; }
      setMessage({ kind: 'error', text: error.message });
    } finally {
      setSaving(false);
    }
  }

  async function cancel(session) {
    if (!window.confirm(`Hủy đăng ký ${session.session_code}?`)) return;
    try {
      await apiRequest(`/api/v1/measurements/sessions/${session.id}/cancel`, { token, method: 'POST' });
      await load();
    } catch (error) {
      if (error.status === 401) { onLogout(); return; }
      setMessage({ kind: 'error', text: error.message });
    }
  }

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="sidebar-brand"><Brand /></div>
      <div className="nav-caption">ĐIỀU ĐỘ</div><div className="nav-item nav-active"><Icon name="truck" size={18} /><span>Đăng ký chuyến</span><span className="nav-active-mark" /></div>
      <div className="sidebar-bottom"><div className="sidebar-user"><div className="avatar">{(user.username || 'U').slice(0, 1).toUpperCase()}</div><div className="user-info"><strong>{user.username}</strong><small>{user.role}</small></div><button className="icon-button" onClick={onLogout} aria-label="Đăng xuất" title="Đăng xuất"><Icon name="logout" size={17} /></button></div></div>
    </aside>
    <main className="main-area">
      <div className="content-wrap">
        <section className="page-heading"><div><div className="page-eyebrow">ĐIỀU ĐỘ <span>•</span> ĐĂNG KÝ TRƯỚC</div><h1>Đăng ký chuyến lấy hàng</h1><p>Kho sẽ nạp preset theo lượng đăng ký khi xe tới giàn xuất.</p></div><div className="heading-actions"><button className="refresh-button" onClick={load}><Icon name="refresh" size={17} /><span>Cập nhật</span></button></div></section>
        <section className="panel">
          <form className="session-plan-form" onSubmit={submit}>
            <div className="plan-form-heading"><strong>Chuyến mới</strong><span>Chỉ hiển thị tài xế và xe đang hoạt động.</span></div>
            <label>Tài xế<select value={form.driver_id} onChange={update('driver_id')}><option value="">— Chọn tài xế —</option>{drivers.filter((row) => row.is_active).map((row) => <option key={row.id} value={row.id}>{row.full_name} ({row.driver_code})</option>)}</select></label>
            <label>Xe<select value={form.vehicle_id} onChange={update('vehicle_id')}><option value="">— Chọn xe —</option>{vehicles.filter((row) => row.is_active).map((row) => <option key={row.id} value={row.id}>{row.license_plate}{row.capacity ? ` · ${Number(row.capacity).toLocaleString('vi-VN')} ${row.capacity_unit || ''}` : ''}</option>)}</select></label>
            <label>Lượng cần lấy<input inputMode="decimal" value={form.target_quantity} onChange={update('target_quantity')} placeholder="Ví dụ: 5000" /></label>
            <label>Đơn vị<input maxLength="50" value={form.target_quantity_unit} onChange={update('target_quantity_unit')} /></label>
            <label>Ghi chú preset (tùy chọn)<input maxLength="80" value={form.preset} onChange={update('preset')} placeholder="Ví dụ: Xăng RON95" /></label>
            <StepMessage message={message} />
            <div className="plan-form-actions"><button type="submit" className="plan-save-button" disabled={saving}>{saving ? 'Đang gửi…' : 'Đăng ký chuyến'}</button></div>
          </form>
        </section>
        <section className="panel registration-list">
          <div className="panel-heading"><div className="panel-icon"><Icon name="list" size={18} /></div><div className="panel-title-group"><h3>Các chuyến đã đăng ký</h3><p>Trạng thái được kho cập nhật khi xe vào giàn và xuất hàng.</p></div></div>
          {!rows.length ? <p className="registration-empty">Chưa có đăng ký nào.</p> : <table className="registration-table">
            <thead><tr><th>Mã</th><th>Tài xế</th><th>Xe</th><th>Lượng</th><th>Trạng thái</th><th>Bước tại giàn</th><th /></tr></thead>
            <tbody>{rows.map((row) => <tr key={row.id}>
              <td>{row.session_code}</td><td>{driverName(row.driver_id)}</td><td>{vehiclePlate(row.vehicle_id)}</td><td>{quantityText(row)}</td>
              <td>{STATUS_LABELS[row.status] || row.status}</td><td>{row.status === 'REGISTERED' ? '—' : STEP_LABELS[row.delivery_step] || row.delivery_step}</td>
              <td>{row.status === 'REGISTERED' && <button type="button" className="plan-cancel-button" onClick={() => cancel(row)}>Hủy</button>}</td>
            </tr>)}</tbody>
          </table>}
        </section>
      </div>
    </main>
  </div>;
}
