# Issue #3 — Visual investigation and fund protection

**Owner:** Raksha (`Rakshadevaraju08`) · **Branch:** `feat/visual-investigation` · **PR target:** `develop`

## Objective and final output
Replace the technical Live Trace form with an understandable, animated bank-to-bank journey and simple fund summary. Operator selects a live synthetic scenario, steps through real backend events, investigates, reviews a recommendation and performs a supported authorized hold/release. Show legitimate customer protection and audit evidence. Core trace, policy and ledger unchanged.

Read `docs/next/ARCHITECTURE.md`, actual `api/routers_trace.py`, `api/scenario_replay.py`, `dashboard/src/components/LiveTrace.jsx`, `docs/planning/TRACK_C_DEMO.md`, `tests/test_issue3_*`. Current implemented schemas override early planning documents. Own `dashboard/src/investigation/`, new UI tests and agreed `demo_gateway/investigation/` mappings. A owns gateway/client/session, B owns shell/router. Export `InvestigationPage`, `AuditPage`. Use same CSS design; retain current graph dependency. No duplicate API client or backend logic.

## Six required features

### C1 — Animated chronological fund trace
- Default operator selects “Follow the money” (SCN-06), “Review suspicious transfer” (SCN-05), “Legitimate merchant” (SCN-04). These are live synthetic ledger scenarios, not production payments. Mock fallback optional and explicitly labeled; never default to mock after error. Scenario ID, generation, cursor, and event data come from actual status endpoint. Use Next step / Run to end (sequential bounded steps) / Reset with confirmation; refresh status after conflicts. Request UUID, expected generation and expected step exactly as existing schema. No frontend cursor pretending backend mutation happened. Use status endpoint to restore actual state after refresh.
- Derive seed token, transaction ID, start/end timestamp and order from backend events using existing LiveTrace logic and tests. For SCN-06, after settled seed exists, query trace at the correct current cutoff; animate only returned events. Never use full final fixture for earlier live cursor. Show direction, amount, event number and status, hold stays at sender. Graph should fit screen, distinguish cycle and boundary; simple timeline, click event for explanation. Technical inputs hidden under optional details; no arbitrary timestamps.
- Integrate actual trace API through A's gateway. A/C agree server-side mapping. A pending arbitrary payment cannot be traced as settled seed; show explicit limitation and use separate labeled scenario. Risk propagation evidence only if backend supplies it; no invented graph inference.

### C2 — Fund location and conservation
- Use returned trace data, not hardcoded UI totals. Present original amount, retained in accounts, reserved at sender, exited trace boundary, unknown, discrepancy. Display money in INR from integer paise. Show accounted vs original and completeness; nonzero discrepancy/unknown must not be hidden. Clearly label “reserved” not “recovered”; analytical exit not verified cash withdrawal. Show destination credit zero for hold when confirmed. Show split/cycle no double count. SCN-06 final acceptance: ₹2L = ₹45k retained + ₹1.15L reserved + ₹40k exit + ₹0 unknown, discrepancy ₹0. Retained PYTM ₹20k/SBIN ₹25k. Do not hardcode these expected values into live presentation.

### C3 — Cases and recommendations
- SCN-05: run 2 steps using scenario API (settled seed ₹1.5L; pending outbound ₹1.15L). Fixture risk .974; clearly label, not trained inference. Use trace-based evaluation endpoint with server-derived seed/window and operation UUID; show actual recommendation and workflow state, evidence completeness, reason and next step. Evaluation does not enforce. List case status and exact context; current version from backend. No account-wide restriction or lien claims. Distinguish “Recommended”, “Awaiting analyst”, “Approved”, “Enforcement unavailable/pending”, “Hold confirmed”, “Released”. Read case response before each action. No extra case database, use existing protected routes.

### C4 — Authorized hold and release
- Use existing `POST /interventions/{case_id}/decision`, `POST /transactions/{txn_id}/hold` and `/release` through gateway. Explicit operator confirmation, strict UUID operation ID, expected_version, structured reason, matching case/txn/context/scenario, bounded ttl_sec for hold, synthetic_confirmation:true only after consent. No direct ledger SQL. Only case-bound outgoing transaction of target sender and eligible workflow. If unavailable, show actual failure rather than claiming applied. Approve recommendation is not proof of enforcement; read returned ledger state. For SCN-05 demonstrate eligible hold with sender reserve and receiver not credited; release via case-bound txn release with allowed reason when supported. SCN-06's already-held event is scenario-driven, not a newly authorized hold of the same txn. Do not simulate real lien or arbitrary settlement.

### C5 — Legitimate customer protection
- SCN-04: run four live synthetic events; fixture risk .89, show pending restriction recommendation, then operator verifies legitimate activity. Use structured `BUSINESS_PEAK` or `VERIFIED_LEGITIMATE_ACTIVITY` and supported override/release flow. Display confirmed outcome and no unsupported account-wide enforcement. Customer reports from A are supporting gateway-only evidence, not automatic override or a core appeal. No build of nonexistent `/appeals`, customer PII upload, or actual account restriction. Clear distinction between recommendation and ledger action.

### C6 — Audit history and integrity
- Read actual `/audit` with verify_chain=true, correct data context/scenario, filters and pagination. Show plain action/time/actor role and safe tokenized reference; expandable technical info. Display verified, failed or unavailable state with checked count/first invalid sequence if returned. Chain is unanchored tamper-evident, not immutable/blockchain. Never show primary audit beside unrelated scenario trace; reset generation refreshes context. If user is auditor, no mutation controls. A publishes matching events for session; only update Money Passport when payment ID and context match; scenario outcome in separate labeled view.

## Build sequence
1. Agree page exports and gateway adapter mappings, test actual core API from existing UI/tests. Implement scenario cards and status/reset/step first.
2. Implement trace/timeline and conservation using backend output; confirm SCN-06 exact values, no double count and no receiver credit for hold.
3. Implement case evaluation, decisions, supported hold/release and SCN-04 legitimate review; connect audit. Test error/version handling.
4. Integrate B route links and A session events, simplify default UI; rehearse demo twice on actual backend. No animation that suggests money moved without backend evidence.

## Acceptance checklist (required in PR)
- [ ] Actual live synthetic SCN-06 step sequence, correct cutoff after each step, final ₹2L conservation values and no premature credit; no prefilled full fixture in live mode.
- [ ] SCN-05 fixture label and pending recommendation; analyst authorization followed by supported case-bound hold confirmed by backend, no fake account-wide lien. Release only if supported and correctly bound.
- [ ] SCN-04 legitimate review/override with reason, no false account restriction; customer response alone cannot enforce/release.
- [ ] Scenario conflicts, reset confirmation, unavailable trace and stale case version graceful; idempotent operation IDs, no duplicate financial effect.
- [ ] Audit correct context, actual verification and pagination; show failure/unavailable accurately.
- [ ] No secrets or raw customer PII; no fabricated metrics/risk score; no unrelated primary payment attached to scenario.
- [ ] Build, new UI/adapter tests and existing regression tests run; attach screenshots and actual core results, report limitations.

**Out of scope:** new tracing algorithms, new propagation algorithms, account-wide freeze/lien, appeal backend, real asset recovery, independent replay engine, mock-as-live, changes to core. Deliver only six features.
