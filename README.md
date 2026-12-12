# MuleTrace 2.0

**Every payment has a story. Follow the money. Protect the customer.**

![Python](https://img.shields.io/badge/Python-3.11-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![React](https://img.shields.io/badge/React-Vite-149ECA)
![SQLite](https://img.shields.io/badge/SQLite-Synthetic%20banks-003B57)
![License](https://img.shields.io/badge/License-MIT-green)

**Team Commit & Conquer** · 3 connected modules · 18 scoped features · 5 demo scenarios

> **Current status:** The integrated banking, security, ML and investigation backend exists. The new mobile experience, bank UI and shared demo gateway are the next implementation phase, tracked in Issues #1–#3. The existing dashboard is retained as a working reference. All accounts, payments and balances are synthetic; this is not a live UPI or banking integration.

## 1. The problem and our solution

When a fraudulent transfer is forwarded through mule accounts at different banks, each bank may see only part of its journey. An alert alone does not tell an investigator where the funds are, what evidence supports the warning, or whether a high-activity merchant is legitimate.

MuleTrace combines secure transaction ingestion, bank-local ML evidence, cross-bank tracing and analyst-controlled protection. Version 2.0 makes these capabilities understandable through a familiar phone payment experience and a connected bank dashboard, rather than adding another algorithm.

| Customer | Bank operator | Investigator |
| --- | --- | --- |
| Initiate a demo payment on a physical phone | See the same payment reference and its actual status | Follow the chronological fund path |
| Understand a warning and respond | Understand why a payment needs review | See where funds remain or are reserved |
| View a Money Passport for the payment | Check transaction authenticity and model evidence | Review a case, authorize supported action, verify audit |

## 2. Final product scope

Exactly six features per workstream. The following is the **planned frontend scope**, not a claim that the redesign is already complete.

| #1 · MulePay | #2 · Bank command centre | #3 · Investigation |
| --- | --- | --- |
| UPI-style synthetic payments | Intuitive bank dashboard | Animated chronological tracing |
| QR-based phone pairing | Live four-bank transaction feed | Fund conservation and location |
| Fraud/review notices and customer response | Synchronized alerts | Cases and intervention recommendations |
| Money Passport: history, status, receipt | Actual ML evidence and plain SHAP explanations | Authorized transaction hold/release |
| Cross-device synchronization | HMAC, replay and idempotency demonstrations | Legitimate customer protection |
| Secure lightweight demo gateway | Existing technical analytics and benchmarks | Audit history and integrity checks |

**Money Passport** is a customer-friendly payment lifecycle, not a new blockchain or a guarantee of recovery. It shows the confirmed status, reference, amount, bank names and relevant events for that payment.

## 3. Architecture

The new UI and gateway are additive. The existing core remains unchanged.

```mermaid
flowchart TB
    subgraph Client["Frontend · React 18 + Vite 5 + Cytoscape + Recharts"]
        P["MulePay · Mobile UI\n(Phone · LAN/Hotspot)"]
        B["Bank Command Centre\n(Laptop · Operator)"]
        I["Investigation & Audit\n(Laptop · Cytoscape Graph)"]
    end

    subgraph Gateway["Thin Demo Gateway · FastAPI (Port 8080)"]
        G["/demo/v1/* · Scoped Sessions\n1-2s Polling · Event Cursor (seq)\nHMAC Signing (mulenet.privacy)"]
    end

    subgraph Core["Core Backend · FastAPI Loopback (:8000)"]
        S["Security & Auth\nHMAC-SHA256 · Nonce Replay\nTokenization · Idempotency"]
        M["ML & Explainability\nBank-Local XGBoost · TreeSHAP\nFedGraphSAGE (PyTorch)"]
        L["Synthetic Ledger · 4 SQLite DBs\nHDFC · ICIC · PYTM · SBIN"]
        T["Investigation Engine\nCross-Bank Tracer · Cases\nHold/Release · Hash-Chain Audit"]
    end

    H["Tokenized Hub\nCross-Bank Signals"]
    R["Offline Artifacts\nB4 Benchmark · Meta"]

    P <-->|"HTTPS/HTTP · Customer Session"| G
    B <-->|"Loopback · Operator Session"| G
    I <-->|"Loopback · Operator Session"| G
    G <-->|"Allowlisted Loopback HTTP"| Core
    S --> M
    M --> L
    L --> T
    T --> H
    Core --> R
```

- React 18, Vite 5, Recharts and Cytoscape; reuse the existing stack.
- Python 3.11, FastAPI, SQLite, PyTorch, XGBoost and SHAP; retain existing backend algorithms and contracts.
- A single scoped gateway/session contract connects both screens. The bank and investigator interfaces share one app and one client.
- Only customer-safe demo routes may be reachable on the private hotspot. Backend and privileged operator routes stay on loopback; signing keys and analyst credentials stay server-side.

Read the [shared architecture and exact gateway contract](docs/next/ARCHITECTURE.md) before implementation.

## 4. How the demonstration works

Two distinct execution paths must not be confused:

```mermaid
flowchart TD
    P["1. Phone submits synthetic payment"] --> G["2. Gateway signs and forwards request"]
    G --> V{"3. Core validates request"}
    V -->|"Rejected"| E["Display real rejection"]
    V -->|"Accepted"| A["Pending processing + available ML assessment"]
    A --> B["4. Bank receives same reference / review notice"]
    A --> C["4. Phone Money Passport updates"]
    C --> R["5. Customer recognizes or reports payment"]
    R --> B
    X["Separate, explicitly labeled scenario"] --> Y["Run existing synthetic ledger events"]
    Y --> T["Trace funds and review case"]
    T --> L["Analyst-authorized supported hold / release"]
    L --> U["Verified case status and audit"]
```

**Live signed ingestion:** an accepted request returns `VALIDATED_PENDING_PROCESSING`, not confirmed settlement. A model score can be missing or incomplete; explain that as review needed, not confirmed fraud. A customer response is a gateway report, not authority to freeze funds.

**Live synthetic investigation:** SCN-04/05/06 execute the existing scenario ledger. SCN-04 and SCN-05 risk evidence is fixture-backed; SCN-06 has no fixture risk score. Do not attach scenario events to an unrelated phone payment or label fixture evidence as trained inference.

### Five mandatory demonstration scenarios

| Scenario | What to show |
| --- | --- |
| 1 · Normal payment | Phone submits signed synthetic payment; both screens show actual acceptance/pending status. |
| 2 · Suspicious / review-needed payment | Actual available ML evidence or clearly labeled fixture evidence; synchronized notices, customer response. Missing evidence is a separate state. |
| 3 · Mule-chain tracing | SCN-06: five events, fund conservation and sender-side reservation. |
| 4 · Legitimate merchant protection | SCN-05 for supported case-bound hold; SCN-04 for legitimate-activity review/override. No automatic account-wide restriction. |
| 5 · Security verification | Tampering and repeated nonce rejection, fresh-nonce idempotent retry, audit integrity. |

### Example: SCN-06 fund journey

| Fund location | Synthetic amount |
| --- | ---: |
| Reserved at sender (PYTM) | ₹1,15,000 |
| Retained across PYTM and SBIN | ₹45,000 |
| Outside analytical trace boundary | ₹40,000 |
| Unknown / discrepancy | ₹0 |
| **Original seed** | **₹2,00,000** |

The held transfer does not credit ICIC. Reserved is not recovered. See [the existing scenario demo](docs/planning/TRACK_C_DEMO.md) for exact steps.

## 5. Existing technical evidence

### Committed B4 synthetic benchmark

Source: [artifacts/b4_benchmark.json](artifacts/b4_benchmark.json). Chronological, ring-disjoint train/validation/test cohorts (3,600 / 900 / 1,500 accounts; 293 positives in test).

| Model | PR-AUC | Recall @ 1% FPR | Precision @ 5% alert budget | Ring recall @ 5% |
| --- | ---: | ---: | ---: | ---: |
| Rule-based | 0.3519 | 19.45% | 76.00% | 55.81% |
| XGBoost | 0.6031 | 28.33% | 86.67% | 74.42% |
| FedGraphSAGE | 0.5095 | 32.76% | 98.67% | 67.44% |
| Hybrid MuleTrace | 0.6019 | 33.79% | 100.00% | 69.77% |

XGBoost has the highest PR-AUC in this report; the hybrid has the highest recall at 1% FPR and precision at the 5% alert budget. These are offline synthetic test results, not production accuracy or fraud probabilities. The report records six completed in-process FedAvg rounds, four clients per round, 24 client updates and zero raw customer records exchanged in that simulated aggregation. It does not measure fund interception or prove end-to-end privacy.

The separate legacy overview dataset ([meta.json](artifacts/meta.json)) records 15,000 synthetic accounts and 535,877 cleaned transactions. Keep those batch metrics distinct from the B4 experiment and from live session counts.

## 6. Getting started — Windows / VS Code

Prerequisites: Git, Python 3.11, Node.js compatible with Vite 5 (use an actively supported compatible LTS), npm, PowerShell. Clone the private repository after accepting access.

```powershell
git clone https://github.com/yamini-kashyap29/MuleTrace-2.0.git
cd MuleTrace-2.0
git switch develop
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install pytest httpx
$env:PYTHONPATH = "$PWD;$PWD\src"
```

### A. Generate the local data and model files

Git does not carry ignored raw/processed data or newly trained local XGBoost models. A fresh clone needs the pipeline even though some analytical artifacts are tracked.

```powershell
python scripts/make_data.py
python scripts/run_pipeline.py
python scripts/train_xgb.py --accounts 2000 --output artifacts/xgb
```

The pipeline regenerates local analytical artifacts. Do not commit regenerated outputs or compare them with the committed benchmark as though they were the same run. Missing model/history must remain explicitly unavailable.

### B. Configure the synthetic banking backend

Run from the root, in the same configured PowerShell. Generate fresh independent keys for a new isolated database, never for an existing tokenized database. Keep these values private.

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

Alternatively, use a local ignored `.env` populated from [.env.example](.env.example) with actual generated keys; do not use its placeholders. Ensure initialization, API and future gateway all use the same keys and directories. The API loads local environment values; a separately started process must be configured too.

### C. Run the existing dashboard

Open a second terminal in the repository.

```powershell
cd dashboard
npm ci
npm run dev
```

| Service | URL |
| --- | --- |
| Existing API health | http://127.0.0.1:8000/health |
| API Swagger | http://127.0.0.1:8000/docs |
| Existing dashboard | http://localhost:5173 (or the port printed by Vite) |

If health returns `ready: false`, inspect the error and regenerate the missing raw/processed pipeline files. Do not publish the API or credentialed Vite proxy to the LAN. The new gateway, QR pairing and phone URL are deliverables of Issue #1, not existing startup steps.

### D. Regression and build checks

From the repository root with the Python environment active:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\src"
python -m pytest tests/ -q
cd dashboard
npm ci
npm run build
```

Record the actual outputs for the selected commit. No fresh regression run has been performed as part of this documentation cleanup.

## 7. Team workspaces and implementation issues

| Owner | Assigned issue and full specification | Branch |
| --- | --- | --- |
| Yamini | [#1 Mobile payment and Money Passport](../../issues/1) · [Implementation spec](docs/next/ISSUE-1.md) | `feat/mobile-payment-experience` |
| Ganavi | [#2 Bank dashboard and fraud intelligence](../../issues/2) · [Implementation spec](docs/next/ISSUE-2.md) | `feat/bank-command-centre` |
| Raksha | [#3 Visual investigation and customer protection](../../issues/3) · [Implementation spec](docs/next/ISSUE-3.md) | `feat/visual-investigation` |

Start with your assigned issue and [ARCHITECTURE.md](docs/next/ARCHITECTURE.md). For a feature branch not yet published, create it from current `develop`; otherwise check out its remote branch.

```powershell
git switch develop
git pull --ff-only origin develop
git switch -c feat/mobile-payment-experience  # example: Yamini
git push -u origin HEAD
```

All feature PRs target `develop`. Coordinate shared client, route exports, CSS and gateway adapters before independent implementation. No extra features or duplicated services. Main receives reviewed changes only.

### Coding agent instructions

1. Read the assigned issue, shared architecture and actual source/OpenAPI before coding.
2. Implement only the six assigned features, respecting file ownership and shared contracts.
3. Reuse the current backend: do not change existing API, ML, ledger, schemas, configuration, regression tests or committed analytical datasets.
4. Show actual backend outcomes; explicitly label scenario provenance, unavailable evidence and synthetic balances.
5. Test responsive UI, reconnect/error behavior and role isolation. Run existing regression and frontend build; report failures and attach actual evidence to the PR.

## 8. Repository map

```text
MuleTrace-2.0/
├── api/               # Existing authentication, ledger, ML, trace, cases and audit
├── src/mulenet/       # Existing ML, privacy, simulation and tracing algorithms
├── scripts/           # Data generation, model training and bank setup
├── tests/             # Existing regression suite
├── artifacts/         # Required batch data and benchmark outputs
├── dashboard/         # Existing React reference; new UI will be developed here
├── docs/
│   ├── next/          # Current architecture and 3 complete issue specs
│   └── planning/      # Historical technical reference, not new implementation scope
├── config.yaml
├── .env.example
├── requirements.txt
└── LICENSE
```

`demo_gateway/` and new UI/gateway tests will be added by the assigned workstreams. Historical documents may describe earlier proposals; implemented source and current architecture take precedence. Old publishing helpers, screenshots, standalone HTML output, obsolete planning and the old Colab workflow are removed from the active tree; Git history retains them.

## 9. Security, limitations and attribution

- Synthetic-only prototype, not connected to real banks, UPI, SMS or production accounts.
- Bank-specific HMAC, nonce/time checks, business idempotency, account tokenization and role-scoped operations. Tokenization is pseudonymization, not encryption or anonymization.
- Transaction reservations remain at the sender until supported release/settlement; no real lien, account-wide restriction, refund or recovered-money guarantee.
- Audit hash chains are tamper-evident and unanchored, not immutable.
- No new ML models, blockchain, native app, real payment credentials or background push in this redesign.
- Keep the existing original implementation and upstream credit: [MuleNet by its contributors](https://github.com/AbhishekKhatkar/mulenet), MIT License, copyright (c) 2026 Bhuvan Patyal. See [LICENSE](LICENSE). MuleTrace extensions and frontend work by Team Commit & Conquer.
