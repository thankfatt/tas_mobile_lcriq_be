import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { apiRequest, displayApiError } from '../api/client.js';
import { Brand, Icon } from './ui.jsx';
import { DeliverySteps, PendingRegistrations, STEP_LABELS } from './Registration.jsx';

const numberFormat = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 3 });
const dateFormat = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'medium', timeStyle: 'short' });

function displayValue(value) {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'number' || (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value)))) {
    return numberFormat.format(Number(value));
  }
  if (typeof value === 'boolean') return value ? 'Có' : 'Không';
  return String(value);
}

function formatTime(value) {
  if (!value) return 'Thời gian không có trong dữ liệu';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Thời gian không có trong dữ liệu' : dateFormat.format(date);
}

function sortNewest(items) {
  return [...items].sort((left, right) => new Date(right.started_at || right.created_at || 0) - new Date(left.started_at || left.created_at || 0));
}

function stateLabel(value) {
  return ({
    REGISTERED: 'Đã đăng ký', IN_PROGRESS: 'Đang thực hiện', COMPLETED: 'Đã hoàn thành', CANCELLED: 'Đã hủy', REVIEW_REQUIRED: 'Cần rà soát',
    NOT_CAPTURED: 'Chưa chụp', CAPTURING: 'Đang chụp', CAPTURED: 'Đã chụp', FAILED: 'Thất bại',
  })[value] || value || 'Chưa có dữ liệu';
}

function metricStatus(metric, stale, readFailed) {
  if (stale) return 'Dữ liệu cũ';
  if (readFailed) return 'Lỗi đọc dữ liệu';
  if (!metric || metric.value === null || metric.value === undefined || metric.value === '') {
    return metric?.status === 'UNAVAILABLE' ? 'Không khả dụng' : 'Chưa có dữ liệu';
  }
  if (metric.status === 'ERROR') return 'Lỗi đọc dữ liệu';
  if (metric.status === 'UNAVAILABLE') return 'Không khả dụng';
  return metric.status === 'OK' ? 'Đã đọc' : metric.status || 'Chưa xác định';
}

function MetricCard({ metric, data, stale, readFailed }) {
  const unavailable = !data || data.value === null || data.value === undefined || data.value === '' || data.status === 'ERROR';
  const state = metricStatus(data, stale, readFailed);
  return <article className={`metric-card ${stale ? 'metric-stale' : ''}`}>
    <div className={`metric-icon ${metric.color}`}><Icon name={metric.icon} size={20} /></div>
    <div className="metric-label">{metric.label}</div><div className="metric-vietnamese">{metric.vietnamese}</div>
    <div className="metric-value">{unavailable ? '—' : displayValue(data.value)}{!unavailable && data.unit ? <small className="metric-unit"> {data.unit}</small> : null}</div>
    <div className={`metric-foot ${state === 'Lỗi đọc dữ liệu' ? 'metric-error-text' : stale ? 'metric-stale-text' : ''}`}>
      <span className={`metric-status ${!unavailable && !stale ? 'status-ok' : ''}`} />
      <span>{state}</span>
      {!data?.unit && <span className="unit-note">· Đơn vị chưa được API xác nhận</span>}
    </div>
  </article>;
}

function MeasurementContext({ status, preset, product, role }) {
  const stateLabels = {
    RUN_STATE: 'Đang vận hành', STOP_STATE: 'Đã dừng', IDLE_END_DELIVERY_STATE: 'Chờ giao hàng',
    AUXILIARY_STATE: 'Chế độ phụ trợ', SHIFT_STATE: 'Chế độ ca', CALIBRATE_STATE: 'Đang hiệu chuẩn',
    WAIT_FOR_NO_FLOW_STATE: 'Đang chờ dòng chảy dừng',
  };
  const unitLabels = { litre: 'lít', gallon: 'gallon', 'cubic meter': 'm³', pound: 'lb', kilogram: 'kg', barrel: 'barrel', OTHER: null };
  const presetValue = preset?.value === null || preset?.value === undefined ? null : `${displayValue(preset.value)}${unitLabels[preset.unit] ? ` ${unitLabels[preset.unit]}` : ''}`;
  const grossValue = preset?.gross_value === null || preset?.gross_value === undefined ? null : `${displayValue(preset.gross_value)}${unitLabels[preset.unit] ? ` ${unitLabels[preset.unit]}` : ''}`;
  const netValue = preset?.net_value === null || preset?.net_value === undefined ? null : `${displayValue(preset.net_value)}${unitLabels[preset.unit] ? ` ${unitLabels[preset.unit]}` : ''}`;
  const presetDetail = presetValue ? `${presetValue}${preset?.type ? ` · ${preset.type === 'GROSS' ? 'Gross' : 'Net'}` : ''}` : [grossValue && `Gross: ${grossValue}`, netValue && `Net: ${netValue}`].filter(Boolean).join(' · ') || 'Chưa có preset trong dữ liệu';
  const productNumber = product?.product_number;
  const productType = product?.product_type;
  const productTypeStatus = productType?.status;
  const productTypeValue = productTypeStatus === 'OK'
    ? productType.value
    : productTypeStatus === 'UNKNOWN' ? 'Unknown Product Type' : 'Chưa xác định loại nguyên liệu';
  return <div className="measurement-context-grid">
    <article className="context-card"><span>Trạng thái</span><strong>{stateLabels[status] || 'Chưa xác định'}</strong></article>
    <article className="context-card"><span>Preset hiện tại</span><strong>{presetDetail}</strong>{preset?.unit && !unitLabels[preset.unit] && <small>Đơn vị thể tích thiết bị chưa có ánh xạ hiển thị.</small>}{!preset?.type && grossValue && netValue && <small>Thiết bị chưa xác định Gross hay Net đang được áp dụng.</small>}</article>
    <article className="context-card"><span>Nguyên liệu hiện tại</span><strong>{productTypeValue}</strong>{productNumber?.value !== null && productNumber?.value !== undefined && <small>Product Number: {displayValue(productNumber.value)}</small>}{role === 'ADMIN' && <details className="product-type-details"><summary>Advanced Details</summary><small>Product Type Code: {productType?.rawValue ?? 'Chưa có trong response'} · {productTypeStatus || 'Chưa có dữ liệu'}</small></details>}</article>
  </div>;
}

function InfoRow({ label, value, note }) {
  return <div className="detail-row info-row"><span>{label}{note && <small>{note}</small>}</span><strong>{value === null || value === undefined || value === '' ? 'Không có trong dữ liệu API' : value}</strong></div>;
}

function DeviceInformation({ payload, loading }) {
  const identity = payload?.data?.device?.identity || {};
  const firmware = payload?.data?.device?.firmware || {};
  const firmwareVersion = firmware.display || (firmware.major !== undefined && firmware.minor !== undefined ? `${firmware.major}.${firmware.minor}` : null);
  return <section className="panel device-info-panel">
    <PanelHeading icon="server" title="Thông tin thiết bị" subtitle="Định danh và phiên bản từ API hiện có" />
    {loading && !payload ? <LoadingRows /> : <div className="detail-list device-info-list">
      <InfoRow label="Product ID" value={identity.product_id} />
      <InfoRow label="Product Name" value={identity.product_name} />
      <InfoRow label="Firmware Version" value={firmwareVersion} />
    </div>}
  </section>;
}

function PanelHeading({ icon, title, subtitle, action }) {
  return <div className="panel-heading"><div className="panel-icon"><Icon name={icon} size={18} /></div><div className="panel-title-group"><h3>{title}</h3>{subtitle && <p>{subtitle}</p>}</div>{action}</div>;
}

function LoadingRows() {
  return <div className="loading-rows"><span /><span /><span /></div>;
}

function DeliveryOverview({ payload }) {
  const delivery = payload?.data?.delivery?.delivery_status;
  const flags = [
    ['flow_active', 'Flow Active'], ['delivery_active', 'Delivery Active'], ['beginning', 'Beginning'],
    ['queued', 'Queued'], ['ticket_pending', 'Ticket Pending'], ['transaction_saved', 'Transaction Saved'],
  ];
  return <section className="panel delivery-overview-panel">
    <PanelHeading icon="box" title="Tổng quan giao hàng" subtitle="Các cờ do thiết bị trả về" />
    {!delivery ? <EmptyState icon="box" title="Chưa có dữ liệu giao hàng" description="Thông tin sẽ xuất hiện sau lần đọc thiết bị thành công." /> : <>
      <div className="delivery-indicators">{flags.map(([key, label]) => {
        const value = delivery[key];
        return <div className="delivery-indicator" key={key}><span>{label}</span><strong className={value === true ? 'flag-on' : value === false ? 'flag-off' : 'flag-unknown'}>{value === true ? 'Có' : value === false ? 'Không' : 'Chưa có dữ liệu'}</strong></div>;
      })}</div>
    </>}
  </section>;
}

function EmptyState({ icon = 'box', title, description }) {
  return <div className="empty-state"><div className="empty-state-icon"><Icon name={icon} size={21} /></div><strong>{title}</strong><span>{description}</span></div>;
}

function SessionPanel({ active, loading, error, user, onUpdatePlan, token, onChanged, onAuthError }) {
  const [editing, setEditing] = useState(false);
  const [presetDraft, setPresetDraft] = useState('');
  const [targetDraft, setTargetDraft] = useState('');
  const [unitDraft, setUnitDraft] = useState('');
  const [planError, setPlanError] = useState('');
  const [savingPlan, setSavingPlan] = useState(false);
  useEffect(() => {
    setPresetDraft(active?.session?.preset || '');
    setTargetDraft(active?.session?.target_quantity ?? '');
    setUnitDraft(active?.session?.target_quantity_unit || '');
    setEditing(false);
    setPlanError('');
  }, [active?.session?.id, active?.session?.preset, active?.session?.target_quantity, active?.session?.target_quantity_unit]);

  if (loading && !active) return <section className="panel session-panel"><PanelHeading icon="truck" title="Phiên nạp đang hoạt động" subtitle="Dữ liệu TAS theo quyền tài khoản" /><LoadingRows /></section>;
  if (error) return <section className="panel session-panel"><PanelHeading icon="truck" title="Phiên nạp đang hoạt động" subtitle="Dữ liệu TAS theo quyền tài khoản" /><EmptyState icon="alert" title="Không tải được phiên TAS" description={error} /></section>;
  if (!active) return <section className="panel session-panel"><PanelHeading icon="truck" title="Phiên nạp đang hoạt động" subtitle="Được xác định từ trạng thái MeasurementSession của TAS" /><EmptyState icon="truck" title="Không có phiên đang thực hiện" description="Không tìm thấy phiên có trạng thái IN_PROGRESS trong dữ liệu bạn được phép xem." /></section>;

  const { session, driver, vehicle, device, operator, snapshot } = active;
  const code = session.session_code || `#${session.id}`;
  const actualGross = snapshot?.gross_quantity;
  const actualNet = snapshot?.net_quantity;
  const quantityUnit = snapshot?.quantity_unit;
  const actualValues = snapshot ? [
    actualGross !== null && actualGross !== undefined ? `Gross ${displayValue(actualGross)}${quantityUnit ? ` ${quantityUnit}` : ''}` : null,
    actualNet !== null && actualNet !== undefined ? `Net ${displayValue(actualNet)}${quantityUnit ? ` ${quantityUnit}` : ''}` : null,
  ].filter(Boolean).join(' · ') || 'Snapshot không có quantity' : session.capture_status === 'FAILED' ? 'Lần chụp snapshot thất bại' : 'Chưa có snapshot';
  const operatorName = operator?.full_name || operator?.username || (session.operator_id === user.id ? user.username : `ID ${session.operator_id}`);
  // Plan is frozen once the preset has been written to the device.
  const planIsEditable = session.status === 'IN_PROGRESS' && session.capture_status === 'NOT_CAPTURED' && (session.delivery_step || 'NONE') === 'NONE';

  async function savePlan(event) {
    event.preventDefault();
    setPlanError('');
    const normalizedTarget = String(targetDraft).trim().replace(',', '.');
    if (normalizedTarget && (!Number.isFinite(Number(normalizedTarget)) || Number(normalizedTarget) < 0)) {
      setPlanError('Số lượng mục tiêu phải là số không âm.');
      return;
    }
    setSavingPlan(true);
    try {
      await onUpdatePlan(session.id, {
        preset: presetDraft.trim() || null,
        target_quantity: normalizedTarget ? normalizedTarget : null,
        target_quantity_unit: unitDraft.trim() || null,
      });
      setEditing(false);
    } catch (failure) {
      setPlanError(failure.message || 'Không lưu được kế hoạch session.');
    } finally {
      setSavingPlan(false);
    }
  }

  return <section className="panel session-panel">
    <PanelHeading icon="truck" title="Phiên nạp đang hoạt động" subtitle="Trạng thái phiên TAS, tách biệt với cờ giao hàng của thiết bị" action={<div className="session-panel-actions"><span className="session-state-pill">{stateLabel(session.status)}</span>{planIsEditable && <button className="plan-edit-button" onClick={() => { setEditing((value) => !value); setPlanError(''); }}>{editing ? 'Đóng' : 'Sửa kế hoạch'}</button>}</div>} />
    <div className="session-code-row"><div><span>Mã phiên</span><strong>{code}</strong></div><div><span>Bắt đầu</span><strong>{formatTime(session.started_at || session.created_at)}</strong></div></div>
    <div className="session-fields">
      <SessionField icon="user" label="Người vận hành" value={operatorName} />
      <SessionField icon="user" label="Tài xế" value={driver?.full_name || driver?.driver_code || `ID ${session.driver_id}`} />
      <SessionField icon="truck" label="Phương tiện" value={vehicle?.license_plate || vehicle?.tanker_code || `ID ${session.vehicle_id}`} />
      <SessionField icon="box" label="Preset" value={session.preset || 'Chưa cấu hình'} muted={!session.preset} />
      <SessionField icon="activity" label="Số lượng mục tiêu" value={session.target_quantity === null || session.target_quantity === undefined ? 'Chưa cấu hình' : `${displayValue(session.target_quantity)}${session.target_quantity_unit ? ` ${session.target_quantity_unit}` : ''}`} muted={session.target_quantity === null || session.target_quantity === undefined} />
      <SessionField icon="droplet" label="Số lượng thực tế" value={actualValues} muted={!snapshot} />
      <SessionField icon="activity" label="Bước thiết bị" value={STEP_LABELS[session.delivery_step] || 'Chưa nạp preset'} />
    </div>
    {editing && <form className="session-plan-form" onSubmit={savePlan}>
      <div className="plan-form-heading"><strong>Kế hoạch TAS</strong><span>Lưu vào session, không gửi lệnh điều khiển tới thiết bị.</span></div>
      <label>Preset<input maxLength="80" value={presetDraft} onChange={(event) => setPresetDraft(event.target.value)} placeholder="Nhập preset đã được thống nhất" /></label>
      <label>Số lượng mục tiêu<input inputMode="decimal" value={targetDraft} onChange={(event) => setTargetDraft(event.target.value)} placeholder="Nhập số lượng mục tiêu" /></label>
      <label>Đơn vị (nếu đã xác định)<input maxLength="50" value={unitDraft} onChange={(event) => setUnitDraft(event.target.value)} placeholder="Ví dụ: đơn vị đã được xác nhận" /></label>
      {planError && <p className="plan-form-error" role="alert">{planError}</p>}
      <div className="plan-form-actions"><button type="button" className="plan-cancel-button" onClick={() => setEditing(false)}>Hủy</button><button type="submit" className="plan-save-button" disabled={savingPlan}>{savingPlan ? 'Đang lưu…' : 'Lưu kế hoạch'}</button></div>
    </form>}
    {user.role !== 'DISPATCHER' && <DeliverySteps session={session} token={token} onChanged={onChanged} onAuthError={onAuthError} />}
    <div className="session-bottom"><span>Capture: <strong>{stateLabel(session.capture_status)}</strong></span><span>{snapshot?.captured_at ? `Snapshot ${formatTime(snapshot.captured_at)}` : 'Chưa có thời gian snapshot'}</span></div>
    {device && <div className="session-device-note">Thiết bị TAS gắn với phiên: {device.device_name || device.device_code || `ID ${session.device_id}`}.</div>}
  </section>;
}

function SessionField({ icon, label, value, muted = false }) {
  return <div className="session-field"><span className="session-field-icon"><Icon name={icon} size={15} /></span><div><span className="session-field-label">{label}</span><strong className={muted ? 'muted-value' : ''}>{value}</strong></div></div>;
}

function RecentActivity({ transaction, loading, error }) {
  const timestamp = transaction?.finish_time || transaction?.start_time;
  return <section className="panel activity-panel">
    <PanelHeading icon="list" title="Transaction gần đây nhất" subtitle="Thông tin lần giao hàng gần nhất do thiết bị trả về" />
    {error ? <EmptyState icon="alert" title="Không tải được dữ liệu" description={error} /> : loading && !transaction ? <LoadingRows /> : !transaction ? <EmptyState icon="calendar" title="Chưa có transaction" description="Thiết bị chưa cung cấp thông tin lần giao hàng gần nhất." /> : <div className="transaction-summary">
      <div className="transaction-summary-top"><div><span>Số transaction</span><strong>{displayValue(transaction.sale_number)}</strong></div><time>{formatTime(timestamp)}</time></div>
      <div className="transaction-summary-values">
        <InfoRow label="Sản phẩm" value={transaction.product_number} />
        <InfoRow label="Bắt đầu" value={transaction.start_time || 'Không có trong dữ liệu API'} />
        <InfoRow label="Kết thúc" value={transaction.finish_time || 'Không có trong dữ liệu API'} />
        <InfoRow label="Số lượng tổng" value={transaction.gross_quantity === null || transaction.gross_quantity === undefined ? null : displayValue(transaction.gross_quantity)} />
        <InfoRow label="Số lượng thực" value={transaction.net_quantity === null || transaction.net_quantity === undefined ? null : displayValue(transaction.net_quantity)} />
      </div>
    </div>}
  </section>;
}

function AlertsPanel({ alerts, loading, errors }) {
  const errorMessage = errors.device || errors.sessions;
  return <section className="panel alerts-panel">
    <PanelHeading icon="alert" title="Cảnh báo" subtitle="Chỉ hiển thị lỗi hoặc trạng thái được API xác nhận" />
    {errorMessage && <div className="alert-row alert-error"><span className="alert-row-icon"><Icon name="alert" size={16} /></span><div><strong>{errors.device ? 'Lần đọc dữ liệu thiết bị thất bại' : 'Lỗi tải dữ liệu TAS'}</strong><span>{errorMessage}</span><time>{formatTime(errors.at)}</time></div></div>}
    {alerts.map((alert) => <div className={`alert-row ${alert.kind || ''}`} key={alert.id}><span className="alert-row-icon"><Icon name={alert.icon || 'alert'} size={16} /></span><div><strong>{alert.title}</strong><span>{alert.description}</span>{alert.at && <time>{formatTime(alert.at)}</time>}</div></div>)}
    {!errorMessage && !alerts.length && <EmptyState icon="check" title="Không có cảnh báo đã xác minh" description={loading ? 'Đang kiểm tra dữ liệu mới nhất.' : 'Không có cảnh báo từ các trạng thái và phản hồi hiện có.'} />}
  </section>;
}

function DateTime() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return <div className="current-datetime"><div className="datetime-icon"><Icon name="calendar" size={17} /></div><div><strong>{new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }).format(now)}</strong><span>{new Intl.DateTimeFormat('vi-VN', { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' }).format(now)}</span></div></div>;
}

function elapsedMinutes(checkIn, checkOut) {
  if (!checkIn) return null;
  const start = new Date(checkIn);
  const end = checkOut ? new Date(checkOut) : new Date();
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return null;
  return Math.max(0, Math.floor((end - start) / 60000));
}

function durationLabel(minutes) {
  if (minutes === null || minutes === undefined) return 'Không xác định';
  if (minutes < 60) return `${minutes} phút`;
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  return `${hours} giờ${remainder ? ` ${remainder} phút` : ''}`;
}

function DriverYard({ token, onLogout }) {
  const [activeTab, setActiveTab] = useState('status');
  const [statusRows, setStatusRows] = useState([]);
  const [historyRows, setHistoryRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [now, setNow] = useState(() => Date.now());

  const reload = useCallback(async () => {
    setLoading(true);
    setError('');
    const [statusResult, historyResult] = await Promise.allSettled([
      apiRequest('/api/v1/rfid/drivers/status', { token }),
      apiRequest('/api/v1/rfid/drivers/history?skip=0&limit=500', { token }),
    ]);
    const authFailure = [statusResult, historyResult].find((result) =>
      result.status === 'rejected' && result.reason?.status === 401);
    if (authFailure) {
      onLogout();
      return;
    }
    if (statusResult.status === 'fulfilled') setStatusRows(statusResult.value.items || []);
    if (historyResult.status === 'fulfilled') setHistoryRows(historyResult.value.items || []);
    if (statusResult.status === 'rejected' || historyResult.status === 'rejected') {
      setError(displayApiError(
        statusResult.status === 'rejected' ? statusResult.reason : historyResult.reason,
        'sessions',
      ));
    }
    setLoading(false);
  }, [token, onLogout]);

  useEffect(() => {
    reload();
    const refreshTimer = window.setInterval(reload, 15000);
    const clockTimer = window.setInterval(() => setNow(Date.now()), 30000);
    return () => {
      window.clearInterval(refreshTimer);
      window.clearInterval(clockTimer);
    };
  }, [reload]);

  return <div className="content-wrap driver-yard-content">
    <section className="page-heading"><div><div className="page-eyebrow">DRIVER ACCESS <span>•</span> RFID</div><h1>Quản lí tài xế ra vào kho xăng</h1><p>Theo dõi trạng thái trong kho và lịch sử quét thẻ EPC.</p></div><div className="heading-actions"><button className="refresh-button" onClick={reload} disabled={loading}><Icon name="refresh" size={17} /><span>{loading ? 'Đang cập nhật' : 'Cập nhật'}</span></button></div></section>
    <div className="driver-yard-tabs" role="tablist">
      <button className={activeTab === 'status' ? 'active' : ''} onClick={() => setActiveTab('status')} role="tab">Status</button>
      <button className={activeTab === 'history' ? 'active' : ''} onClick={() => setActiveTab('history')} role="tab">History</button>
    </div>
    {error && <div className="data-alert" role="alert"><span className="data-alert-icon"><Icon name="alert" size={18} /></span><div><strong>Không tải được dữ liệu tài xế</strong><p>{error}</p></div><button onClick={reload}>Thử lại</button></div>}
    {activeTab === 'status' ? <section className="panel driver-yard-panel">
      <PanelHeading icon="truck" title="Tài xế đang trong kho" subtitle={`Cập nhật theo RFID · ${formatTime(new Date(now).toISOString())}`} />
      {loading && !statusRows.length ? <LoadingRows /> : !statusRows.length ? <EmptyState icon="truck" title="Kho hiện không có tài xế" description="Chưa có thẻ EPC nào được ghi nhận vào kho." /> : <div className="driver-table-wrap"><table className="driver-yard-table"><thead><tr><th>Tài xế</th><th>Mã tài xế</th><th>Thẻ EPC</th><th>Giờ vào</th><th>Thời gian trong kho</th></tr></thead><tbody>{statusRows.map((row) => {
        const history = row.history;
        const driver = row.driver;
        const minutes = elapsedMinutes(history.check_in_time);
        return <tr key={history.id}><td><strong>{driver?.full_name || 'Không rõ tài xế'}</strong><span>{driver?.company_name || '—'}</span></td><td>{driver?.driver_code || history.driver_id}</td><td className="epc-cell">{history.rfid_epc || '—'}</td><td>{formatTime(history.check_in_time)}</td><td><span className="yard-duration">{durationLabel(minutes)}</span></td></tr>;
      })}</tbody></table></div>}
    </section> : <section className="panel driver-yard-panel">
      <PanelHeading icon="list" title="Lịch sử ra vào kho" subtitle="Dữ liệu đã lưu trong bảng driver_history" />
      {loading && !historyRows.length ? <LoadingRows /> : !historyRows.length ? <EmptyState icon="calendar" title="Chưa có lịch sử" description="Chưa có lượt quét tài xế nào được lưu." /> : <div className="driver-table-wrap"><table className="driver-yard-table"><thead><tr><th>Tài xế</th><th>Thẻ EPC</th><th>Thời gian vào</th><th>Thời gian ra</th><th>Thời gian ở kho</th><th>Trạng thái</th></tr></thead><tbody>{historyRows.map((row) => {
        const history = row.history;
        const driver = row.driver;
        const minutes = history.duration_minutes ?? elapsedMinutes(history.check_in_time, history.check_out_time);
        return <tr key={history.id}><td><strong>{driver?.full_name || 'Không rõ tài xế'}</strong><span>{driver?.driver_code || history.driver_id}</span></td><td className="epc-cell">{history.rfid_epc || '—'}</td><td>{formatTime(history.check_in_time)}</td><td>{history.check_out_time ? formatTime(history.check_out_time) : 'Đang trong kho'}</td><td>{history.status === 'IN' ? durationLabel(minutes) : durationLabel(minutes)}</td><td><span className={`yard-status ${history.status === 'IN' ? 'is-in' : 'is-out'}`}>{history.status === 'IN' ? 'Đang trong kho' : 'Đã ra kho'}</span></td></tr>;
      })}</tbody></table></div>}
    </section>}
  </div>;
}

export default function Dashboard({ token, user, onLogout }) {
  const [payload, setPayload] = useState(null);
  const [activeView, setActiveView] = useState('overview');
  const [dashboardStale, setDashboardStale] = useState(false);
  const [deviceError, setDeviceError] = useState('');
  const [sessionsError, setSessionsError] = useState('');
  const [attemptedAt, setAttemptedAt] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [active, setActive] = useState(null);
  const [loading, setLoading] = useState(true);
  const payloadRef = useRef(null);
  const sessionsRef = useRef([]);
  const initialLoadStarted = useRef(false);

  const updateSessionPlan = useCallback(async (sessionId, plan) => {
    try {
      const updated = await apiRequest(`/api/v1/measurements/sessions/${sessionId}`, {
        token,
        method: 'PATCH',
        body: JSON.stringify(plan),
      });
      setActive((current) => current ? { ...current, session: updated } : current);
      setSessions((current) => current.map((row) => row.id === sessionId ? updated : row));
      sessionsRef.current = sessionsRef.current.map((row) => row.id === sessionId ? updated : row);
      return updated;
    } catch (error) {
      if (error.status === 401) onLogout();
      throw new Error(displayApiError(error, 'sessions'));
    }
  }, [token, onLogout]);

  const reload = useCallback(async () => {
    setLoading(true);
    const attempted = new Date().toISOString();
    setAttemptedAt(attempted);
    const [deviceResult, sessionsResult] = await Promise.allSettled([
      apiRequest('/api/v1/dashboard', { token }),
      apiRequest('/api/v1/measurements/sessions?skip=0&limit=500', { token }),
    ]);
    const authError = [deviceResult, sessionsResult].find((result) => result.status === 'rejected' && result.reason?.status === 401);
    if (authError) { onLogout(); return; }

    if (deviceResult.status === 'fulfilled') {
      payloadRef.current = deviceResult.value;
      setPayload(deviceResult.value);
      setDashboardStale(false);
      setDeviceError('');
    } else {
      setDeviceError(displayApiError(deviceResult.reason, 'device'));
      setDashboardStale(Boolean(payloadRef.current));
    }

    let visibleSessions = sessionsRef.current;
    if (sessionsResult.status === 'fulfilled') {
      const rows = sessionsResult.value.items || [];
      // The API already limits rows by role (OPERATOR: own sessions + pending bookings).
      visibleSessions = sortNewest(rows);
      sessionsRef.current = visibleSessions;
      setSessions(visibleSessions);
      setSessionsError('');
    } else {
      setSessionsError(displayApiError(sessionsResult.reason, 'sessions'));
    }

    const inProgress = visibleSessions.filter((row) => row.status === 'IN_PROGRESS' && (user.role === 'ADMIN' || row.operator_id === user.id));
    const current = inProgress[0] || null;
    let activeSnapshot = null;
    if (current?.capture_status === 'CAPTURED') {
      try {
        activeSnapshot = await apiRequest(`/api/v1/measurements/sessions/${current.id}/snapshot`, { token });
      } catch (error) {
        if (error.status === 401) { onLogout(); return; }
      }
    }

    if (current) {
      const lookups = await Promise.allSettled([
        apiRequest(`/api/v1/drivers/${current.driver_id}`, { token }),
        apiRequest(`/api/v1/vehicles/${current.vehicle_id}`, { token }),
        apiRequest(`/api/v1/devices/${current.device_id}`, { token }),
        user.role === 'ADMIN' ? apiRequest(`/api/v1/users/${current.operator_id}`, { token }) : Promise.resolve(user),
      ]);
      if (lookups.some((result) => result.status === 'rejected' && result.reason?.status === 401)) { onLogout(); return; }
      setActive({
        session: current,
        driver: lookups[0].status === 'fulfilled' ? lookups[0].value : null,
        vehicle: lookups[1].status === 'fulfilled' ? lookups[1].value : null,
        device: lookups[2].status === 'fulfilled' ? lookups[2].value : null,
        operator: lookups[3].status === 'fulfilled' ? lookups[3].value : null,
        snapshot: activeSnapshot,
      });
    } else {
      setActive(null);
    }

    setLoading(false);
  }, [token, user, onLogout]);

  useEffect(() => {
    if (initialLoadStarted.current) return;
    initialLoadStarted.current = true;
    reload();
  }, [reload]);

  const data = payload?.data || {};
  const measurements = data.measurements || {};
  const stale = dashboardStale || data.status?.stale === true;
  const cards = [
    { key: 'gross_quantity', label: 'Gross Volume', vietnamese: 'Sản lượng tổng', icon: 'droplet', color: 'metric-blue' },
    { key: 'net_quantity', label: 'Net Volume', vietnamese: 'Sản lượng thực', icon: 'activity', color: 'metric-green' },
    { key: 'flow_rate', label: 'Flow Rate', vietnamese: 'Lưu lượng', icon: 'waves', color: 'metric-orange' },
    { key: 'temperature', label: 'Temperature', vietnamese: 'Nhiệt độ', icon: 'thermometer', color: 'metric-purple' },
  ];

  const alerts = useMemo(() => {
    const result = [];
    const warnings = payload?.meta?.warnings || [];
    warnings.forEach((warning, index) => result.push({ id: `warning-${index}`, title: 'Cảnh báo dữ liệu', description: warning?.message || String(warning), at: payload?.meta?.timestamp, kind: 'alert-warning' }));
    sessions.filter((row) => row.capture_status === 'FAILED').forEach((row) => result.push({ id: `capture-failed-${row.id}`, title: 'Lần chụp snapshot thất bại', description: `Session ${row.session_code || `#${row.id}`} cần được xử lý theo quy trình TAS.`, at: row.updated_at, kind: 'alert-error' }));
    sessions.filter((row) => row.status === 'REVIEW_REQUIRED').forEach((row) => result.push({ id: `review-${row.id}`, title: 'Phiên cần được rà soát', description: `Session ${row.session_code || `#${row.id}`} đang ở trạng thái REVIEW_REQUIRED.`, at: row.updated_at, kind: 'alert-warning' }));
    if (data.delivery?.delivery_status?.ticket_pending === true) result.push({ id: 'ticket-pending', title: 'Thiết bị báo ticket đang chờ', description: 'Cờ Ticket Pending được trả về trong delivery status.', at: payload?.meta?.timestamp, kind: 'alert-warning' });
    return result;
  }, [payload, sessions, data.delivery]);

  const lastUpdated = payload?.meta?.timestamp ? formatTime(payload.meta.timestamp) : null;
  const warningText = deviceError || sessionsError;
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="sidebar-brand"><Brand /></div>
      <div className="nav-caption">WORKSPACE</div>
      <button className={`nav-item ${activeView === 'overview' ? 'nav-active' : ''}`} onClick={() => setActiveView('overview')}><Icon name="grid" size={18} /><span>Tổng quan</span>{activeView === 'overview' && <span className="nav-active-mark" />}</button>
      {user.role === 'ADMIN' && <button className={`nav-item ${activeView === 'drivers' ? 'nav-active' : ''}`} onClick={() => setActiveView('drivers')}><Icon name="truck" size={18} /><span>Tài xế ra/vào kho</span>{activeView === 'drivers' && <span className="nav-active-mark" />}</button>}
      <div className="sidebar-device-card"><div className="side-card-top">THIẾT BỊ</div><strong>LCR.iQ Controller</strong></div>
      <div className="sidebar-bottom"><div className="sidebar-user"><div className="avatar">{(user.username || 'U').slice(0, 1).toUpperCase()}</div><div className="user-info"><strong>{user.username}</strong><small>{user.role}</small></div><button className="icon-button" onClick={onLogout} aria-label="Đăng xuất" title="Đăng xuất"><Icon name="logout" size={17} /></button></div><div className="sidebar-version">LCR.iQ · LOCAL CONSOLE <span>v1.0</span></div></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><div className="breadcrumb"><span>Workspace</span><span className="crumb-separator">/</span><strong>Tổng quan</strong></div><div className="topbar-right"><div className="top-user"><div className="avatar avatar-small">{(user.username || 'U').slice(0, 1).toUpperCase()}</div><span>{user.username}</span></div><span className="role-chip">{user.role}</span><button className="top-logout" onClick={onLogout} title="Đăng xuất"><Icon name="logout" size={17} /></button></div></header>
      {activeView === 'drivers' ? <DriverYard token={token} onLogout={onLogout} /> : <div className="content-wrap dashboard-content">
        <section className="page-heading"><div><div className="page-eyebrow">DEVICE OPERATIONS <span>•</span> DASHBOARD</div><h1>Tổng quan vận hành</h1><p>Đo lường, giao hàng và các phiên TAS trong phạm vi tài khoản.</p></div><div className="heading-actions"><DateTime /><button className="refresh-button" onClick={reload} disabled={loading}><Icon name="refresh" size={17} /><span>{loading ? 'Đang cập nhật' : 'Cập nhật'}</span></button></div></section>
        {warningText && <div className="data-alert" role="alert"><span className="data-alert-icon"><Icon name="alert" size={18} /></span><div><strong>{deviceError ? 'Không tải được dữ liệu thiết bị' : 'Không tải được dữ liệu phiên TAS'}</strong><p>{warningText}</p></div><button onClick={reload} disabled={loading}>Thử lại</button></div>}
        <section className="dashboard-section"><SectionTitle title="Measurement Summary" subtitle="Giá trị đọc từ LCR.iQ · Không tự gán đơn vị chưa được xác minh" timestamp={lastUpdated} stale={stale} />
          <div className="metric-grid">{cards.map((metric) => <MetricCard key={metric.key} metric={metric} data={measurements[metric.key]} stale={stale} readFailed={!payload && Boolean(deviceError)} />)}</div>
          <MeasurementContext status={data.status?.operational_state} preset={measurements.preset} product={measurements.current_product} role={user.role} />
        </section>
        <section className="dashboard-section"><SectionTitle title="Device Information" subtitle="Thông tin định danh và firmware có trong response" />
          <div className="primary-grid"><DeviceInformation payload={payload} loading={loading} /><DeliveryOverview payload={payload} /></div>
        </section>
        <section className="dashboard-section"><SectionTitle title="Operational Overview" subtitle="TAS session tách biệt với trạng thái delivery trên thiết bị" />
          <PendingRegistrations sessions={sessions.filter((row) => row.status === 'REGISTERED')} token={token} onChanged={reload} onAuthError={onLogout} />
          <div className="primary-grid"><SessionPanel active={active} loading={loading} error={sessionsError} user={user} onUpdatePlan={updateSessionPlan} token={token} onChanged={reload} onAuthError={onLogout} /><RecentActivity transaction={data.delivery?.latest_transaction} loading={loading} error={deviceError} /></div>
        </section>
        <section className="dashboard-section alerts-section"><SectionTitle title="Alerts" subtitle="Lỗi đọc dữ liệu và trạng thái nghiệp vụ đã xác minh" />
          <AlertsPanel alerts={alerts} loading={loading} errors={{ device: deviceError, sessions: sessionsError, at: attemptedAt }} />
        </section>
        <footer className="page-footer"><span>Dữ liệu theo quyền <strong>{user.role}</strong>; không có log audit ngoài các session hiện có.</span><span>{lastUpdated ? `Đọc thành công lúc ${lastUpdated}` : attemptedAt ? `Lần thử đọc ${formatTime(attemptedAt)}` : 'Chưa có thời điểm đọc'}</span></footer>
      </div>}
    </main>
  </div>;
}

function SectionTitle({ title, subtitle, timestamp, stale }) {
  return <div className="section-title"><div><h2>{title}</h2><p>{subtitle}</p></div><div className="section-meta">{stale && <span className="stale-tag">DỮ LIỆU CŨ</span>}{timestamp && <span>{timestamp}</span>}</div></div>;
}
