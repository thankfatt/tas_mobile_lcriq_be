# LCR.iQ React frontend

Frontend React/Vite độc lập với FastAPI. Giao diện đăng nhập gọi JWT API, sau đó tải dashboard từ `GET /api/v1/dashboard`.

## Chạy local

```powershell
npm install
Copy-Item .env.example .env.local
npm run dev
```

Mở `http://localhost:5173`. Backend phải chạy riêng và có thể đổi địa chỉ API trong `.env.local` bằng `VITE_API_BASE_URL`.

Đăng nhập bằng tài khoản được tạo từ backend. JWT được giữ trong `sessionStorage` và gửi bằng Bearer token. Dashboard chỉ đọc thiết bị khi người dùng đăng nhập hoặc bấm **Cập nhật**. Kế hoạch `preset`/`target_quantity` được lưu vào TAS session qua `PATCH /api/v1/measurements/sessions/{id}` trước capture; thao tác này không gửi lệnh preset hay LCP control.
