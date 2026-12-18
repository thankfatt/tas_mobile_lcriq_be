export const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:5001').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(message, { status, code, body } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.body = body;
  }
}

export async function apiRequest(path, { token, ...options } = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...options.headers,
      },
    });
  } catch {
    throw new ApiError('Không thể tải dữ liệu từ backend.', { code: 'BACKEND_UNAVAILABLE' });
  }

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(body?.error?.message || body?.detail || `Yêu cầu thất bại (${response.status}).`, {
      status: response.status,
      code: body?.error?.code,
      body,
    });
  }
  return body;
}

export function displayApiError(error, dataKind = 'device') {
  if (error?.status === 401) return 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.';
  if (dataKind === 'sessions') return 'Không tải được thông tin phiên đo từ TAS. Các nội dung khác vẫn được giữ riêng.';
  if (error?.code === 'BACKEND_UNAVAILABLE') return 'Không tải được dữ liệu. Hãy kiểm tra dịch vụ backend rồi thử lại.';
  if (['DEVICE_TIMEOUT', 'DEVICE_CONNECTION_ERROR', 'DEVICE_ACCESS_TIMEOUT', 'INVALID_DEVICE_RESPONSE'].includes(error?.code)) {
    return 'Lần đọc dữ liệu thiết bị không thành công. Có thể thử cập nhật lại.';
  }
  return 'Lần đọc dữ liệu dashboard không thành công. Có thể thử cập nhật lại.';
}
