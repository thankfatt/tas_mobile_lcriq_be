# Flutter Integration

## Base URL

Inject the FastAPI base URL through app/environment configuration. `http://127.0.0.1:5001` works only when the Flutter client shares the FastAPI host/network namespace. Android emulator/device deployments need an explicitly reachable host address and network/security design; do not assume localhost crosses devices. API routes require JWT Bearer authorization; `/health` and Swagger are public.

## Endpoints

Use versioned read routes for dashboard/device data:

- `GET /api/v1/dashboard`
- `GET /api/v1/device/measurements`
- `GET /api/v1/device/delivery-details`

Login at `POST /api/v1/auth/token`, then send `Authorization: Bearer <access_token>`. Device control requires ADMIN. Transaction/ticket and standalone delivery-status routes have been removed.

## Models and state

Illustrative Dart model for versioned envelopes:

```dart
class ApiMeta {
  final String? dataQuality;
  final bool? sessionClosed;
  const ApiMeta({this.dataQuality, this.sessionClosed});
  factory ApiMeta.fromJson(Map<String, dynamic> j) => ApiMeta(
    dataQuality: j['data_quality'] as String?,
    sessionClosed: j['session_closed'] as bool?,
  );
}

class ApiEnvelope<T> {
  final bool success;
  final T? data;
  final ApiMeta? meta;
  final Map<String, dynamic>? error;
  const ApiEnvelope({required this.success, this.data, this.meta, this.error});
}
```

Bind field-specific `value`, `displayValue`, `unit`, `sourceField`, `status`, and raw properties from each endpoint's JSON. Decimal quantities may be strings to preserve precision; parse with a decimal package if calculations are needed. Keep `null`, `UNKNOWN`, and `UNAVAILABLE` visible; none means zero.

## Request and UI behavior

Use one explicit refresh action and show loading/error states. Set finite connection and response timeouts based on the endpoint's number of sequential device reads. On `meta.data_quality == PARTIAL`, render available fields and indicate incomplete data. For non-2xx responses, parse `error.code` and `error.message`; the error envelope may also include `meta`.

Catch timeout/network exceptions separately from API error envelopes. Do not retry commands or transaction reads automatically. `session_closed` indicates request cleanup, not device health after the response.

Example request:

```dart
final uri = Uri.parse('$baseUrl/api/v1/device/measurements');
final response = await http.get(uri).timeout(const Duration(seconds: 20));
final body = jsonDecode(response.body) as Map<String, dynamic>;
if (response.statusCode < 200 || response.statusCode >= 300) {
  final error = body['error'] as Map<String, dynamic>?;
  throw Exception(error?['message'] ?? 'API request failed');
}
```

This is an integration example, not a Flutter application included in this repository.
