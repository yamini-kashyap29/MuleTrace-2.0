# Issue #3 — Implementation Summary

**Owner:** Raksha (`Rakshadevaraju08`)  
**Branch:** `issue-3` (from `origin/develop` `4d7f5a9bb89e9e58d3674dbda2a312d5006bf633`)  
**PR Target:** `develop`

## Six Implemented Features (C1–C6)
- **C1 (Animated Chronological Fund Trace):** `ScenarioCards.jsx`, `ScenarioControls.jsx`, `useScenarioReplay.js`, `useTraceData.js`, `TraceGraph.jsx` (Cytoscape), `TraceTimeline.jsx`, and `derive_trace_params_from_status` in `demo_gateway/investigation/mappers.py`.
- **C2 (Fund Location & Conservation):** `ConservationPanel.jsx` and `traceHelpers.js` rendering backend-derived `seed_amount_paise`, `retained_total_paise`, `reserved_total_paise`, `exited_total_paise`, `unknown_total_paise`, `discrepancy_paise`, and `history_status`.
- **C3 (Cases & Intervention Recommendations):** `CaseReviewPanel.jsx`, `useCaseReview.js`, `caseHelpers.js`, and `build_evaluate_body` / `build_case_decision_body` in `mappers.py`.
- **C4 (Authorized Transaction-Specific Hold & Release):** `ActionModal.jsx`, `holdTransaction` / `releaseTransaction` in `useCaseReview.js`, `derive_eligible_hold_target`, and TTL-validated `build_hold_body` / `build_release_body`.
- **C5 (Legitimate Merchant Protection):** SCN-04 legitimate-business review in `CaseReviewPanel.jsx` with `BUSINESS_PEAK` and `VERIFIED_LEGITIMATE_ACTIVITY` and `RELEASE` decision.
- **C6 (Audit History & Integrity):** `AuditPage.jsx` and `useAuditLog.js` with `verify_chain=true`, `VERIFIED`/`FAILED`/`UNAVAILABLE` chain states, tamper-evident unanchored hash-chain explanation, action filtering, and pagination.

## Route Exports & Shared Contract
- **Exports (`dashboard/src/investigation/index.js`):** `InvestigationPage`, `AuditPage`
- **Routes (registered by Ganavi):** `/#/bank/investigate`, `/#/bank/audit`
- **Props:** `{ sessionId, selectedPaymentId, userRole, apiClient }` (never analyst credentials)
- **Gateway Dependencies (Yamini):** `/demo/v1/scenarios/*`, `/demo/v1/cases/*`, `/demo/v1/audit` via `dashboard/src/shared/demoApi.js`.

## Known Limitations
- Pending primary mobile payments cannot be traced as settled seeds (`InvestigationPage` displays an explicit isolation notice).
- No `/appeals` endpoint, account-wide restriction adapter, or real lien enforcement exists in the frozen core.
- Live end-to-end gateway/browser execution is blocked until Yamini's `demo_gateway/` and Ganavi's `App.jsx` route registration are merged into `develop`.
