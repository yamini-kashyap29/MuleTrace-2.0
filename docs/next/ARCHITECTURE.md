# MuleTrace 2.0 — mandatory shared implementation contract

This is the single source of truth for the **new frontend and gateway**. Existing backend schemas and actual responses take precedence over any example in this document. Inspect `/openapi.json`, `api/routers_infra.py`, `api/routers_trace.py`, `api/scenario_replay.py`, `api/ml_service.py`, `dashboard/src/api.js`, existing tests and `docs/planning/TRACK_C_DEMO.md`. Older planning examples in API_CONTRACT.md are superseded by implemented schemas. No change to core logic is in scope.

## 1. Architecture and ownership

One React/Vite JS app; retain current dependency stack (React, Recharts, Cytoscape). Use CSS variables, CSS modules or scoped CSS, existing graph library; do not introduce new frameworks merely for appearance. Hash routes to work with static hosting: `/#/pay`, `/#/passport/:paymentId`, `/#/bank`, `/#/bank/analytics`, `/#/bank/investigate`, `/#/bank/audit`. Bank login/session is a local demo operator gate, not real online banking. No secret in frontend bundles, URL, storage or devtools payloads.

- A owns `demo_gateway/`, `dashboard/src/mobile/`, `dashboard/src/shared/demoApi.js` and session contract implementation. B owns `dashboard/src/bank/`, shared shell/routing (`App.jsx` or equivalent), shared styles and UI primitives. C owns `dashboard/src/investigation/`. Preserve/reuse legacy components until replacements tested; coordinate any edits to shared files with B. A/B agree on shared exports before coding. C exports `InvestigationPage` and `AuditPage`; A exports `PaymentPage`, `PassportPage`; B exports `BankPage`, `AnalyticsPage` and registers routes. Use consistent named props `{sessionId, selectedPaymentId}` where needed; actual credentials never props.
- A provides thin Python gateway using existing FastAPI/uvicorn stack, imports `mulenet.privacy.sign_message` for signing only. Separate process; core backend stays loopback port 8000. Gateway calls core APIs over loopback. Never import DB mutation/ledger functions into gateway. Gateway may maintain its own local demo session state (in-memory is enough; reset explicit). No new persistent banking schema.
- Development: laptop Vite loopback, `/demo` proxy to gateway. Production demo: build frontend, serve static files from gateway, with customer-only routes accessible over trusted private hotspot/LAN; operator routes/API must be loopback-only and role-gated (not just hidden tabs). Gateway may use separate loopback admin listener and LAN customer listener if easiest; ensure backend :8000 and legacy `/api` proxy are not reachable from phone. No arbitrary upstream URL proxy. Only synthetic data, short-lived random customer pairing session; no actual UPI PIN, OTP or banking data. HTTPS preferred; local HTTP private hotspot only for non-sensitive disposable demo session, with clear warning. PWA install/offline cache and native push are not required. QR uses a configured LAN URL, not localhost; show manual URL fallback. Do not expose privileged APIs through Vite --host or CORS wildcard.

## 2. Shared experience

Simple default language: “Payment received”, “Checking payment”, “Needs review”, “Money reserved at sender”, “Released”. Technical details expandable. Status uses icon + text, not color alone. Keep payment amount, bank names, transaction reference, source of evidence and next action visible. Responsive mobile 360–430px and bank laptop 1280px+, accessible contrast/focus, loading/empty/error states. No giant raw JSON, manual Unix timestamps or raw tokens in default screens. Currency display INR using integer paise / 100 only for display. No duplicate request on double click.

## 3. Gateway interface — NEW proposed contract to implement, not existing endpoints

Prefix `/demo/v1`. A publishes a single JS client to B/C. JSON errors: `{code, message, retryable}`; sanitize secrets and private identifiers. Use allowlisted synthetic personas/recipients only. All session IDs opaque random; customer role only sees its own payment. Operator authorization separate, loopback enforced. Same-origin requests; prevent CSRF on mutations, validate origin/session, bound request sizes/rates and amount; no generic pass-through endpoints. Session TTL and explicit reset. Never return raw bank keys/MAC/analyst bearer, full raw SHAP or unrelated customer info to phone.

| Method/path | Role | Semantics |
|---|---|---|
| POST `/demo/v1/sessions` | operator | Create isolated display session and short-lived pairing code/URL |
| POST `/demo/v1/pair` | customer | Redeem one-time code; issue scoped demo session token/cookie |
| GET `/demo/v1/session` | scoped | Return current role, session ID, available allowed personas |
| GET `/demo/v1/events?after=N` | scoped | Ordered sanitized events (seq > N), cursor; full refresh via state |
| GET `/demo/v1/payments` | scoped | Operator current session feed; customer own payments only |
| POST `/demo/v1/payments` | customer | `{recipient_id, amount_paise, operation_id}`; sign server-side, submit to ingest, store response; idempotent at gateway |
| GET `/demo/v1/payments/{payment_id}` | scoped | Current authoritative display state and Money Passport |
| POST `/demo/v1/payments/{payment_id}/response` | customer | `{operation_id, response: RECOGNIZED or CONCERN}`; gateway-only report, never ledger decision |
| POST `/demo/v1/security-demo` | operator | `{kind: VALID, TAMPER, REPLAY, RETRY, operation_id}`; isolated synthetic signed tests, no arbitrary payload |
| GET `/demo/v1/bank-summary` | operator | Whitelisted core health, overview counts, bank aggregate status; context labels |
| GET `/demo/v1/analytics` | operator | Separate legacy overview and B4 benchmark payloads |
| GET `/demo/v1/explain/{payment_id}` | operator | Resolve token and bank from stored ingestion response; call protected explain; minimize fields |
| GET `/demo/v1/scenarios/{scenario_id}` | operator | Existing scenario status, SCN-04/05/06 only |
| POST `/demo/v1/scenarios/{scenario_id}/reset` | operator | Proxy strict operation ID + expected generation |
| POST `/demo/v1/scenarios/{scenario_id}/step` | operator | Proxy strict operation ID + expected generation/step, mode step, max_events=1 |
| GET `/demo/v1/scenarios/{scenario_id}/trace` | operator | Compute core trace query from verified seed and cutoff event |
| POST `/demo/v1/scenarios/{scenario_id}/evaluate` | operator | Server-derived trace params + operation ID, strict supported evidence indicators |
| POST `/demo/v1/cases/{case_id}/decision` | operator | Strict decision, expected version, reason code, operation ID, context |
| POST `/demo/v1/cases/{case_id}/hold` and `/release` | operator | Resolve bound txn, send strict core body with confirmation; require explicit click |
| GET `/demo/v1/audit` | operator | Core audit filtered by active context/scenario; verify chain |

Only implement listed routes needed for 18 features. No new core routes. For routes dependent on Issue C, A owns gateway surface and C provides tested request mapping in an agreed gateway module under `demo_gateway/investigation/` (no shared-file conflicts). If any operation is unsupported, return explicit unavailable state, not simulated success. Use existing API client for local debugging only; gateway is the shared demo transport. Do not have B/C build duplicate gateway clients.

## 4. Shared state and event schema

All clients poll every 1–2 s, pause when hidden as appropriate, reconcile on reconnect; no WebSocket required. `seq` monotonically increments within gateway session. Dedupe by `(session_id, seq)`; event ID also unique. Store state under scoped session on server, not localStorage as cross-device transport. Payment and scenario IDs must never be conflated.

```json
{
  "schema_version": 1,
  "session_id": "opaque-demo-id",
  "seq": 12,
  "event_id": "uuid",
  "occurred_at": "ISO-8601 UTC",
  "event_type": "PAYMENT_ACCEPTED",
  "payment_id": "opaque-reference-or-null",
  "txn_id": "core-txn-or-null",
  "context": "PRIMARY_SYNTHETIC",
  "scenario_id": null,
  "generation": null,
  "evidence_source": "CORE_RESPONSE",
  "status": "VALIDATED_PENDING_PROCESSING",
  "amount_paise": 1500000,
  "src_bank": "HDFC",
  "dst_bank": "PYTM",
  "message": "Payment received for processing"
}
```

Allowlisted event types: PAYMENT_REQUESTED, PAYMENT_ACCEPTED, PAYMENT_REJECTED, ASSESSMENT_AVAILABLE, ASSESSMENT_UNAVAILABLE, REVIEW_NOTICE, CUSTOMER_RESPONSE, SCENARIO_STEP, TRACE_READY, CASE_UPDATED, LEDGER_CONFIRMED, AUDIT_VERIFIED. Events emitted only after relevant response (PAYMENT_REQUESTED is gateway intent; CUSTOMER_RESPONSE is gateway-only). `evidence_source`: CORE_RESPONSE, TRAINED_MODEL, SCENARIO_FIXTURE, GATEWAY_REPORT, UNAVAILABLE. Scenario ledger response is real synthetic execution (`CORE_RESPONSE`), not proof of trained inference. Keep exact backend status and separate display label. Payment state includes `assessment` (available, assessment_incomplete, risk_score nullable, history_count, feature_coverage, approved_reason_codes, unavailable_reason), `events`, `customer_response` and `context`; phone only receives safe summary and its own payment. Do not show risk score as probability; incomplete is not safe. Idempotency operation IDs UUID; repeated same request returns same outcome, conflicting reuse rejects. Timeout: reconcile before retry, keep same business ID/operation ID, fresh nonce only for signed retry as supported.

## 5. Core route mappings and boundaries

Core routes use `/api` prefix or root; gateway uses root at 127.0.0.1:8000. Verify exact field names from copied source/OpenAPI. `POST /transactions/ingest` signs payload with current timestamp, unique nonce, stable txn/idempotency keys, `src_bank`, `dst_bank`, one valid account reference each, integer `amount_paise`, `currency=INR`, `channel=UPI`, `auth_key_version=k1`, `mac=sign_message(src_bank, TXN_MSG_TYPE, payload_without_mac, 'k1')`. Use actual seeded account IDs (allowlist server side); no arbitrary sender supplied by phone. Ingestion assesses **sender** bank-local history, not necessarily recipient. A normal accepted request is `VALIDATED_PENDING_PROCESSING`, not settled or debited. `assessment.available` can be false or incomplete even when score exists. No fabricated risk threshold or alert; display review notice for unavailable/incomplete evidence as distinct from suspicious risk, use actual reason codes/policy and clearly named presentation-only bands if agreed. A high-risk model result is investigative evidence, not confirmed fraud. Actual trained high-risk case must be validated with prepared seeded history/models; otherwise use explicitly labeled SCN-05 fixture for suspicious alert. Do not claim trained result from fixture. Legacy `/alerts` is a batch queue, not live feed; use gateway events for new submissions.

`GET /accounts/{account_token}/explain?bank_id=...`, `/banks/{bank_code}/status`, `/audit`, `/hub/signals`, trace/case read require authorized roles; mutation needs ANALYST. Audit fields and filters as implemented. Bank status includes accounts_count, transactions_count, status_counts, total_held_paise; no invented customer balances. `/overview` and `/benchmarks` distinct experiments. `funds_intercepted_pct=null` means not measured. No claims of 100% privacy, differential privacy, immutable blockchain or real recovery. Legacy endpoints are synthetic batch data and not all privacy-safe.

## 6. Scenario lifecycle and deterministic acceptance

SCN-04/05/06 live synthetic scenarios only; scenario status GET supplies generation, current_step, seed_txn_id and processed events. Start body `{operation_id,expected_generation,expected_step,mode:'step',max_events:1}`; reset `{operation_id,expected_generation}`. Handle conflict via refresh, never auto-reset; fixed scenario directories per generation, single active demo operator. Event timestamps/order and tokens from actual response (`effective_ts`, `ledger_event_order` etc. as returned). Derive trace token and seed window using existing LiveTrace logic/tests; no arbitrary timestamps typed by presenter. `/trace/{token}?seed_txn_id=...&start_ts=...&start_order=...&as_of_ts=...&as_of_order=...&data_context=SCENARIO_REPLAY&scenario_id=...`. Use returned `trace` and history completeness; no hardcoded totals in live view. Separate mock fallback only if explicitly labeled and selected, never silently fallback.

SCN-06 five events: seed HDFC→PYTM ₹2L settled; PYTM→ICIC ₹1.15L reserved at sender/no destination credit; PYTM→SBIN ₹75k settled; SBIN→PYTM ₹50k settled; PYTM→boundary ₹40k analytical exit. Final retained ₹45k (PYTM ₹20k, SBIN ₹25k), reserved ₹1.15L, exited ₹40k, unknown/discrepancy zero. This hold is scenario-driven, not analyst newly approving the same already-held transaction. SCN-05 seed ₹1.5L, pending outbound ₹1.15L, fixture score .974; evaluate case, show recommendation, authorize supported case-bound hold separately. SCN-04 fixture .89, review legitimate activity with BUSINESS_PEAK or VERIFIED_LEGITIMATE_ACTIVITY; structured override/release, no unsupported account restriction. No appeals endpoint, real lien or account-wide restriction adapter. Use version and operation ID checks for all case mutations; `synthetic_confirmation:true` only after explicit operator confirmation. Read current version after each mutation; distinguish approved, enforcement pending, enforced, failed, released. Audit must match scenario context/generation; unanchored tamper-evident chain, not immutable. See existing `TRACK_C_DEMO.md` and `tests/test_issue3_*` for authoritative specifics.

## 7. Integration gates

1. B merges shell/routing and basic UI primitives; A publishes client/contract and pairing skeleton; C registers route exports. No waiting to finish all screens.
2. A proves actual phone→gateway→core response→bank and phone sync over private hotspot; B displays same reference and correct pending status; use approved seeded account and model availability check.
3. C proves SCN-06 conservation + SCN-05 actual supported hold + SCN-04 override + audit. Do not attach those unrelated scenario events to primary payment passport.
4. All five demo scenarios rehearsed twice, refresh/reconnect and unavailable states verified; no real money or credentials exposed. Record actual output evidence.
5. `git diff <baseline> -- api src scripts tests artifacts configs` must be empty for frozen code/artifacts (new tests live in separate directory); run existing regression suite and frontend build. Failures disclosed, not hidden. Merge PRs into develop only; no direct main changes. Final main promotion requires review.
