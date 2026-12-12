# MuleTrace 2.0 — Shared Gateway & Frontend Client Contract (`demoApi.js`)

Single shared contract for **Issue #1 (Yamini)**, **Issue #2 (Ganavi)**, and **Issue #3 (Raksha)**.

- **Gateway base path:** `/demo/v1` (served on `http://127.0.0.1:8001` / configured LAN origin on port `8001`).
- **Core backend:** remains loopback-only on `http://127.0.0.1:8000` (never exposed on LAN or `/api` proxy on the gateway).
- **Auth transport:** same-origin `HttpOnly`, `SameSite=Lax` cookies (`mt_demo_operator` on `/demo/v1`, `mt_demo_customer` on `/demo/v1`). No secrets, bank keys, or analyst credentials are stored in JS, `localStorage`, or URLs.
- **CSRF protection:** all mutations require same-origin `Origin` (if present) and `X-Requested-With: MuleTraceDemo` (sent automatically by `demoApi.js`).

---

## 1. Shared JS Client Exports (`dashboard/src/shared/demoApi.js`)

```js
import {
  DEMO_API_BASE,            // "/demo/v1"
  DEFAULT_POLL_INTERVAL_MS, // 1500
  DemoApiError,             // Error({ code, message, status, retryable, retryAfterMs })
  createDemoApiClient,      // ({ baseUrl, actorHint }) => client
  demoApi,                  // default client instance
  createEventPoller,        // single-loop 1.5-2s poller with dedupe + 429 Retry-After backoff
  mergeAndDedupeEvents,     // (existing, incoming) => { events, cursor }
  generateOperationId,      // HTTP/LAN-safe cryptographic UUID v4 (uses crypto.getRandomValues fallback)
  rupeesToPaise,            // exact string -> integer paise converter (null if invalid)
  formatPaiseToInr,         // integer paise -> "₹1,500.00"
} from "../shared/demoApi.js";
```

### Method Signatures

| Method | Role | HTTP Call |
|---|---|---|
| `operatorLogin(operatorToken)` | operator | `POST /demo/v1/operator/login` |
| `operatorLogout()` | operator | `POST /demo/v1/operator/logout` |
| `createSession({ personaId, ttlSeconds, pairTtlSeconds })` | operator | `POST /demo/v1/sessions` |
| `resetSession(sessionId = null)` | operator | `POST /demo/v1/sessions/reset` |
| `pair(code)` | customer | `POST /demo/v1/pair` |
| `getSession(sessionId = null)` | scoped | `GET /demo/v1/session` |
| `getEvents(after = 0, { limit = 100, sessionId = null })` *(or `getEvents({ sessionId, after, limit })`)* | scoped | `GET /demo/v1/events?after=N` |
| `getPayments(sessionId = null)` | scoped | `GET /demo/v1/payments` |
| `submitPayment({ recipientId, amountPaise, operationId })` | customer | `POST /demo/v1/payments` |
| `getPayment(paymentId, { sessionId = null })` | scoped | `GET /demo/v1/payments/{payment_id}` |
| `submitCustomerResponse(paymentId, { response, operationId })` | customer | `POST /demo/v1/payments/{payment_id}/response` |
| `reviewPayment(paymentId, { disposition, note, operationId, sessionId })` | operator | `POST /demo/v1/payments/{payment_id}/review` |
| `bankSummary()` | operator | `GET /demo/v1/bank-summary` |
| `analytics()` | operator | `GET /demo/v1/analytics` |
| `rings()` | operator | `GET /demo/v1/rings` |
| `ringDetail(clusterId)` | operator | `GET /demo/v1/rings/{cluster_id}` |
| `explainPayment(paymentId, { sessionId = null })` | operator | `GET /demo/v1/explain/{payment_id}` |
| `securityDemo({ kind, operationId })` | operator | `POST /demo/v1/security-demo` |
| `getScenarioStatus(scenarioId)` | operator | `GET /demo/v1/scenarios/{scenario_id}` |
| `stepScenario(scenarioId, body)` | operator | `POST /demo/v1/scenarios/{scenario_id}/step` |
| `resetScenario(scenarioId, body)` | operator | `POST /demo/v1/scenarios/{scenario_id}/reset` |
| `getScenarioTrace(scenarioId, { generation })` | operator | `GET /demo/v1/scenarios/{scenario_id}/trace` |
| `evaluateScenario(scenarioId, body)` | operator | `POST /demo/v1/scenarios/{scenario_id}/evaluate` |
| `getCase(caseId, { scenarioId })` | operator | `GET /demo/v1/cases/{case_id}` |
| `decideCase(caseId, body)` | operator | `POST /demo/v1/cases/{case_id}/decision` |
| `holdTransaction(caseId, body)` | operator | `POST /demo/v1/cases/{case_id}/hold` |
| `releaseTransaction(caseId, body)` | operator | `POST /demo/v1/cases/{case_id}/release` |
| `getAudit(params)` | operator | `GET /demo/v1/audit` |

---

## 2. Integrated Application Routes (`dashboard/src/App.jsx`)

Served directly from the single gateway origin (`http://127.0.0.1:8001`):

- **Customer routes** (`dashboard/src/mobile/index.js`, default `MULETRACE_PAIR_ENTRY_PATH="/"`):
  - `/#/pair` -> `PairScreen({ onPaired })`
  - `/#/pay` -> `PaymentPage({ sessionId, initialView, initialPassportId, onOpenPassport })`
  - `/#/passport/:paymentId` -> `PassportPage({ sessionId, selectedPaymentId, onBack, onSelectPayment })`
- **Operator routes** (`dashboard/src/bank/` + `dashboard/src/investigation/`, loopback-only):
  - `/#/bank` -> `BankHome` + `SecurityChecks`
  - `/#/bank/payments` -> `PaymentsPage`
  - `/#/bank/alerts` -> `AlertsPage`
  - `/#/bank/analytics` -> `AnalyticsPage`
  - `/#/bank/investigate` -> `InvestigationPage`
  - `/#/bank/audit` -> `AuditPage`

---

## 3. Response Schemas

### Error Response (all `/demo/v1/*` errors)
```json
{
  "code": "ERR_PAIR_CODE_EXPIRED",
  "message": "Pairing code has expired; generate a new QR code on the laptop.",
  "retryable": false
}
```
HTTP `429` responses include a `Retry-After` header in seconds.

### Session Response (`GET /demo/v1/session`)
```json
{
  "role": "operator",
  "session_id": "sess_...",
  "expires_at": "2026-12-12T00:00:00Z",
  "active_persona": { "id": "payer_hdfc_scored", "display_name": "Meera Kapoor · HDFC (Scored History)", "bank": "HDFC", "kind": "personal" },
  "personas": [...],
  "recipients": [...],
  "event_cursor": 4,
  "payment_count": 1,
  "synthetic_demo_only": true
}
```

### Pairing Creation (`POST /demo/v1/sessions`) & Redemption (`POST /demo/v1/pair`)
- `POST /demo/v1/sessions` returns `{ session_id, persona_id, created_at, expires_at, pairing_code, pair_expires_at, gateway_mode, physical_phone_supported, lan_origin, lan_pairing_url, local_pairing_url, pairing_url, pairing_qr_svg, transport_security, private_network_warning }`.
  - In `local_only` mode (`127.0.0.1`), `pairing_url` and `local_pairing_url` use `http://127.0.0.1:<port>/#/pair?code=...`, `lan_origin`/`lan_pairing_url`/`pairing_qr_svg` are `null`, and `physical_phone_supported` is `false`.
  - In `private_lan` mode (`0.0.0.0`), `lan_pairing_url` / `pairing_url` / `pairing_qr_svg` encode `http://<LAN_IP>:<port>/#/pair?code=...` for physical phone scanning while `local_pairing_url` provides a reachable `http://127.0.0.1:<port>/#/pair?code=...` simulator link.
  - `pairing_qr_svg`: inline `<svg ...>` generated locally by `qrcode` (in `private_lan` mode).
- `POST /demo/v1/pair` sets `HttpOnly` `mt_demo_customer` cookie and returns `{ paired: true, role: "customer", session_id, persona_id, expires_at, active_persona, personas, recipients }`.

### Assessment Response (embedded in Payment & Passport)
```json
{
  "available": true,
  "assessment_incomplete": true,
  "risk_score": 0.1423,
  "risk_score_type": "uncalibrated_xgboost_predict_proba",
  "history_count": 3,
  "feature_coverage": 0.92,
  "approved_reason_codes": [{ "code": "...", "label": "...", "direction": "..." }],
  "unavailable_reason": null,
  "recommended_level": "PENDING_REVIEW"
}
```
When `available === false`, `risk_score` is `null` and `unavailable_reason` explains why (e.g. `"insufficient_completed_history"`). Never display unavailable as zero risk.

### Payment Response (`POST /demo/v1/payments`, `GET /demo/v1/payments`, `GET /demo/v1/payments/{id}`)
```json
{
  "payment_id": "pay_...",
  "txn_id": "PAY_...",
  "status": "VALIDATED_PENDING_PROCESSING",
  "status_label": "Payment received — pending review",
  "amount_paise": 150000,
  "currency": "INR",
  "src_bank": "HDFC",
  "dst_bank": "PYTM",
  "sender_name": "Meera Kapoor · HDFC (Scored History)",
  "recipient_id": "rcpt_pytm_merchant",
  "recipient_name": "Kiran Fresh Mart · PYTM",
  "context": "PRIMARY_SYNTHETIC",
  "created_at": "2026-12-12T00:00:00Z",
  "occurred_at": "2026-12-12T00:00:00Z",
  "ts": 1765480000,
  "evidence_source": "TRAINED_MODEL",
  "assessment": { ... },
  "customer_response": null,
  "review_notice": { "required": true, "severity": "INFO", "evidence_source": "TRAINED_MODEL", "reason": "PARTIAL_LOCAL_EVIDENCE", "message": "..." },
  "error_code": null,
  "error_message": null
}
```
`role === "operator"` additionally includes `src_account_token`, `dst_account_token`, `audit_event_id`, `model_provenance`. Customer responses redact tokens and SHAP internals. `GET /demo/v1/payments/{id}` includes `"events": [...]` filtered to `ev.payment_id === payment_id`.

### Event Response & Cursor (`GET /demo/v1/events?after=N`)
```json
{
  "session_id": "sess_...",
  "events": [
    {
      "schema_version": 1,
      "session_id": "sess_...",
      "seq": 1,
      "event_id": "uuid",
      "occurred_at": "2026-12-12T00:00:00Z",
      "event_type": "PAYMENT_ACCEPTED",
      "payment_id": "pay_...",
      "txn_id": "PAY_...",
      "context": "PRIMARY_SYNTHETIC",
      "scenario_id": null,
      "generation": null,
      "evidence_source": "CORE_RESPONSE",
      "status": "VALIDATED_PENDING_PROCESSING",
      "amount_paise": 150000,
      "src_bank": "HDFC",
      "dst_bank": "PYTM",
      "message": "Payment received for processing (VALIDATED_PENDING_PROCESSING)."
    }
  ],
  "after": 0,
  "cursor": 1,
  "has_more": false
}
```

### Bank Summary (`GET /demo/v1/bank-summary`, operator-only)
```json
{
  "context": "PRIMARY_SYNTHETIC",
  "core_ready": true,
  "core_error": null,
  "banks": {
    "HDFC": { "bank_code": "HDFC", "available": true, "accounts_count": 3750, "transactions_count": 2000, "status_counts": { "HISTORICAL_SEED": 2000 }, "total_held_paise": 0, "synthetic_prototype": true }
  },
  "unavailable_banks": [],
  "fetched_at": "2026-12-12T00:00:00Z"
}
```

### Analytics (`GET /demo/v1/analytics`, operator-only)
```json
{
  "historical_overview": { "available": true, "data": { ... }, "error": null },
  "b4_benchmark": { "available": true, "data": { ... }, "error": null },
  "note": "Historical overview (15,000-account batch) and B4 chronological benchmark are separate offline synthetic experiments and are distinct from live session counts."
}
```

### Explain Payment (`GET /demo/v1/explain/{payment_id}`, operator-only)
```json
{
  "session_id": "sess_...",
  "payment_id": "pay_...",
  "txn_id": "PAY_...",
  "bank_id": "HDFC",
  "available": true,
  "assessment_incomplete": true,
  "risk_score": 0.14,
  "risk_score_type": "uncalibrated_xgboost_predict_proba",
  "history_count": 3,
  "feature_coverage": 0.92,
  "approved_reason_codes": [...],
  "unavailable_reason": null,
  "shap_available": true,
  "shap_unavailable_reason": null,
  "shap": { ... },
  "model_provenance": { ... }
}
```

### Security Demonstration (`POST /demo/v1/security-demo`, operator-only)
```json
{
  "kind": "RETRY",
  "operation_id": "uuid",
  "txn_id": "SECDEMO_...",
  "executed_at": "2026-12-12T00:00:00Z",
  "http_status": 200,
  "final_http_status": 200,
  "outcome": "IDEMPOTENT_RETRY_MATCHED",
  "code": "IDEMPOTENT_REPLAY",
  "message": "...",
  "duplicate_created": false,
  "steps": [
    { "step": "Initial signed request", "http_status": 200, "accepted": true, "backend_status": "VALIDATED_PENDING_PROCESSING", "idempotent_replay": false, "code": "ACCEPTED", "message": "..." }
  ],
  "idempotent_replay": false,
  "security_note": "Bank HMAC-SHA256 authenticates sender identity and message integrity; it does not encrypt transaction data."
}
```

---

## 4. Investigation Integration (Issue #3 / Raksha)

All 10 investigation routes (`/demo/v1/scenarios/*`, `/demo/v1/cases/*`, `/demo/v1/audit`) are registered on `demo_gateway/app.py`, backed by `demo_gateway/investigation/mappers.py` and `demo_gateway/investigation/service.py`. Every investigation endpoint enforces loopback-only operator auth, server-side analyst Bearer injection, Origin/CSRF validation, generation/step/version/UUID checks, and strict separation between `PRIMARY_SYNTHETIC` mobile payments and `SCENARIO_REPLAY` data.
