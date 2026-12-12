# MuleTrace 2.0

**Every payment has a story. Follow the money. Protect the customer.**

![Python](https://img.shields.io/badge/Python-3.11-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![React](https://img.shields.io/badge/React-Vite-149ECA)
![SQLite](https://img.shields.io/badge/SQLite-Synthetic%20banks-003B57)
![License](https://img.shields.io/badge/License-MIT-green)

**Team Commit & Conquer** · 3 connected modules · 18 scoped features · 5 demo scenarios

> **Current status:** All three integrated workstreams (Issue #1 MulePay & Demo Gateway, Issue #2 Bank Command Centre, and Issue #3 Visual Investigation & Audit) are unified into one React application served via the loopback-protected demo gateway on port `8001` backed by the unchanged Core FastAPI server on `127.0.0.1:8000`. All accounts, payments and balances are synthetic; this is not a live UPI or banking integration.

## 1. The problem and our solution

When a fraudulent transfer is forwarded through mule accounts at different banks, each bank may see only part of its journey. An alert alone does not tell an investigator where the funds are, what evidence supports the warning, or whether a high-activity merchant is legitimate.

MuleTrace combines secure transaction ingestion, bank-local ML evidence, cross-bank tracing and analyst-controlled protection. Version 2.0 makes these capabilities understandable through a familiar phone payment experience and a connected bank dashboard, rather than adding another algorithm.

| Customer | Bank operator | Investigator |
| --- | --- | --- |
| Initiate a demo payment on a physical phone | See the same payment reference and its actual status | Follow the chronological fund path |
| Understand a warning and respond | Understand why a payment needs review | See where funds remain or are reserved |
| View a Money Passport for the payment | Check transaction authenticity and model evidence | Review a case, authorize supported action, verify audit |

## 2. Integrated product scope (18 features)

| #1 · MulePay (`/#/pair`, `/#/pay`, `/#/passport/:id`) | #2 · Bank Command Centre (`/#/bank*`) | #3 · Investigation & Audit (`/#/bank/investigate`, `/#/bank/audit`) |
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
    P["MulePay · physical phone"] <-->|"Scoped demo session"| G["NEW: thin demo gateway"]
    B["Bank command centre · laptop"] <-->|"Operator-only"| G
    I["Investigation workspace · laptop"] <-->|"Operator-only"| G
    G <-->|"Allowlisted API calls · loopback"| A["EXISTING FastAPI backend"]
    A --> S["HMAC · nonce · tokenization · idempotency"]
    A --> M["Bank-local XGBoost · SHAP"]
    A --> L["Synthetic ledger · 4 SQLite bank databases"]
    A --> T["Trace · intervention · audit"]
    T --> H["Tokenized hub"]
    A --> R["Existing batch / benchmark artifacts"]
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

### B. Build the unified frontend & install gateway QR dependency

```powershell
python -m pip install -r demo_gateway\requirements.txt
npm --prefix dashboard ci
npm --prefix dashboard run build
```

### C. Recommended integrated startup (`scripts/start_demo.ps1`)

The startup script handles environment loading, existing DB key consistency (or explicit `-InitFreshDemo` for new DBs), operator token generation + clipboard copy, port checks (`8000` / `8001`), health polling, and clean `Ctrl+C` shutdown.

**1. First-time initialization with physical phone support (`PrivateLan`):**

```powershell
.\scripts\start_demo.ps1 -Mode PrivateLan -InitFreshDemo -DataDir data\demo_live
```

- Generates local keys cleanly once, seeds primary banking DB (`data\demo_live`) and paired scenario replay DB (`data\demo_live_replay` with `SCN-04`/`SCN-05`/`SCN-06`), saves non-secret paths/keys to `.env` (gitignored), binds gateway to `0.0.0.0:8001` (core stays `127.0.0.1:8000`), and copies the operator token to your clipboard.

**2. Subsequent restarts using the same environment:**

```powershell
.\scripts\start_demo.ps1 -Mode PrivateLan
```

- Automatically reuses `.env` credentials and matched banking/replay directories without regenerating keys or touching existing accounts.

**3. Laptop-only testing (`LocalOnly`):**

```powershell
.\scripts\start_demo.ps1 -Mode LocalOnly
```

- Binds `demo_gateway` strictly to `127.0.0.1:8001` (clears any inherited `MULETRACE_LAN_ORIGIN`), generating reachable `http://127.0.0.1:8001/#/pair?code=...` URLs for the laptop mobile simulator. Physical phone QR scanning is disabled in `LocalOnly` mode.

**4. Clean shutdown:**

- Press `Ctrl+C` in the `start_demo.ps1` terminal to cleanly stop both the demo gateway and core backend.
- Open **Bank Command Centre** on the laptop: `http://127.0.0.1:8001/#/bank`
- Sign in using the generated operator token (automatically copied to clipboard), pick a synthetic profile (e.g. `Meera Kapoor · HDFC (Scored History)` for real XGBoost inference), and click **Pair phone**.
- Scan the generated QR code with a physical phone on the same private hotspot/Wi-Fi (or open `http://<LAN_IP>:8001/#/pair` in mobile Safari/Chrome; if Windows Firewall prompts on first LAN start, allow Python on Private networks only).
- **Important:** Do not test LAN pairing over public/untrusted Wi-Fi.

### D. Integrated application URLs (single origin `:8001`)

| Surface | URL | Role |
| --- | --- | --- |
| Bank Command Centre | `http://127.0.0.1:8001/#/bank` | Loopback Operator |
| Live Transactions | `http://127.0.0.1:8001/#/bank/payments` | Loopback Operator |
| Fraud & Review Alerts | `http://127.0.0.1:8001/#/bank/alerts` | Loopback Operator |
| Historical Analytics & B4 Benchmark | `http://127.0.0.1:8001/#/bank/analytics` | Loopback Operator |
| Visual Investigation (`SCN-06/05/04`) | `http://127.0.0.1:8001/#/bank/investigate` | Loopback Operator |
| Audit Log & Chain Verification | `http://127.0.0.1:8001/#/bank/audit` | Loopback Operator |
| MulePay Mobile Simulator (Laptop) | `http://127.0.0.1:8001/#/pair` | Customer |
| Core API Health (internal loopback) | `http://127.0.0.1:8000/health` | Backend only |

### E. Scenario workflows & safe shutdown

- **SCN-06 (Follow the Money):** Select `SCN-06` in `/#/bank/investigate`, run all 5 steps -> verifies 5 distinct transfers across 9 lifecycle events (`₹2,00,000` seed = `₹45,000` retained + `₹1,15,000` reserved at `PYTM` + `₹40,000` explicit boundary exit, `₹0` discrepancy).
- **SCN-05 (Suspicious Intervention):** Step `SCN-05`, evaluate case -> approve `RECOMMEND_LIEN` -> explicitly confirm transaction-specific hold on `SCN05_TXN_002` (reserved at sender, zero destination credit) -> test authorized release -> inspect `/#/bank/audit`.
- **SCN-04 (Legitimate Merchant Protection):** Step `SCN-04` -> evaluate case -> verify `BUSINESS_PEAK` legitimate-activity evidence -> execute authorized release decision without account-wide freeze.
- **Troubleshooting:** If `:8000` or `:8001` reports port conflict, stop stale `python`/`uvicorn` processes (`Stop-Process -Name python` or inspect PID printed by `start_demo.ps1`). If an existing `hub.db` lacks matching `.env` keys, restore the original `.env` rather than regenerating keys, or use `-InitFreshDemo -DataDir data\demo_fresh`.
- **Safe shutdown:** Press `Ctrl+C` in the `start_demo.ps1` terminal; the `finally` handler terminates both the gateway and core backend cleanly.

### F. Automated regression and build checks

From the repository root with `.venv` active:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\src"
.\.venv\Scripts\python.exe -m pytest tests/ -q
.\.venv\Scripts\python.exe -m pytest tests_gateway/ demo_gateway/tests/investigation/ -q
node tests_gateway/test_demo_api_client.mjs
npm --prefix dashboard test
npm --prefix dashboard run build
```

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
