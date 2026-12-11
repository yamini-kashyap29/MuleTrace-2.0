# MuleTrace 2.0 — every payment has a story

**Commit & Conquer | Synthetic banking prototype | Frontend redesign**

MuleTrace connects a familiar mobile payment experience to bank fraud investigation and fund protection. The original MuleTrace backend is retained without functional changes. This repository is a separate development workspace; the original remains untouched. All payments, accounts and money here are synthetic. This is not a real UPI integration, banking product or recovery guarantee.

## Deliverables (planned, not yet implemented)

| Issue | Owner | Feature branch | Six required features |
|---|---|---|---|
| #1 | Yamini (`yamini-kashyap29`) | `feat/mobile-payment-experience` | Mobile payment, QR pairing, notifications/customer response, Money Passport, cross-device sync, safe demo gateway |
| #2 | Ganavi (`Ganavim2007`) | `feat/bank-command-centre` | Bank dashboard, transaction feed, alerts, ML/SHAP, security verification, technical analytics |
| #3 | Raksha (`Rakshadevaraju08`) | `feat/visual-investigation` | Animated tracing, conservation, cases/recommendations, authorized hold/release, legitimate-customer protection, audit |

Read [the shared architecture contract](docs/next/ARCHITECTURE.md) before coding. Full issue specifications: [Mobile](docs/next/ISSUE-1.md), [Bank](docs/next/ISSUE-2.md), [Investigation](docs/next/ISSUE-3.md). These are the implementation reference for coding agents. The copied original documentation is retained in [README.original.md](README.original.md). Upstream credit: [MuleNet](https://github.com/AbhishekKhatkar/mulenet), MIT; retain the original LICENSE and copyright notice (Bhuvan Patyal), along with original history and team contributions.

## User journey

```mermaid
flowchart LR
  P[Phone: demo payment] --> G[Demo gateway]
  G --> A[Existing FastAPI: signed ingestion / ML]
  A --> G
  G --> B[Bank: evidence and alerts]
  G --> M[Phone: Money Passport]
  B --> T[Existing live synthetic scenario / trace]
  T --> C[Analyst: case / supported hold or release]
  C --> G
  G --> M
```

The signed-ingestion path may stay pending and may return incomplete or unavailable ML evidence. The separate scenario path runs real synthetic ledger operations with explicit fixture provenance; it is not a continuation of an unrelated payment. Do not manufacture an end-to-end connection between these contexts.

## Windows setup — existing backend

Use Python 3.11, Node.js compatible with the existing Vite project, Git and PowerShell. Run from repository root in the new clone. Do not reuse a previous banking DB with new token keys.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install pytest httpx
$env:PYTHONPATH = "$PWD;$PWD\src"
```

If legacy overview artifacts are missing, generate them with `python scripts/make_data.py` then `python scripts/run_pipeline.py`. For model inference, train locally with `python scripts/train_xgb.py --accounts 2000 --output artifacts/xgb`. Do not commit model weights, raw data, keys or DBs. Start a fresh isolated synthetic environment in the same PowerShell:

```powershell
$env:MULETRACE_TOKEN_KEYS = python -c "import json,secrets; print(json.dumps({'v1':secrets.token_hex(32)}))"
$env:MULETRACE_BANK_AUTH_KEYS = python -c "import json,secrets; print(json.dumps({b:{'k1':secrets.token_hex(32)} for b in ('HDFC','ICIC','PYTM','SBIN')}))"
$analystSec = python -c "import secrets; print(secrets.token_hex(32))"
$env:MULETRACE_ANALYST_KEYS = @{analyst_01=@{role='ANALYST';secret=$analystSec}} | ConvertTo-Json -Compress -Depth 4
$demo = Join-Path $PWD ('data\next_demo_' + [guid]::NewGuid().ToString('N'))
$env:MULETRACE_DATA_DIR = Join-Path $demo 'banking'
$env:MULETRACE_REPLAY_DIR = Join-Path $demo 'replay'
$env:MULETRACE_XGB_MODEL_DIR = Join-Path $PWD 'artifacts\xgb'
python scripts/init_banks.py
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

The existing frontend still runs until the redesign is implemented. In another terminal:

```powershell
cd dashboard
npm ci
npm run dev
```

Use `npm install` if the copied project has no lockfile. Backend health: `http://127.0.0.1:8000/health`, API contract: `http://127.0.0.1:8000/docs`. If health reports missing artifacts, regenerate the legacy pipeline rather than fabricating statistics. Gateway startup and mobile pairing instructions must be added by Issue #1; they do not exist yet. Keep backend on loopback. Gateway must inherit the same configured keyrings and paths (launch as a child of the configured PowerShell, or use a local ignored config); do not generate new keys for the same DB. Never display or commit secrets.

## Collaboration and quality gate

`main` is stable; PRs target `develop`. Read the shared contract, use assigned directories and do not overwrite another member's work. No changes to `api/`, `src/`, existing `scripts/`, existing `tests/`, model artifacts, configs or schemas without a separately approved scope change. Allowed: `dashboard/`, `demo_gateway/`, new UI/gateway tests, documentation and necessary ignore entries. Keep the upstream MIT notice. First establish a tested baseline (`python -m pytest tests/ -q` with PYTHONPATH as above); preserve its actual result. Run `npm run build` and UI/gateway tests before PR; attach screenshots and actual backend evidence. Do not claim 282 tests for a different commit until verified. See `docs/next/BASELINE.txt` after bootstrap.

## Required demo

1. Normal signed synthetic payment (accepted/pending, not falsely settled).
2. Suspicious or incomplete assessment: synchronized phone and bank notice; show actual source of evidence.
3. SCN-06: five live synthetic events; ₹2,00,000 seed, ₹45,000 retained, ₹1,15,000 reserved, ₹40,000 outside trace boundary, ₹0 unknown/discrepancy; no receiver credit for hold.
4. SCN-05: fixture-backed recommendation, analyst-authorized transaction-specific hold where supported; SCN-04: legitimate merchant review/override, no automatic account restriction.
5. Tamper/replay rejection and idempotent retry; audit verification. No claim of real money recovery.

No new ML algorithms, blockchain, real UPI, real SMS, background push, native app or speculative backend changes. Build the simplest reliable experience first.
