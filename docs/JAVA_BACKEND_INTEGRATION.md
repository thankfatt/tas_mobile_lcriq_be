# Java Backend Integration

## Base URL and transport

Configure the Python service base URL per environment, e.g. `http://127.0.0.1:5001` when Java and FastAPI share a host. `127.0.0.1` on a different machine refers to that machine itself. Use authenticated private networking/reverse proxy for cross-host deployments; the API currently has no built-in authentication.

Device reads are synchronous HTTP requests. A device request obtains one session and closes it before returning. Set HTTP connect/read timeouts above the configured device timeouts plus the expected number of sequential LCP exchanges. Do not automatically retry control commands or transaction reads with unknown buffer effects.

## Common reads

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | API process/runtime status; not proof of device connectivity |
| GET | `/api/v1/device/snapshot` | Composite dashboard read |
| GET | `/api/v1/device/status` | Status and flags |
| GET | `/api/v1/device/security` | Security fields 19/73/275 |
| GET | `/api/v1/device/measurements` | Supported measurement fields |
| GET | `/api/v1/device/delivery-details` | Documented delivery details |
| GET | `/api/v1/transactions/oldest` | At most one oldest transaction; disabled by default |

Other legacy and control routes are listed in `API_INVENTORY.md`. Only call control/ACK routes when specifically approved by the application workflow.

## Response handling

Versioned read response example (illustrative shape, values not device data):

```json
{"success":true,"data":{"gross_quantity":{"value":"123.45","displayValue":"123.45 litre","status":"OK","sourceField":2}},"meta":{"data_quality":"PARTIAL","session_closed":true,"warnings":[]}}
```

Error example:

```json
{"success":false,"error":{"code":"DEVICE_TIMEOUT","message":"Device response timed out"},"meta":{"data_quality":"ERROR","session_closed":true}}
```

Handle `null`, `UNKNOWN`, `UNAVAILABLE`, and `PARTIAL` as distinct states; do not coerce missing measurements to zero. Legacy endpoints retain different envelopes. Transaction oldest reads return UNKNOWN semantics for RC 125; the protocol meaning and buffer side effect are unresolved.

## DTO sketch

```java
public record ApiError(String code, String message) {}
public record ApiMeta(String data_quality, Boolean session_closed) {}
public record ApiEnvelope<T>(Boolean success, T data, ApiMeta meta, ApiError error) {}
public record MeasurementValue(String value, String displayValue, Integer sourceField,
                               String unit, String status) {}
```

Decimal quantities are serialized as strings to avoid precision loss. Keep raw integer/hex fields as supplied by the API rather than parsing them into floating point.

## Java HTTP client sketch (Java 11+)

```java
var client = java.net.http.HttpClient.newBuilder()
    .connectTimeout(java.time.Duration.ofSeconds(3)).build();
var request = java.net.http.HttpRequest.newBuilder(
    java.net.URI.create(baseUrl + "/api/v1/device/snapshot"))
    .timeout(java.time.Duration.ofSeconds(20)).GET().build();
var response = client.send(request, java.net.http.HttpResponse.BodyHandlers.ofString());
if (response.statusCode() / 100 != 2) {
    // Parse the shared error envelope; surface code/message to caller.
}
```

Use the application's existing JSON mapper for DTO binding. Protect the API at the deployment boundary before exposing it beyond localhost.
