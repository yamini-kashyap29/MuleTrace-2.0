# Issue #1 — Mobile payment, Money Passport and secure demo gateway

**Owner:** Yamini (`yamini-kashyap29`) · **Branch:** `feat/mobile-payment-experience` · **PR target:** `develop`

## Objective and final output
A real physical phone opens a familiar UPI-style **synthetic** payment screen by scanning a pairing QR displayed on the bank laptop. The phone submits a payment, the original backend authenticates and assesses it, and both screens show the same confirmed outcome and transaction reference. The customer sees an understandable payment lifecycle (Money Passport) and can recognize or report a payment. No actual UPI, bank login, PIN, real SMS or native app.

Read `docs/next/ARCHITECTURE.md` completely before coding. It defines the routes, shared state, security, and frozen backend. Inspect the copied source, not old planning examples. Preserve all existing regression tests. Do not change backend core. Own `demo_gateway/` (except agreed C investigation adapter), `dashboard/src/mobile/`, `dashboard/src/shared/demoApi.js`, new gateway/mobile tests. Coordinate shell routes with B; coordinate scenario route mappings with C.

## Six required features / implementation

### A1 — Functional mobile payment
- Mobile-first screen: demo banner, selected synthetic payer, recipient picker from server allowlist, amount, confirm, progress/result. Show amount and recipient before confirmation; no real UPI address/PIN. Use rupees for display, validated integer paise on wire. Prevent repeated clicks, handle timeouts and retries without duplicate transactions.
- Gateway maps fixed synthetic personas to actual initialized accounts; phone cannot choose arbitrary source bank/account, keys, timestamps or nonce. Validate positive bounded amount and recipient. Generate transaction ID, stable idempotency key, fresh nonce, current Unix seconds; use original `sign_message` for HMAC. POST existing `/transactions/ingest`. Store and publish actual returned `txn_id`, status, source/destination, token references (operator only), assessment, and evidence source. `VALIDATED_PENDING_PROCESSING` means accepted for review, not paid/settled. Do not mutate balances manually.
- ML assessment is sender-bank local; choose a prepared sender with completed history and model artifact for actual inference. No score = “Not enough information yet”; incomplete score is review, not proof of fraud. Verify the actual result before advertising suspicious model demo. If unavailable, demonstrate fixture-backed SCN-05 separately; don't invent high risk or attach another transaction's score.

### A2 — QR pairing
- Bank operator creates short-lived session on loopback; QR encodes configured private LAN/hotspot customer URL and one-time random code. Manual URL fallback. Pairing returns scoped customer session, never privileged credential. Prevent reuse, expired code, unrelated session reads. Operator API loopback-only plus separate authorization. Backend port 8000 loopback only; do not expose raw `/api` or generic proxy to LAN. Only synthetic data; use trusted hotspot, preferably HTTPS. Phone HTTP demo is not a real banking security claim.
- Test on physical phone, not just browser emulator. Provide one-command gateway startup or documented exact commands, including environment inheritance and LAN binding; avoid changing security config or regenerating keys for existing DB.

### A3 — In-app notifications and customer response
- Poll shared session events; alert banner with amount, reference, plain reason and appropriate next step. Separate incomplete evidence from high risk. Show “I recognize this” / “Report a concern” as gateway-only customer response; operator sees same reference. Do not auto-release or auto-freeze. No push/SMS requirement. Do not show any customer other than own session.

### A4 — Money Passport
- Per-payment receipt + timeline: initiated, backend accepted/rejected, assessment, customer response, confirmed subsequent bank action only if it belongs to same payment/context. Show status/amount/recipient/reference, time, evidence source as appropriate. User-friendly labels; technical details optional, no raw token or model internals on phone. If still pending, end timeline at pending. Never show “funds recovered” or a fictional audit receipt.
- Scenario demonstration can have a separate labeled scenario passport if linked to actual scenario seed and context; never merge it with a primary signed payment. No additional standalone history/receipt pages needed beyond payment list and passport.

### A5 — Cross-device synchronization
- Implement gateway session store, event contract and `/demo/v1` client exactly as shared architecture. Both clients poll with sequence cursor every 1–2 seconds, de-duplicate and reconcile after refresh. Publish only confirmed backend outcomes, and separately label user reports. Scope authorization, idempotent operations, reset behavior and consistent response/error shape. A/B test same payment reference and status on both devices. Keep sequence monotonic within session; event store may be in-memory for hackathon, clearly reset on restart.

### A6 — Secure gateway
- Thin FastAPI gateway using existing Python dependencies. Import signing helper only; do not reimplement or alter core ledger, ML or privacy. Forward only allowlisted routes and validated arguments; separate customer/operator access, loopback enforcement for operator. Never log/store/expose signing keys or analyst credential in browser, URL, response, source control or screenshot. Protect mutation origins/CSRF and bound rate/size. Include explicit connection/error states.
- Implement operator security demo route for VALID, TAMPER, REPLAY and RETRY using isolated disposable signed synthetic requests. Tamper after signature, repeat nonce, fresh nonce same business payload for idempotent retry; report actual API code/status, no fake green checks. Retain the same operation ID on ambiguous failure and reconcile. A supplies client methods to B/C; C owns investigation-specific mapping module, agreed upfront.
- Implement bank-summary/analytics/explain and scenario/case/audit allowlisted forwarding per shared contract, with C supplying strict mappings. Do not proxy arbitrary path, arbitrary auth header or arbitrary body from customer. No duplicate backend API service.

## Build sequence
1. Agree shared JS exports and session schema with B/C; build gateway skeleton with role-scoped session and QR; implement mobile screen.
2. Prove phone → gateway → existing ingest response → bank feed and passport; no fake delay or fake response.
3. Add notifications/customer report and security demo; ensure evidence labels.
4. Integrate operator API adapters with B/C, verify actual physical-phone workflow, document startup.

## Acceptance checklist (required in PR)
- [ ] 360px phone view, QR/manual URL works on actual phone on trusted private network; pairing expiry and reuse tested.
- [ ] Normal valid synthetic payment accepted/pending with real backend reference; amount is correct; same reference appears on bank and phone within ~2 polling intervals on local network.
- [ ] Actual available assessment and unavailable/incomplete cases shown distinctly; no fabricated high-risk claim. Fixture-only suspicious example labeled separately.
- [ ] Customer response arrives on bank screen; cannot invoke analyst operation or access another session.
- [ ] Money Passport updates only from matching confirmed events; refresh and duplicate click do not duplicate transaction.
- [ ] Security demo shows real invalid MAC/replay rejection and cached idempotent retry without duplicate payment; no privileged data exposed to phone.
- [ ] Core port and operator routes inaccessible from LAN; no keys in JS, logs, QR, committed files, or API response.
- [ ] Tests cover invalid amount, expired pairing, unauthorized cross-session access, idempotency and error recovery. `npm run build`, gateway tests and existing regression suite run; report actual results and screenshots.

**Out of scope:** real money, QR merchant scanner, real UPI credentials, native app, push/SMS, new ML, banking schema changes, account-wide enforcement, full production authentication. Do only these six features. Do not claim implementation is complete until real API and cross-device acceptance tests pass.
