"""
Focused integration tests for live gateway behavioural monitoring rules and the
customer concern -> bank review disposition -> Money Passport synchronization workflow.
"""

from __future__ import annotations

import json
import secrets
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from api.main import app as core_app  # noqa: E402
from demo_gateway.app import create_gateway_app  # noqa: E402
from demo_gateway.config import GatewaySettings  # noqa: E402
from scripts.init_banks import initialize_banking_databases  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _RunningServer:
    def __init__(self, app, port: int) -> None:
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.time() + 10.0
        while not self.server.started and time.time() < deadline:
            time.sleep(0.05)
        if not self.server.started:
            raise RuntimeError("Server failed to start within 10s.")
        return self

    def __exit__(self, *_args):
        self.server.should_exit = True
        self.thread.join(timeout=5.0)


@pytest.fixture
def monitoring_stack(monkeypatch, tmp_path):
    token_keys = {"v1": secrets.token_hex(32)}
    bank_keys = {b: {"k1": secrets.token_hex(32)} for b in ("HDFC", "ICIC", "PYTM", "SBIN")}
    analyst_secret = secrets.token_hex(32)
    analyst_keys = {"analyst_mon": {"role": "ANALYST", "secret": analyst_secret}}
    operator_secret = secrets.token_hex(24)

    data_dir = tmp_path / "banking"
    replay_dir = tmp_path / "replay"

    monkeypatch.setenv("MULETRACE_TOKEN_KEYS", json.dumps(token_keys))
    monkeypatch.setenv("MULETRACE_BANK_AUTH_KEYS", json.dumps(bank_keys))
    monkeypatch.setenv("MULETRACE_ANALYST_KEYS", json.dumps(analyst_keys))
    monkeypatch.setenv("MULETRACE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("MULETRACE_REPLAY_DIR", str(replay_dir))
    monkeypatch.setenv("MULETRACE_DEMO_OPERATOR_TOKEN", operator_secret)

    initialize_banking_databases(data_dir=data_dir, use_fixture_only=True)

    prev_data_dir = getattr(core_app.state, "data_dir", None)
    prev_replay_dir = getattr(core_app.state, "replay_dir", None)
    core_app.state.data_dir = data_dir
    core_app.state.replay_dir = replay_dir

    core_port = _free_port()
    gw_port = _free_port()
    settings = GatewaySettings(
        core_api_url=f"http://127.0.0.1:{core_port}",
        host="127.0.0.1",
        port=gw_port,
        operator_token=operator_secret,
        operator_token_ephemeral=False,
        session_ttl_sec=1800,
        pair_code_ttl_sec=180,
        max_body_bytes=16384,
        rate_limit_rpm=400,
        pair_entry_path="/",
        allowed_dev_origins=frozenset({f"http://127.0.0.1:{gw_port}", f"http://localhost:{gw_port}"}),
        pairing_mode="local_only",
    )
    gw_app = create_gateway_app(settings=settings, serve_dist=False)

    try:
        with _RunningServer(core_app, core_port), _RunningServer(gw_app, gw_port):
            yield {
                "gw_app": gw_app,
                "gw_url": f"http://127.0.0.1:{gw_port}",
                "operator_secret": operator_secret,
            }
    finally:
        core_app.state.data_dir = prev_data_dir
        core_app.state.replay_dir = prev_replay_dir


def _op_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "operator"}


def _cust_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "customer"}


def _setup_paired_session(op: httpx.Client, phone: httpx.Client, op_secret: str) -> str:
    assert op.post("/demo/v1/operator/login", json={"operator_token": op_secret}, headers=_op_headers()).status_code == 200
    created = op.post("/demo/v1/sessions", json={"persona_id": "payer_hdfc_01"}, headers=_op_headers())
    assert created.status_code == 200
    sbody = created.json()
    paired = phone.post("/demo/v1/pair", json={"code": sbody["pairing_code"]}, headers=_cust_headers())
    assert paired.status_code == 200
    return sbody["session_id"]


def test_normal_payment_and_high_value_rule_and_retry_exclusion(monitoring_stack):
    gw = monitoring_stack["gw_url"]
    with httpx.Client(base_url=gw, timeout=15.0) as op, httpx.Client(base_url=gw, timeout=15.0) as phone:
        sid = _setup_paired_session(op, phone, monitoring_stack["operator_secret"])

        # Security demo transactions do not enter customer payments or inflate monitoring counts
        for kind in ("VALID", "TAMPER"):
            sec = op.post(
                "/demo/v1/security-demo",
                json={"kind": kind, "operation_id": str(uuid.uuid4())},
                headers=_op_headers(),
            )
            assert sec.status_code == 200

        # 1. Normal ₹1,500 payment -> accepted, zero behavioural rules triggered
        normal_op = str(uuid.uuid4())
        p1 = phone.post(
            "/demo/v1/payments",
            json={"recipient_id": "rcpt_pytm_merchant", "amount_paise": 150_000, "operation_id": normal_op},
            headers=_cust_headers(),
        )
        assert p1.status_code == 200
        b1 = p1.json()
        assert b1["status"] == "VALIDATED_PENDING_PROCESSING"
        assert b1["behavioural_rules"] == []
        assert b1["behavioural_alert"] is None
        assert b1["assessment"]["available"] is False  # model evidence never fabricated

        # 2. Duplicate retry of normal payment must NOT add another distinct payment or trigger velocity
        for _ in range(2):
            retry = phone.post(
                "/demo/v1/payments",
                json={"recipient_id": "rcpt_pytm_merchant", "amount_paise": 150_000, "operation_id": normal_op},
                headers=_cust_headers(),
            )
            assert retry.status_code == 200
            assert retry.json()["idempotent_replay"] is True
            assert retry.json()["behavioural_rules"] == []

        # 3. Invalid negative/out-of-range request fails validation -> never counted
        bad = phone.post(
            "/demo/v1/payments",
            json={"recipient_id": "rcpt_pytm_merchant", "amount_paise": 10, "operation_id": str(uuid.uuid4())},
            headers=_cust_headers(),
        )
        assert bad.status_code == 422

        # 4. ₹1,00,000 high-value payment -> triggers HIGH_VALUE_PAYMENT with RULE_BASED provenance
        p2 = phone.post(
            "/demo/v1/payments",
            json={"recipient_id": "rcpt_pytm_merchant", "amount_paise": 10_000_000, "operation_id": str(uuid.uuid4())},
            headers=_cust_headers(),
        )
        assert p2.status_code == 200
        b2 = p2.json()
        assert [r["rule_id"] for r in b2["behavioural_rules"]] == ["HIGH_VALUE_PAYMENT"]
        assert b2["behavioural_rules"][0]["evidence_source"] == "RULE_BASED"
        assert b2["behavioural_rules"][0]["observed_amount_paise"] == 10_000_000
        assert b2["review_notice"]["severity"] == "REVIEW"
        assert b2["review_notice"]["evidence_source"] == "RULE_BASED"
        assert b2["assessment"]["available"] is False  # ML model evidence still separated

        events = op.get(f"/demo/v1/events?after=0&session_id={sid}", headers=_op_headers()).json()["events"]
        rule_events = [ev for ev in events if ev["event_type"] == "BEHAVIOURAL_RULE_ALERT"]
        assert len(rule_events) == 1
        assert rule_events[0]["evidence_source"] == "RULE_BASED"
        assert rule_events[0]["payment_id"] == b2["payment_id"]


def test_rapid_velocity_cumulative_spend_and_concern_bank_review_workflow(monitoring_stack):
    gw = monitoring_stack["gw_url"]
    with (
        httpx.Client(base_url=gw, timeout=15.0) as op,
        httpx.Client(base_url=gw, timeout=15.0) as phone,
        httpx.Client(base_url=gw, timeout=15.0) as anon,
    ):
        sid = _setup_paired_session(op, phone, monitoring_stack["operator_secret"])

        # Three distinct rapid ₹1,00,000 payments within 60s ->
        # #1 & #2 trigger HIGH_VALUE_PAYMENT; #3 triggers HIGH_VALUE_PAYMENT + HIGH_VELOCITY_PAYMENTS + CUMULATIVE_HIGH_VALUE
        payment_ids = []
        for idx in range(3):
            res = phone.post(
                "/demo/v1/payments",
                json={"recipient_id": "rcpt_icic_merchant", "amount_paise": 10_000_000, "operation_id": str(uuid.uuid4())},
                headers=_cust_headers(),
            )
            assert res.status_code == 200
            body = res.json()
            payment_ids.append(body["payment_id"])
            rule_ids = {r["rule_id"] for r in body["behavioural_rules"]}
            if idx < 2:
                assert rule_ids == {"HIGH_VALUE_PAYMENT"}
            else:
                assert rule_ids == {"HIGH_VALUE_PAYMENT", "HIGH_VELOCITY_PAYMENTS", "CUMULATIVE_HIGH_VALUE"}
                vel_rule = next(r for r in body["behavioural_rules"] if r["rule_id"] == "HIGH_VELOCITY_PAYMENTS")
                cum_rule = next(r for r in body["behavioural_rules"] if r["rule_id"] == "CUMULATIVE_HIGH_VALUE")
                assert vel_rule["observed_count"] == 3
                assert vel_rule["window_sec"] == 60
                assert cum_rule["observed_amount_paise"] == 30_000_000
                assert cum_rule["window_sec"] == 300

        target_pid = payment_ids[-1]

        # Customer submits CONCERN on the flagged 3rd payment
        cust_resp = phone.post(
            f"/demo/v1/payments/{target_pid}/response",
            json={"response": "CONCERN", "operation_id": str(uuid.uuid4())},
            headers=_cust_headers(),
        )
        assert cust_resp.status_code == 200

        # Bank dashboard sees open concern requiring review
        bank_pays = op.get(f"/demo/v1/payments?session_id={sid}", headers=_op_headers()).json()["payments"]
        target_bank_pay = next(p for p in bank_pays if p["payment_id"] == target_pid)
        assert target_bank_pay["concern_review_required"] is True
        assert target_bank_pay["customer_response"]["response"] == "CONCERN"
        assert target_bank_pay["gateway_review"] is None

        # Unauthorized / customer / LAN operator review actions MUST be rejected
        rev_op = str(uuid.uuid4())
        assert anon.post(
            f"/demo/v1/payments/{target_pid}/review",
            json={"disposition": "ACKNOWLEDGED", "note": "Unauth", "operation_id": rev_op},
            headers=_op_headers(),
        ).status_code == 401
        assert phone.post(
            f"/demo/v1/payments/{target_pid}/review",
            json={"disposition": "ACKNOWLEDGED", "note": "Cust", "operation_id": rev_op},
            headers=_cust_headers(),
        ).status_code == 401
        lan_client = TestClient(monitoring_stack["gw_app"], client=("192.168.1.99", 51111))
        assert lan_client.post(
            f"/demo/v1/payments/{target_pid}/review",
            json={"disposition": "ACKNOWLEDGED", "note": "LAN", "operation_id": rev_op},
            headers=_op_headers(),
        ).status_code == 403

        # Authenticated operator acknowledges the concern -> Money Passport & bank sync
        rev = op.post(
            f"/demo/v1/payments/{target_pid}/review?session_id={sid}",
            json={
                "disposition": "ACKNOWLEDGED",
                "note": "Called payer profile in demo review",
                "operation_id": rev_op,
            },
            headers=_op_headers(),
        )
        assert rev.status_code == 200
        rev_body = rev.json()
        assert rev_body["ledger_effect"] == "NONE"
        assert rev_body["gateway_review"]["status"] == "ACKNOWLEDGED"
        assert rev_body["gateway_review"]["core_intervention_supported"] is False
        assert rev_body["gateway_review"]["record_scope"] == "GATEWAY_REVIEW_RECORD"

        # Conflict rejected if same operation_id used with a different disposition
        conflict = op.post(
            f"/demo/v1/payments/{target_pid}/review?session_id={sid}",
            json={"disposition": "CLEARED_NO_ACTION", "note": "Conflict", "operation_id": rev_op},
            headers=_op_headers(),
        )
        assert conflict.status_code == 409

        # Customer Money Passport sees the synchronized bank review disposition & events
        passport = phone.get(f"/demo/v1/payments/{target_pid}", headers=_cust_headers()).json()
        assert passport["gateway_review"]["status"] == "ACKNOWLEDGED"
        assert passport["gateway_review"]["note"] == "Called payer profile in demo review"
        assert passport["concern_review_required"] is False
        assert any(ev["event_type"] == "BANK_REVIEW_UPDATED" for ev in passport["events"])
        assert len(passport["behavioural_rules"]) == 3

        # Security demo & Scenario SCN-06 continue working cleanly alongside monitoring
        sec_retry = op.post(
            "/demo/v1/security-demo",
            json={"kind": "RETRY", "operation_id": str(uuid.uuid4())},
            headers=_op_headers(),
        )
        assert sec_retry.status_code == 200
        assert sec_retry.json()["duplicate_created"] is False

        scn6 = op.get("/demo/v1/scenarios/SCN-06", headers=_op_headers())
        assert scn6.status_code == 200
