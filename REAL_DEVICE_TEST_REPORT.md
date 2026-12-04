# Real Device Test Report

## Attempt status

- Date: 2026-11-17
- Device target supplied by operator: `192.168.1.100:10000`
- LCP nodes supplied by operator: To Node `250`, From Node `254`
- API target supplied by operator: `127.0.0.1:5001`
- Network check in sandbox: failed with no interface/source address. After the authorized network check outside the sandbox, `TcpTestSucceeded=True`, `InterfaceAlias=Ethernet`, `SourceAddress=192.168.1.90`, and route next hop `0.0.0.0`.
- API startup: succeeded on `127.0.0.1:5001`; startup log showed device `192.168.1.100:10000`, nodes `to=250, from=254`.
- `GET /api/device/identity`: HTTP 200; product id `2`, product name `SR1000a1.00.00`; Return Code `0`; CRC valid; `session_closed=true`; zero established device TCP connections after the response.
- `GET /api/device/version`: HTTP 200; firmware `major=1, minor=112`; Return Code `0`; CRC valid; `session_closed=true`; zero established device TCP connections after the response.
- `GET /api/device/security-level`, `/api/device/status`, `/api/delivery/status`, `/api/device/measurements`, and `/api/v1/device/snapshot`: HTTP 409 Conflict. The response bodies were not captured, so the underlying LCP status/error is **UNKNOWN**; no firmware limitation or device fault is inferred.
- The request loop continued through the listed read endpoints after the first unexpected 409 instead of stopping immediately. It issued only GET/read requests, no writes or control commands. The API was then stopped; OS inspection showed zero established connections to the device and zero listeners on local port 5001.
- Control commands sent: none
- Control commands sent: none

## Conclusion

TCP connectivity and two read endpoints were verified on the physical target. The broader read validation is **INCOMPLETE**: subsequent endpoints returned HTTP 409 and the response body was not captured. This result does not establish that the LCR.iQ is faulty or that the firmware is incompatible. No Simulator result is counted as a real-device pass.

Identity and version each used a request-scoped connection that was closed before the HTTP response completed. Session cleanup after the failing reads was confirmed at the end of the run by the OS connection table, but was not measured after each 409 response. Security level, machine status, delivery status, measurements, snapshot, and per-request cleanup on those failures remain unverified. Do not run control routes during follow-up validation.
