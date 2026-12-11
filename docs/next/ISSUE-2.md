# Issue #2 — Bank command centre and fraud intelligence

**Owner:** Ganavi (`Ganavim2007`) · **Branch:** `feat/bank-command-centre` · **PR target:** `develop`

## Objective and final output
Rebuild the existing dense technical dashboard into a clean banking operations workspace that a nontechnical person understands. Show actual mobile-origin payment, synchronized alert and plain-language evidence; let investigator open the relevant trace/case view. Default screen is operational, technical charts optional. No changes to model or core backend.

Read `docs/next/ARCHITECTURE.md`; use A's gateway/client and shared state, C's investigation pages. Own `dashboard/src/bank/`, shell/router, shared visual primitives/styles. Coordinate `App.jsx` and CSS; A owns mobile/client, C owns investigation. Keep React/Vite/Recharts/Cytoscape, no unnecessary dependency migration. Preserve original legacy components until replacement verified.

## Six required features

### B1 — User-friendly bank dashboard
- Consistent MuleTrace branding; sidebar Home / Payments & Alerts / Investigate / Audit / Analytics. Top bar: synthetic demo indicator, connection status, current session, QR pairing via A. Desktop layout readable on 1280px, responsive. Provide Simple View by default; technical evidence in disclosure panels. No giant JSON, raw IDs or manual credentials in the main view. Use icons + text and meaningful color; loading/empty/unavailable/error states.
- Main screen: actual session payments, needs-review notices, bank aggregate status and active case navigation. Use clear labels separating lifetime/batch stats from this demo session. Don't show unsupported claims (real funds saved, 100% accuracy). Use existing four banks HDFC, ICIC, PYTM, SBIN with bank code filters; aggregate counts from `/banks/{bank_code}/status` via gateway, not fake online bank status or invented balances. Preserve overview numbers as legacy analytical artifacts, not live counts.

### B2 — Live transaction feed
- Read A's `/demo/v1/events` and payments via shared client. Render reference, sender/destination bank, amount, time, exact status mapped to plain text, current evidence source. One row per payment, updated rather than appended on every poll. Scope data to operator's active session. Scenario events in separate labeled view; no cross-context merges. Click opens selected assessment, and links to trace only if compatible settled seed/context exists. For pending primary payments, say trace unavailable rather than fabricate a settled trail.
- Refresh/reconnect reconciles, polling every 1–2 seconds, no separate fake feed. Avoid displaying historical `/alerts` as live fraud alerts.

### B3 — Suspicious-payment alerts
- Consume A's shared review/assessment events; show alert severity and plain-language explanation only based on actual score/approved reason/policy. Distinguish “Needs more evidence” from “Suspicious activity”; do not call every pending payment fraudulent. Distinct evidence labels: trained model, scenario fixture, unavailable, batch. Customer response notification should show recognized/concern, not proof of fraud or authorized release. Link alert to exact payment/case reference. Show no duplicate alerts on refresh.
- For demo SCN-05 fixture-backed signal, show explicitly “Scenario risk evidence”; use C's scenario view/session, do not misattribute to arbitrary mobile transaction. No simulated alert pretending to be API response.

### B4 — Actual ML assessment and understandable SHAP
- Show `assessment.available`, `assessment_incomplete`, `risk_score`, `history_count`, `feature_coverage`, `approved_reason_codes`, `unavailable_reason` and local/graph/propagated evidence availability as returned. Use `/accounts/{account_token}/explain?bank_id=...` via authorized gateway; resolve sender bank/token from actual response, never raw ID typed by user. Explain local score is uncalibrated ranking, not probability. Keep SHAP detailed values operator-only if available; use approved reason codes and mapped wording (e.g. RAPID_FORWARDING → money moved onward unusually quickly). Do not invent contribution values, reasons, or show unavailable as zero. Clearly mark incomplete evidence even when a score exists. Core model unchanged; no training or threshold adjustments in frontend.
- Use actual prepared sender in seeded data with enough completed history and local model. If inference unavailable, present honest unavailable state and separate fixture demo. Note that original batch case notes are not TreeSHAP.

### B5 — Security verification panel
- Add clear operator “Security checks” section. A owns actual demo route; B implements four buttons: valid, tampered, replay, idempotent retry. Display returned HTTP status/error code, reason and outcome; no client-synthesized rejection or check-by-check claim where API provides only aggregate acceptance. Valid signed ingest accepted/pending, invalid MAC/replay rejected, fresh-nonce idempotent retry returns cached outcome. Explain tokenized account reference and no double processing; do not reveal raw signing material, nonce contents or confidential account history. Do not equate HMAC with encryption. Security test records clearly labeled as demo tests and not customer transfers.

### B6 — Technical analytics
- Reuse existing Overview/Rings/Alerts components where useful under Analytics. Legacy `/overview` (15,000 account batch experiment; actual numbers from response) and new `/benchmarks` (separate chronological experiment) on separate cards with provenance, date if available, sample sizes and metrics. Keep preprocessing counts, PR-AUC, R@1%FPR, P@5%, F1, federated training loss/rounds and ring metrics accessible but not dominant. Explain “repaired” negative amounts separately from removed records; show raw vs cleaned actual counts. Model metrics not accuracy unless actually accuracy. Zero raw records exchanged is a reported experimental counter, not proof of full privacy; DP noise zero is not DP protection. Actual completed rounds only if present; null interception = not measured. Don't hardcode benchmark values or claim hybrid best. Legacy rings may remain a secondary analytics feature, not another new investigation graph.

## Build sequence
1. Publish common shell, CSS tokens and route registration early; coordinate with A and C.
2. Implement bank home/feed/alerts against shared contract; use marked test fixtures only in development and remove default fixture path from demo.
3. Connect gateway actual assessment/explanation and security panel; implement analytics reuse. Link C pages, test context-aware routing.
4. Verify physical phone payment with A; test missing backend/model and refresh. Final polish only after live integration passes.

## Acceptance checklist (required in PR)
- [ ] Clean simple default screen; nontechnical tester can identify payment, amount, status and next action without explanation.
- [ ] Same live payment reference/amount/status as physical phone, no duplicate rows or false settlement; separate legacy statistics.
- [ ] Customer report visible within polling interval; no automated punitive action.
- [ ] Actual model evidence rendered; unavailable/incomplete/fixture/legacy distinctions visible, SHAP reasons grounded in returned fields.
- [ ] Four security actions display actual backend results; no keys or private evidence exposed.
- [ ] Legacy and B4 metrics separate; no invented metrics or fake intercept rate; missing artifacts graceful.
- [ ] Case/trace navigation uses matching context; pending payment cannot be misrepresented as settled trace.
- [ ] `npm run build`, component/integration tests, existing regression tests run; screenshots and backend response evidence attached to PR.

**Out of scope:** new models, new training algorithms, backend changes, another UI framework, complex live charts, new graph separate from C, real bank login, fake data/metrics. Deliver six connected features only.
