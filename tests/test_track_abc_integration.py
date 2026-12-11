"""End-to-end integration tests across Track A, Track B, Track C, and built UI."""

from __future__ import annotations

import json
import secrets
import sys
import time
import uuid
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from api.auth import ANALYST_KEYS_ENV, AnalystIdentity  # noqa: E402
from api.db import (  # noqa: E402
    BANK_ORDER,
    get_bank_connection,
    get_hub_connection,
    resolve_db_paths,
)
from api.env_loader import load_local_env  # noqa: E402
from api.ledger import (  # noqa: E402
    LedgerError,
    SQLiteRestrictionAdapter,
    issue_internal_authority,
    settle_transaction,
)
from api.main import app  # noqa: E402
from api.ml_service import ModelAndHubRiskProvider  # noqa: E402
from api.replay import run_replay  # noqa: E402
from api.trace_cases import create_case  # noqa: E402
from mulenet.audit import verify_audit_chain  # noqa: E402
from mulenet.privacy import (  # noqa: E402
    BANK_AUTH_ENV_VAR,
    TOKEN_ENV_VAR,
    TXN_MSG_TYPE,
    sign_message,
)
from scripts.init_banks import initialize_banking_databases  # noqa: E402

XGB_DIR = ROOT / "artifacts" / "xgb"


@pytest.fixture
def integrated_env(monkeypatch, tmp_path):
    token_keys = {"v1": secrets.token_hex(32)}
    auth_keys = {b: {"k1": secrets.token_hex(32)} for b in BANK_ORDER}
    analyst_secret = secrets.token_hex(32)
    auditor_secret = secrets.token_hex(32)
    viewer_secret = secrets.token_hex(32)
    monkeypatch.setenv(TOKEN_ENV_VAR, json.dumps(token_keys))
    monkeypatch.setenv(BANK_AUTH_ENV_VAR, json.dumps(auth_keys))
    monkeypatch.setenv(
        ANALYST_KEYS_ENV,
        json.dumps(
            {
                "analyst_01": {"role": "ANALYST", "secret": analyst_secret},
                "auditor_01": {"role": "AUDITOR", "secret": auditor_secret},
                "viewer_01": {"role": "VIEWER", "secret": viewer_secret},
            }
        ),
    )

    # Tiny CSV fixture carrying real synthetic-style bank-local opened_ts and kyc_score
    acc_csv = tmp_path / "accounts.csv"
    pd.DataFrame(
        [
            {"account_id": "HDFC0000001", "bank": "HDFC", "kind": "personal", "opened_ts": 1_700_000_000, "kyc_score": 0.42},
            {"account_id": "HDFC0000002", "bank": "HDFC", "kind": "merchant", "opened_ts": 1_700_000_000, "kyc_score": 0.91},
            {"account_id": "PYTM0000001", "bank": "PYTM", "kind": "personal", "opened_ts": 1_700_000_000, "kyc_score": 0.35},
            {"account_id": "ICIC0000001", "bank": "ICIC", "kind": "personal", "opened_ts": 1_700_000_000, "kyc_score": 0.55},
            {"account_id": "SBIN0000001", "bank": "SBIN", "kind": "personal", "opened_ts": 1_700_000_000, "kyc_score": 0.65},
        ]
    ).to_csv(acc_csv, index=False)

    data_dir = tmp_path / "primary"
    replay_dir = tmp_path / "replay"
    initialize_banking_databases(data_dir=data_dir, accounts_path=acc_csv, use_fixture_only=False)
    initialize_banking_databases(data_dir=replay_dir, use_fixture_only=True)

    saved = {
        name: getattr(app.state, name, None)
        for name in ("data_dir", "replay_dir", "mock_data_dir", "risk_provider", "restriction_adapter")
    }
    app.state.data_dir = data_dir
    app.state.replay_dir = replay_dir
    app.state.mock_data_dir = None
    app.state.risk_provider = ModelAndHubRiskProvider()
    app.state.restriction_adapter = SQLiteRestrictionAdapter()

    headers = {
        "analyst": {"Authorization": f"Bearer analyst_01:{analyst_secret}"},
        "auditor": {"Authorization": f"Bearer auditor_01:{auditor_secret}"},
        "viewer": {"Authorization": f"Bearer viewer_01:{viewer_secret}"},
    }
    with TestClient(app) as client:
        yield client, data_dir, replay_dir, headers
    for name, value in saved.items():
        setattr(app.state, name, value)


def _signed_txn(
    *,
    txn_id: str,
    src_bank: str = "HDFC",
    dst_bank: str = "PYTM",
    src_account: str = "HDFC0000001",
    dst_account: str = "PYTM0000001",
    amount_paise: int = 250_000,
    ts: int | None = None,
    nonce: str | None = None,
    idem_key: str | None = None,
) -> dict:
    now_ts = int(time.time()) if ts is None else ts
    payload = {
        "txn_id": txn_id,
        "src_bank": src_bank,
        "dst_bank": dst_bank,
        "src_account": src_account,
        "dst_account": dst_account,
        "amount_paise": amount_paise,
        "currency": "INR",
        "channel": "UPI",
        "ts": now_ts,
        "nonce": nonce or f"n_{txn_id}_{secrets.token_hex(4)}",
        "idempotency_key": idem_key or f"idem_{txn_id}",
        "auth_key_version": "k1",
    }
    payload["mac"] = sign_message(src_bank, TXN_MSG_TYPE, payload, key_version="k1")
    return payload


def _seed_settled_history(data_dir: Path, base_ts: int) -> None:
    auth_s = issue_internal_authority("SETTLE", "test seed history")
    for idx, (src_b, dst_b, src_a, dst_a, amt, dt) in enumerate(
        [
            ("HDFC", "HDFC", "HDFC0000002", "HDFC0000001", 300_000, -1000),
            ("HDFC", "PYTM", "HDFC0000001", "PYTM0000001", 280_000, -800),
            ("PYTM", "HDFC", "PYTM0000001", "HDFC0000001", 200_000, -600),
            ("HDFC", "PYTM", "HDFC0000001", "PYTM0000001", 190_000, -400),
        ],
        start=1,
    ):
        txn = f"SEED_HIST_{idx:03d}"
        from api.bank_service import ingest_transaction

        ingest_transaction(
            _signed_txn(
                txn_id=txn,
                src_bank=src_b,
                dst_bank=dst_b,
                src_account=src_a,
                dst_account=dst_a,
                amount_paise=amt,
                ts=base_ts + dt,
            ),
            data_dir=data_dir,
            now_ts=base_ts + dt,
        )
        settle_transaction(txn, src_b, authority=auth_s, data_dir=data_dir, now_ts=base_ts + dt + 5)


def test_dotenv_loader_populates_only_missing_vars(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\nTEST_A="alpha_value"\nTEST_B=\'beta_value\'\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("TEST_A", "already_set")
    monkeypatch.delenv("TEST_B", raising=False)
    loaded = load_local_env(dotenv_path=env_file, allow_in_pytest=True)
    assert loaded == ["TEST_B"]
    assert load_local_env(dotenv_path=env_file, allow_in_pytest=True) == []


def test_auth_me_and_role_enforcement(integrated_env):
    client, _, _, headers = integrated_env
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer analyst_01:" + "0" * 64}).status_code == 401
    assert client.get("/auth/me", headers=headers["viewer"]).status_code == 403

    for prefix in ("", "/api"):
        r_a = client.get(f"{prefix}/auth/me", headers=headers["analyst"])
        assert r_a.status_code == 200
        assert r_a.json()["authenticated_as"] == {"analyst_id": "analyst_01", "role": "ANALYST"}

        r_u = client.get(f"{prefix}/auth/me", headers=headers["auditor"])
        assert r_u.status_code == 200
        assert r_u.json()["authenticated_as"] == {"analyst_id": "auditor_01", "role": "AUDITOR"}

    # Auditor cannot trigger mutations
    assert client.post("/replay/start", json={"mode": "step"}, headers=headers["auditor"]).status_code == 403


def test_end_to_end_track_abc_with_real_xgb_provider_and_sqlite_restriction(integrated_env):
    assert (XGB_DIR / "xgb_HDFC.json").exists(), "Expected trained artifacts/xgb models"
    client, data_dir, _, headers = integrated_env
    now_ts = int(time.time())
    _seed_settled_history(data_dir, now_ts)

    # Bank-local DB has kyc_score/opened_ts; hub DB must never expose KYC/raw IDs
    hub_cols = {
        r[1]
        for r in get_hub_connection(data_dir).execute("PRAGMA table_info(risk_signals)").fetchall()
    }
    assert "kyc_score" not in hub_cols
    assert "opened_ts" not in hub_cols

    # 1. Ingest authenticated payment + run real XGBoost + persist signal + idempotent retry
    payload1 = _signed_txn(txn_id="E2E_LIVE_01", nonce="e2e_n1", idem_key="e2e_idem_1", ts=now_ts)
    payload2 = _signed_txn(txn_id="E2E_LIVE_01", nonce="e2e_n2", idem_key="e2e_idem_1", ts=now_ts)
    r1 = client.post("/transactions/ingest", json=payload1)
    assert r1.status_code == 200, r1.text
    b1 = r1.json()
    src_token = b1["src_account_token"]
    assert b1["assessment"]["available"] is True
    assert 0.0 <= b1["assessment"]["risk_score"] <= 1.0
    assert "kyc_score" not in b1["assessment"]["missing_features"]
    assert "account_age_days" not in b1["assessment"]["missing_features"]
    assert "age_at_first_txn_days" not in b1["assessment"]["missing_features"]
    assert b1["assessment"]["assessment_incomplete"] is True  # GraphSAGE & propagated absent
    assert b1["assessment"]["recommended_level"] == "PENDING_REVIEW"
    assert b1["assessment"]["simulated"] is False
    assert b1["assessment"].get("risk_signal_id") == "sig_E2E_LIVE_01"

    r2 = client.post("/transactions/ingest", json=payload2)
    assert r2.status_code == 200
    assert r2.json()["idempotent_replay"] is True

    hub = get_hub_connection(data_dir)
    try:
        sig_count = hub.execute(
            "SELECT COUNT(*) FROM risk_signals WHERE txn_id = 'E2E_LIVE_01'"
        ).fetchone()[0]
        assert sig_count == 1
    finally:
        hub.close()

    # 2. Explain endpoint exposes local SHAP drivers only to authorized analyst/auditor
    exp = client.get(f"/accounts/{src_token}/explain?bank_id=HDFC", headers=headers["auditor"])
    assert exp.status_code == 200
    assert exp.json()["shap_available"] is True
    assert "HDFC0000001" not in exp.text

    # 3. Track C policy evaluation on real ModelAndHubRiskProvider caps high incomplete local risk at VERIFY
    eval_req = {
        "seed_txn_id": "SEED_HIST_003",
        "start_ts": now_ts - 600 + 5,
        "as_of_ts": now_ts,
        "data_context": "PRIMARY_SYNTHETIC",
        "operation_id": str(uuid.uuid4()),
        "legitimate_activity_indicators": [],
    }
    ev_resp = client.post(
        f"/interventions/{src_token}/evaluate",
        json=eval_req,
        headers=headers["analyst"],
    )
    assert ev_resp.status_code == 200, ev_resp.text
    ev = ev_resp.json()
    assert ev["local_model_risk"] is not None
    assert ev["propagated_risk"] is None
    assert ev["recommended_level"] in ("MONITOR", "VERIFY")
    assert ev["recommended_level"] not in ("RESTRICT", "RECOMMEND_LIEN")

    # 4. Concrete SQLiteRestrictionAdapter enforces and releases restrictions atomically with audit logs
    case_restrict, _ = create_case(
        {
            "account_token": src_token,
            "bank_id": "HDFC",
            "seed_txn_id": "SEED_HIST_003",
            "recommended_level": "RESTRICT",
            "enforced_level": "NONE",
            "workflow_state": "PENDING_ANALYST_AUTH",
            "reason_codes": ["RAPID_FORWARDING"],
            "evidence_refs": ["signal:sig_E2E_LIVE_01"],
            "amount_mode": "UNAVAILABLE",
            "score_provenance": {"model_name": "per-bank-xgboost", "model_version": "bank-HDFC-v1"},
            "data_context": "PRIMARY_SYNTHETIC",
            "synthetic_data_mode": "LIVE_SYNTHETIC",
        },
        operation_id="case-restr-1",
        actor_id="analyst_01",
        data_dir=data_dir,
    )
    app_resp = client.post(
        f"/interventions/{case_restrict['case_id']}/decision",
        json={
            "decision": "APPROVE",
            "expected_version": case_restrict["version"],
            "operation_id": str(uuid.uuid4()),
            "reason_code": "RAPID_FORWARDING",
            "data_context": "PRIMARY_SYNTHETIC",
        },
        headers=headers["analyst"],
    )
    assert app_resp.status_code == 200, app_resp.text
    assert app_resp.json()["enforcement_status"] == "CONFIRMED"
    assert app_resp.json()["case"]["workflow_state"] == "ENFORCED"

    # Attempted settlement while restricted MUST fail
    with pytest.raises(LedgerError) as exc_info:
        settle_transaction(
            "E2E_LIVE_01",
            "HDFC",
            authority=issue_internal_authority("SETTLE", "test blocked by restriction"),
            data_dir=data_dir,
            now_ts=now_ts + 1,
        )
    assert exc_info.value.code == "ERR_ACCOUNT_RESTRICTED"

    # Unrelated case cannot release lock
    other_case, _ = create_case(
        {
            "account_token": src_token,
            "bank_id": "HDFC",
            "seed_txn_id": "SEED_HIST_003",
            "recommended_level": "RESTRICT",
            "enforced_level": "ACCOUNT_RESTRICTION",
            "workflow_state": "ENFORCEMENT_PENDING",
            "reason_codes": ["RAPID_FORWARDING"],
            "evidence_refs": ["signal:sig_E2E_LIVE_01"],
            "amount_mode": "UNAVAILABLE",
            "score_provenance": {"model_name": "per-bank-xgboost", "model_version": "bank-HDFC-v1"},
            "data_context": "PRIMARY_SYNTHETIC",
            "synthetic_data_mode": "LIVE_SYNTHETIC",
        },
        operation_id="case-restr-other",
        actor_id="analyst_01",
        data_dir=data_dir,
    )
    other_rel = client.post(
        f"/interventions/{other_case['case_id']}/decision",
        json={
            "decision": "RELEASE",
            "expected_version": other_case["version"],
            "operation_id": str(uuid.uuid4()),
            "reason_code": "VERIFIED_LEGITIMATE_ACTIVITY",
            "data_context": "PRIMARY_SYNTHETIC",
        },
        headers=headers["analyst"],
    )
    assert other_rel.status_code == 200
    assert other_rel.json()["enforcement_status"] == "ENFORCEMENT_FAILED"

    # Owning case releases restriction cleanly -> ledger settlement succeeds
    rel_resp = client.post(
        f"/interventions/{case_restrict['case_id']}/decision",
        json={
            "decision": "RELEASE",
            "expected_version": app_resp.json()["case"]["version"],
            "operation_id": str(uuid.uuid4()),
            "reason_code": "VERIFIED_LEGITIMATE_ACTIVITY",
            "data_context": "PRIMARY_SYNTHETIC",
        },
        headers=headers["analyst"],
    )
    assert rel_resp.status_code == 200, rel_resp.text
    assert rel_resp.json()["enforcement_status"] == "CONFIRMED"
    assert rel_resp.json()["case"]["workflow_state"] == "RELEASED"

    settled = settle_transaction(
        "E2E_LIVE_01",
        "HDFC",
        authority=issue_internal_authority("SETTLE", "post release settlement"),
        data_dir=data_dir,
        now_ts=now_ts + 2,
    )
    assert settled["status"] == "SETTLED"

    # Audit chain verifies cleanly after all operations
    audit_resp = client.get("/audit?verify_chain=true", headers=headers["auditor"])
    assert audit_resp.status_code == 200
    assert audit_resp.json()["chain_valid"] is True


def test_replay_step_includes_timestamp_and_persists_signal(integrated_env):
    _, _, replay_dir, _ = integrated_env
    res = run_replay(AnalystIdentity("analyst_01", "ANALYST"), mode="step", replay_dir=replay_dir)
    step1 = res["events_processed"][0]
    assert isinstance(step1["ts"], int)
    assert step1["status"] == "VALIDATED_PENDING_PROCESSING"
    hub = get_hub_connection(replay_dir)
    try:
        assert verify_audit_chain(hub)["chain_valid"] is True
        if step1["assessment"]["available"]:
            sig = hub.execute(
                "SELECT txn_id, data_context FROM risk_signals WHERE txn_id = ?",
                (step1["txn_id"],),
            ).fetchone()
            assert sig is not None
            assert sig["data_context"] == "ISOLATED_REPLAY"
    finally:
        hub.close()


def test_benchmark_reports_nonzero_fedavg_and_rebuilt_dashboard_serves_five_tab_title(integrated_env):
    client, _, _, _ = integrated_env
    r = client.get("/benchmarks")
    assert r.status_code == 200
    body = r.json()
    proto = body["protocol"]
    assert proto["fedavg_rounds_completed"] > 0
    assert proto["fedavg_client_updates"] > 0
    assert proto["fedavg_records_exchanged"] == 0
    assert proto["fedavg_training_status"] == "COMPLETED"
    assert body["funds_intercepted_pct"] is None

    dist_index = ROOT / "dashboard" / "dist" / "index.html"
    assert dist_index.exists()
    html = dist_index.read_text(encoding="utf-8")
    assert "<title>MuleNet</title>" in html
    assert client.get("/").status_code == 200
