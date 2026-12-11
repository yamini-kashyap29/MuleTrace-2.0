# Issue #3 — Reproducible Demo Guide

1. Start the core FastAPI backend on `127.0.0.1:8000` per `README.md` Section 6B.
2. Start Yamini's `demo_gateway` (importing `demo_gateway.investigation.mappers`).
3. Start the Vite dashboard (`cd dashboard; npm run dev`) and open `/#/bank/investigate`.
4. **SCN-06 (Follow the money):** Reset with confirmation, step through 5 events, and verify ₹2,00,000 conservation (₹45,000 retained, ₹1,15,000 reserved at PYTM, ₹40,000 analytical exit, ₹0 unknown/discrepancy).
5. **SCN-05 (Review suspicious transfer):** Run 2 steps, evaluate case (fixture risk `0.974`), approve recommendation (`APPROVED`, no lien applied), place case-bound hold (`3600s` TTL), then release.
6. **SCN-04 (Legitimate merchant):** Run 4 steps, evaluate case (fixture risk `0.89`), select `BUSINESS_PEAK` or `VERIFIED_LEGITIMATE_ACTIVITY`, and execute `RELEASE`.
7. **Audit (`/#/bank/audit`):** Verify `verify_chain=true`, checked count, action filter, pagination, and tamper-evident unanchored explanation.
