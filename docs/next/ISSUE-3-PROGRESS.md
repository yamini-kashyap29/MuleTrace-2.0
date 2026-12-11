# Issue #3 — Visual Investigation and Fund Protection: Progress & Implementation Plan

**Owner:** Raksha (`Rakshadevaraju08`)  
**Team:** Commit & Conquer  
**Working Branch:** `issue-3` (branched from `origin/develop` at `4d7f5a9bb89e9e58d3674dbda2a312d5006bf633`)  
**PR Target:** `develop`  

---

## 1. Baseline & Environment Verification

- **Python:** `3.13.0` (global; `.venv` not yet created)
- **Node.js / npm:** `v24.15.0` / `npm 11.12.1` (compatible with Vite 5.4.x)
- **Frontend Build (`cd dashboard; npm ci; npm run build`):** **PASSED** (103 packages installed; `vite build` succeeded in 11.54s, producing `dashboard/dist/index.html` and assets).
- **Backend Regression (`python -m pytest tests/ -q`):** **279 passed, 3 failed** (2m 03s).
  - All `tests/test_issue3_*.py` tests passed.
  - The 3 failures are expected on a fresh clone prior to running the documented local data/model pipeline (`scripts/make_data.py`, `scripts/run_pipeline.py`, `scripts/train_xgb.py`):
    1. `test_issue1_api_audit.py::test_18_and_19_existing_endpoints_and_root_vs_api_prefix_compatibility` (`GET /overview` -> 503 Service Unavailable)
    2. `test_track_abc_integration.py::test_end_to_end_track_abc_with_real_xgb_provider_and_sqlite_restriction` (`artifacts/xgb/xgb_HDFC.json` missing)
    3. `test_track_abc_integration.py::test_benchmark_reports_nonzero_fedavg_and_rebuilt_dashboard_serves_five_tab_title` (`GET /` -> 404 because `dashboard/dist` was not built before the test process started)

---

## 2. Frozen-File Rules & Ownership

### Frozen Backend & Artifacts (DO NOT MODIFY)
- `api/`
- `src/mulenet/`
- `scripts/` (existing)
- `tests/` (existing)
- `artifacts/` (committed)
- `config.yaml`
- Existing authentication, ledger, ML, and tracing implementations.

### Ownership Boundaries
- **Yamini (Issue #1):** `demo_gateway/`, `dashboard/src/mobile/`, `dashboard/src/shared/demoApi.js`, session contract.
- **Ganavi (Issue #2):** `dashboard/src/bank/`, app shell/router (`App.jsx`), shared styles (`styles.css`), common UI primitives.
- **Raksha (Issue #3):** `dashboard/src/investigation/`, new investigation tests, and agreed `demo_gateway/investigation/` mappings.
- **Named Exports:** `InvestigationPage`, `AuditPage`
- **Expected Routes:** `/#/bank/investigate`, `/#/bank/audit`
- **Shared Props:** `{ sessionId, selectedPaymentId }` (never pass analyst credentials as props).

---

## 3. Six-Feature Implementation Matrix

| Feature | Existing Functionality to Reuse | Proposed Owned Files | Actual API Endpoints (via Gateway `/demo/v1`) | Request & Response Schemas | Teammate Dependencies | Implementation Approach | Acceptance Tests | Limitations |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **C1: Animated Chronological Fund Trace** | `LiveTrace.jsx` seed/cutoff derivation logic; `NetworkGraph.jsx` (Cytoscape); `api/scenario_replay.py`; `api/routers_trace.py` | `dashboard/src/investigation/InvestigationPage.jsx`<br>`dashboard/src/investigation/ScenarioControls.jsx`<br>`dashboard/src/investigation/TraceGraph.jsx`<br>`dashboard/src/investigation/TraceTimeline.jsx`<br>`demo_gateway/investigation/trace_mapper.py` | `GET /demo/v1/scenarios/{scenario_id}`<br>`POST /demo/v1/scenarios/{scenario_id}/reset`<br>`POST /demo/v1/scenarios/{scenario_id}/step`<br>`GET /demo/v1/scenarios/{scenario_id}/trace` | **Step:** `{operation_id, expected_generation, expected_step, mode: "step", max_events: 1}`<br>**Reset:** `{operation_id, expected_generation}`<br>**Trace:** query `seed_txn_id, start_ts, start_order, as_of_ts, as_of_order, data_context=SCENARIO_REPLAY, scenario_id` | **Yamini (A):** `/demo/v1/scenarios/*` gateway routes & `demoApi.js` methods.<br>**Ganavi (B):** `/#/bank/investigate` route & shell. | Scenario selector (`SCN-06`, `SCN-05`, `SCN-04`). Step-by-step & bounded Run-to-End controls. Derive seed/cutoff from actual backend events; animate only returned trace hops. | SCN-06 5-step sequence, cutoff accuracy, conflict refresh, refresh state restoration. | Arbitrary pending primary payments cannot be traced as settled seeds (explicit unavailable state). |
| **C2: Fund Location & Conservation** | `LiveTrace.jsx` conservation summary; `src/mulenet/tracer.py` trace output | `dashboard/src/investigation/ConservationPanel.jsx` | `GET /demo/v1/scenarios/{scenario_id}/trace` | Uses returned `trace` totals (integer paise): `seed_amount_paise`, `retained_paise`, `reserved_paise`, `exited_paise`, `unknown_paise`, `discrepancy_paise`, per-bank breakdown. | **Yamini (A):** Trace response passthrough in `/demo/v1/scenarios/{id}/trace`. | Render INR (`paise / 100`) from backend trace response. Distinguish "Reserved at sender" vs "Retained" vs "Exited boundary". Show nonzero unknown/discrepancy if present. | SCN-06 final conservation: ₹2,00,000 = ₹45,000 retained (PYTM ₹20k, SBIN ₹25k) + ₹1,15,000 reserved + ₹40,000 exit + ₹0 unknown/discrepancy. | No hardcoded totals; analytical exit is not verified cash withdrawal; reserved is not recovered. |
| **C3: Cases & Intervention Recommendations** | `api/trace_cases.py`; `api/routers_trace.py` (`/interventions/*`) | `dashboard/src/investigation/CasePanel.jsx`<br>`demo_gateway/investigation/case_mapper.py` | `POST /demo/v1/scenarios/{scenario_id}/evaluate`<br>`GET /interventions/cases/{case_id}` (via gateway) | **Evaluate:** server-derived trace params + `operation_id` UUID.<br>**Response:** `case_id`, `version`, `recommendation`, `workflow_state`, `evidence_completeness`, `reason_codes`, `fixture_risk_score` (if SCN-04/05). | **Yamini (A):** `/demo/v1/scenarios/{id}/evaluate` & case status read. | Run 2 steps on SCN-05, evaluate case, display recommendation (`RECOMMEND_LIEN`, `PENDING_ANALYST_AUTH`) and clearly label fixture risk (`0.974`) as scenario fixture, not trained inference. | SCN-05 evaluation state, version tracking, clear workflow state badges. | Evaluation does not enforce; no account-wide restriction or real lien. |
| **C4: Authorized Transaction-Specific Hold & Release** | `api/routers_trace.py` (`/decision`, `/hold`, `/release`); `src/mulenet/intervention.py` | `dashboard/src/investigation/ActionModal.jsx`<br>`demo_gateway/investigation/case_mapper.py` | `POST /demo/v1/cases/{case_id}/decision`<br>`POST /demo/v1/cases/{case_id}/hold`<br>`POST /demo/v1/cases/{case_id}/release` | Strict UUID `operation_id`, `expected_version`, structured `reason_code`, `ttl_sec`, `synthetic_confirmation: true` (only after explicit operator click). | **Yamini (A):** Gateway endpoints for decision/hold/release. | Explicit confirmation modal. Read current case version before mutation. Distinguish Approved vs Enforcement Pending vs Hold Confirmed vs Released. | SCN-05 analyst approval + case-bound sender hold (receiver not credited) + release; stale version error handling. | SCN-06 hold is scenario-driven (not newly authorized). No real lien or arbitrary settlement. |
| **C5: Legitimate Merchant Protection** | `api/routers_trace.py`; `docs/planning/TRACK_C_DEMO.md` (SCN-04) | `dashboard/src/investigation/CasePanel.jsx` (shared)<br>`dashboard/src/investigation/ActionModal.jsx` (shared) | `POST /demo/v1/scenarios/SCN-04/evaluate`<br>`POST /demo/v1/cases/{case_id}/decision`<br>`POST /demo/v1/cases/{case_id}/release` | Structured reason codes: `BUSINESS_PEAK` or `VERIFIED_LEGITIMATE_ACTIVITY`; `expected_version`, `operation_id`. | **Yamini (A):** Gateway customer response (`RECOGNIZED`/`CONCERN`) as supporting context only. | Run 4 steps on SCN-04 (fixture risk `0.89`). Show pending restriction recommendation, allow analyst to verify legitimate activity and override/release. | SCN-04 override/release with structured reason; no false account restriction; customer response alone cannot release. | No `/appeals` endpoint, no customer PII upload, no account-wide restriction adapter. |
| **C6: Audit History & Integrity** | `AuditLog.jsx`; `api/routers_trace.py` / `api/ledger.py` (`/audit`) | `dashboard/src/investigation/AuditPage.jsx`<br>`demo_gateway/investigation/audit_mapper.py` | `GET /demo/v1/audit` | Query: `verify_chain=true`, `data_context`, `scenario_id`, `action`, `limit`, `offset`.<br>**Response:** `items`, `chain_verified`, `checked_count`, `first_invalid_seq`. | **Yamini (A):** `/demo/v1/audit` endpoint.<br>**Ganavi (B):** `/#/bank/audit` route. | Context-scoped audit table with action filter, pagination, plain-language action/role labels, expandable technical details, and chain verification banner. | Context isolation, pagination, verified/failed/unavailable states, auditor read-only mode. | Unanchored tamper-evident chain (not immutable/blockchain). |

---

## 4. Integration Blockers & Readiness

- **Gateway Contract (`demo_gateway/`):** `demo_gateway/` and `dashboard/src/shared/demoApi.js` are not yet present on `develop`. `demo_gateway/investigation/mappers.py` is ready for Yamini's gateway to import, and `InvestigationPage` / `AuditPage` accept an injectable `apiClient` (defaulting to an explicit unavailable state when `demoApi` is not wired).
- **Shell & Routing (`App.jsx`):** Waiting on Ganavi (Issue #2) to register `/#/bank/investigate` (`InvestigationPage`) and `/#/bank/audit` (`AuditPage`) from `dashboard/src/investigation/index.js` with `{ sessionId, selectedPaymentId }`.
- **Shared Foundation Verification:**
  - `demo_gateway/tests/investigation/`: **12 passed**
  - `dashboard/tests/investigation/*.test.mjs`: **21 passed** (foundation + C1–C6)
  - `dashboard` Vite build: **Passed**
- **C6 (Audit History & Integrity) & Cross-Module Integration:** Implemented `useAuditLog.js` and `AuditPage.jsx` with `verify_chain=true`, `VERIFIED`/`FAILED`/`UNAVAILABLE` chain states, tamper-evident unanchored hash-chain explanation, action filtering, pagination, and `Unavailable` actor role fallback. Added `selectedPaymentId` isolation notice in `InvestigationPage.jsx`. Ready for Yamini's `demo_gateway/` and Ganavi's `App.jsx` route registration.
- **C4 & C5 (Authorized Hold/Release & Legitimate Merchant Protection):** Implemented `derive_eligible_hold_target`, TTL-validated `build_hold_body` / `build_release_body`, `ActionModal.jsx`, `holdTransaction` / `releaseTransaction` in `useCaseReview.js`, and SCN-04 legitimate merchant review (`BUSINESS_PEAK`, `VERIFIED_LEGITIMATE_ACTIVITY`) in `CaseReviewPanel.jsx`.
- **C3 (Investigation Cases & Intervention Recommendations):** Implemented `build_evaluate_body` in `demo_gateway/investigation/mappers.py`, `caseHelpers.js`, `useCaseReview.js`, and `CaseReviewPanel.jsx` wired into `InvestigationPage.jsx`. Distinguishes `RECOMMEND_LIEN` ("Recommendation for review — no lien has been applied."), `APPROVED` (no ledger enforcement), `SCENARIO_FIXTURE` provenance, and `MISSING_RISK_EVIDENCE` (SCN-06).
- **C1 Part A (Scenario Selection & Chronological Replay Controls):** Implemented `ScenarioCards.jsx`, `ScenarioControls.jsx`, and `useScenarioReplay.js` with `AbortController` stale-read discard, strict UUID `operation_id`, timeout retry preservation, 409 conflict refresh, bounded sequential `Run to end` + `Pause`, explicit reset confirmation, and `AUDITOR` read-only mode. Live gateway flow remains pending Yamini's `demo_gateway/` routes.
- **C1 Part B & C2 (Animated Fund Journey & Backend-Derived Conservation):** Implemented `derive_trace_params_from_status` in `demo_gateway/investigation/mappers.py`, `useTraceData.js`, `TraceGraph.jsx` (Cytoscape), `TraceTimeline.jsx`, `ConservationPanel.jsx`, and `traceHelpers.js`. Verified SCN-06 conservation values and core trace behavior against `tests/test_issue3_trace.py`.
