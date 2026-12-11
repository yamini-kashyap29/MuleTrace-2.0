# Issue #3 — Integration and Verification

## Integration
- Issue #3 source and generated artifacts are present on `feat/bank-command-centre`.
- Added the missing operator-authenticated gateway adapter for scenario status/step/reset, trace, evaluation, case reads/decisions, transaction hold/release, and audit verification.
- Added the shared dashboard client methods and lifted scenario selection so Investigation and Audit use the same selected scenario.
- Core ledger, ML, and audit implementations were reused without modification. Core analyst credentials remain server-side.

## Automated Verification
- Integrated gateway and Issue #1/#2/#3 backend regression suites: **286 passed**, 0 failed, 34 warnings. The 15 gateway investigation tests are included.
- Dashboard test suite: **32 passed**.
- Production dashboard build: **passed**. Vite reports the existing minified JavaScript chunk-size warning.
- Backend tests were run with local `.env` settings loaded into the test process; credential values were not printed.

## Live Gateway-to-Core Verification
Using the local operator cookie and existing analyst credentials, the new gateway instance returned:
- Operator login, scenario status for SCN-04/05/06, and scenario audit: **HTTP 200**.
- SCN-05 step replay produced a settled seed and pending outgoing transaction; derived trace: **HTTP 200**.
- Intervention evaluation returned `RECOMMEND_LIEN`, `PENDING_ANALYST_AUTH`, and `RAPID_FORWARDING`; case read: **HTTP 200**.
- Case approval: **HTTP 200**, state `APPROVED`.
- Authorized synthetic hold: **HTTP 200**, state `ENFORCED`, transaction `HELD`, sender reservation recorded, destination credit **0**.
- Authorized release for verified legitimate activity: **HTTP 200**, state `RELEASED`.
- Final audit verification: **HTTP 200**, `chain_valid: true`, 14 records checked.

The test gateway ran on loopback port 8002 to avoid interrupting an existing process on port 8001. The dashboard rendered the sign-in page through the Vite proxy; an authenticated browser walkthrough was not performed. Physical-phone acceptance was not performed.
