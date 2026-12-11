"""
Comprehensive Issue #1 completion tests:
- Real HTTP integration against isolated initialized SQLite DB + real FastAPI core backend
  + real XGBoost models (artifacts/xgb) + real demo_gateway over loopback TCP
- Idempotency, concurrency, timeout reconciliation, ML assessment availability/unavailability
- Customer responses, role-aware redaction, polling 429 Retry-After, and all 4 security demos
"""

from __future__ import annotations

import json
import secrets
import socket
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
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
from demo_gateway.core_client import CoreApiError  # noqa: E402
from demo_gateway.session_store import DemoSessionStore  # noqa: E402
from scripts.init_banks import initialize_banking_databases  # noqa: E402
from tests_gateway.test_stage1_gateway import _decode_qr_svg  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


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
            raise RuntimeError("Uvicorn server failed to start in time.")
        return self

    def __exit__(self, *_args):
        self.server.should_exit = True
        self.thread.join(timeout=5.0)


@pytest.fixture
def isolated_real_stack(monkeypatch, tmp_path):
    """
    Boot real core backend + real demo_gateway on ephemeral loopback ports against
    an isolated temporary SQLite banking database initialized from repository datasets.
    """
    token_keys = {"v1": secrets.token_hex(32)}
    bank_keys = {b: {"k1": secrets.token_hex(32)} for b in ("HDFC", "ICIC", "PYTM", "SBIN")}
    analyst_secret = secrets.token_hex(32)
    analyst_keys = {"analyst_01": {"role": "ANALYST", "secret": analyst_secret}}
    operator_secret = secrets.token_hex(24)

    data_dir = tmp_path / "banking"
    replay_dir = tmp_path / "replay"

    monkeypatch.setenv("MULETRACE_TOKEN_KEYS", json.dumps(token_keys))
    monkeypatch.setenv("MULETRACE_BANK_AUTH_KEYS", json.dumps(bank_keys))
    monkeypatch.setenv("MULETRACE_ANALYST_KEYS", json.dumps(analyst_keys))
    monkeypatch.setenv("MULETRACE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("MULETRACE_REPLAY_DIR", str(replay_dir))
    monkeypatch.setenv("MULETRACE_XGB_MODEL_DIR", str(ROOT / "artifacts" / "xgb"))
    monkeypatch.setenv("MULETRACE_DEMO_OPERATOR_TOKEN", operator_secret)

    # Seed isolated DB with real dataset accounts (HDFC0007545 has >=3 historical txs)
    # plus fixture-starter accounts so both scored and low-history flows can be verified.
    initialize_banking_databases(data_dir=data_dir, use_fixture_only=False, tx_limit=2000)
    initialize_banking_databases(data_dir=data_dir, use_fixture_only=True)

    prev_data_dir = getattr(core_app.state, "data_dir", None)
    prev_replay_dir = getattr(core_app.state, "replay_dir", None)
    core_app.state.data_dir = data_dir
    core_app.state.replay_dir = replay_dir

    core_port = _free_port()
    gw_port = _free_port()
    monkeypatch.setenv("MULETRACE_LAN_ORIGIN", f"http://192.168.1.42:{gw_port}")

    settings = GatewaySettings(
        core_api_url=f"http://127.0.0.1:{core_port}",
        host="127.0.0.1",
        port=gw_port,
        operator_token=operator_secret,
        operator_token_ephemeral=False,
        session_ttl_sec=1800,
        pair_code_ttl_sec=180,
        max_body_bytes=16384,
        rate_limit_rpm=200,
        pair_entry_path="/mobile",
        allowed_dev_origins=frozenset({f"http://127.0.0.1:{gw_port}", f"http://localhost:{gw_port}"}),
    )
    gw_app = create_gateway_app(settings=settings, serve_dist=False)

    try:
        with _RunningServer(core_app, core_port), _RunningServer(gw_app, gw_port):
            yield {
                "core_url": f"http://127.0.0.1:{core_port}",
                "gw_url": f"http://127.0.0.1:{gw_port}",
                "operator_secret": operator_secret,
                "data_dir": data_dir,
            }
    finally:
        core_app.state.data_dir = prev_data_dir
        core_app.state.replay_dir = prev_replay_dir


def test_real_http_end_to_end_payment_passport_explain_analytics_and_security_demos(isolated_real_stack):
    gw_url = isolated_real_stack["gw_url"]
    op_secret = isolated_real_stack["operator_secret"]

    with (
        httpx.Client(base_url=gw_url, timeout=10.0) as op,
        httpx.Client(base_url=gw_url, timeout=10.0) as phone,
    ):
        # 1. Compiled mobile entry is served by gateway
        mob = phone.get("/mobile/")
        assert mob.status_code == 200
        assert "mulepay-mobile-root" in mob.text

        # 2. Operator logs in on loopback & creates session with history-backed scored payer
        assert op.post(
            "/demo/v1/operator/login",
            json={"operator_token": op_secret},
            headers={"X-Requested-With": "MuleTraceDemo"},
        ).status_code == 200

        created = op.post(
            "/demo/v1/sessions",
            json={"persona_id": "payer_hdfc_scored"},
            headers={"X-Requested-With": "MuleTraceDemo"},
        )
        assert created.status_code == 200
        sess_body = created.json()
        assert sess_body["pairing_url"].startswith("http://192.168.1.42:")
        assert "/mobile/#/pair?code=" in sess_body["pairing_url"]
        assert _decode_qr_svg(sess_body["pairing_qr_svg"]) == sess_body["pairing_url"]

        # 3. Phone pairs using one-time code
        paired = phone.post(
            "/demo/v1/pair",
            json={"code": sess_body["pairing_code"]},
            headers={"X-Requested-With": "MuleTraceDemo"},
        )
        assert paired.status_code == 200
        assert paired.json()["active_persona"]["id"] == "payer_hdfc_scored"

        # 4. Customer submits real signed payment via gateway -> core backend
        op_id = str(uuid.uuid4())
        pay_res = phone.post(
            "/demo/v1/payments",
            json={
                "recipient_id": "rcpt_pytm_merchant",
                "amount_paise": 250000,
                "operation_id": op_id,
            },
            headers={"X-Requested-With": "MuleTraceDemo"},
        )
        assert pay_res.status_code == 200
        pay = pay_res.json()
        assert pay["status"] == "VALIDATED_PENDING_PROCESSING"
        assert pay["amount_paise"] == 250000
        assert pay["src_bank"] == "HDFC"
        assert pay["dst_bank"] == "PYTM"
        assert pay["txn_id"].startswith("PAY_")
        # Phone must not see account tokens or raw account IDs
        assert "src_account_token" not in pay
        assert "HDFC0007545" not in pay_res.text

        # Actual XGBoost assessment from artifacts/xgb + HDFC0007545 completed history
        assess = pay["assessment"]
        assert assess["available"] is True
        assert isinstance(assess["risk_score"], float)
        assert assess["history_count"] >= 2
        assert isinstance(assess["approved_reason_codes"], list)

        # 5. Money Passport consistency + ordered events
        passport = phone.get(f"/demo/v1/payments/{pay['payment_id']}")
        assert passport.status_code == 200
        p_detail = passport.json()
        assert p_detail["txn_id"] == pay["txn_id"]
        assert [ev["event_type"] for ev in p_detail["events"]] == [
            "PAYMENT_REQUESTED",
            "PAYMENT_ACCEPTED",
            "ASSESSMENT_AVAILABLE",
            "REVIEW_NOTICE",
        ]

        # 6. Customer response synchronizes to operator feed
        resp_op_id = str(uuid.uuid4())
        cust_resp = phone.post(
            f"/demo/v1/payments/{pay['payment_id']}/response",
            json={"operation_id": resp_op_id, "response": "CONCERN"},
            headers={"X-Requested-With": "MuleTraceDemo"},
        )
        assert cust_resp.status_code == 200
        assert cust_resp.json()["ledger_effect"] == "NONE"

        op_events = op.get("/demo/v1/events?after=0").json()["events"]
        assert op_events[-1]["event_type"] == "CUSTOMER_RESPONSE"
        assert op_events[-1]["status"] == "CONCERN"
        assert op_events[-1]["payment_id"] == pay["payment_id"]

        # Operator payments view includes tokens; explainPayment works without raw account IDs
        op_pay = op.get(f"/demo/v1/payments/{pay['payment_id']}").json()
        assert op_pay["src_account_token"].startswith("tok_")

        explain_res = op.get(f"/demo/v1/explain/{pay['payment_id']}")
        assert explain_res.status_code == 200
        explain = explain_res.json()
        assert explain["available"] is True
        assert explain["bank_id"] == "HDFC"
        assert "HDFC0007545" not in explain_res.text

        # 7. Bank summary & analytics operator endpoints
        summary_res = op.get("/demo/v1/bank-summary")
        assert summary_res.status_code == 200
        summary = summary_res.json()
        assert set(summary["banks"].keys()) == {"HDFC", "ICIC", "PYTM", "SBIN"}
        assert summary["banks"]["HDFC"]["available"] is True
        assert summary["banks"]["HDFC"]["transactions_count"] > 0

        analytics_res = op.get("/demo/v1/analytics")
        assert analytics_res.status_code == 200
        analytics = analytics_res.json()
        assert analytics["b4_benchmark"]["available"] is True
        assert len(analytics["b4_benchmark"]["data"]["results"]) == 4

        # 8. All four real security demonstrations against core backend
        for kind, expected_status, expected_outcome in (
            ("VALID", 200, "ACCEPTED_PENDING"),
            ("TAMPER", 401, "REJECTED_AS_EXPECTED"),
            ("REPLAY", 409, "REPLAY_REJECTED_AS_EXPECTED"),
            ("RETRY", 200, "IDEMPOTENT_RETRY_MATCHED"),
        ):
            sec = op.post(
                "/demo/v1/security-demo",
                json={"kind": kind, "operation_id": str(uuid.uuid4())},
                headers={"X-Requested-With": "MuleTraceDemo"},
            )
            assert sec.status_code == 200
            sec_body = sec.json()
            assert sec_body["final_http_status"] == expected_status
            assert sec_body["outcome"] == expected_outcome
            assert sec_body["duplicate_created"] is False
            assert "mac" not in sec_body

        # Security demos must NOT pollute customer payment history
        cust_payments = phone.get("/demo/v1/payments").json()
        assert cust_payments["count"] == 1

        # 9. Low-history starter persona produces genuine ASSESSMENT_UNAVAILABLE
        s_low = op.post(
            "/demo/v1/sessions",
            json={"persona_id": "payer_hdfc_01"},
            headers={"X-Requested-With": "MuleTraceDemo"},
        ).json()
        with httpx.Client(base_url=gw_url, timeout=10.0) as phone2:
            assert phone2.post(
                "/demo/v1/pair",
                json={"code": s_low["pairing_code"]},
                headers={"X-Requested-With": "MuleTraceDemo"},
            ).status_code == 200
            low_pay = phone2.post(
                "/demo/v1/payments",
                json={
                    "recipient_id": "rcpt_icic_01",
                    "amount_paise": 50000,
                    "operation_id": str(uuid.uuid4()),
                },
                headers={"X-Requested-With": "MuleTraceDemo"},
            ).json()
            assert low_pay["assessment"]["available"] is False
            assert low_pay["assessment"]["unavailable_reason"] == "insufficient_completed_history"
            assert low_pay["assessment"]["risk_score"] is None
            assert low_pay["review_notice"]["evidence_source"] == "UNAVAILABLE"


# ---------------------------------------------------------------------------
# Controlled Edge-Case, Concurrency, Timeout & Security Isolation Tests
# ---------------------------------------------------------------------------


class _FakeCoreClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.mode = "accept"
        self.delay_sec = 0.0
        self.seen_nonces: set[str] = set()
        self.idempotency_cache: dict[str, dict] = {}
        self.lock = threading.Lock()

    def health(self):
        return {"ready": True, "error": None}

    def overview(self):
        raise CoreApiError("CORE_HTTP_503", 503, "Overview artifacts not loaded")

    def benchmarks(self):
        return {"results": [{"model": "per_bank_xgboost"}]}

    def bank_status(self, bank_code: str):
        return {
            "bank_code": bank_code,
            "accounts_count": 3,
            "transactions_count": 1,
            "status_counts": {"HISTORICAL_SEED": 1},
            "total_held_paise": 0,
            "synthetic_prototype": True,
        }

    def explain_account(self, account_token: str, bank_id: str):
        return {
            "available": False,
            "assessment_incomplete": True,
            "bank_id": bank_id,
            "account_token": account_token,
            "unavailable_reason": "insufficient_completed_history",
        }

    def ingest_transaction(self, signed_payload: dict):
        if self.delay_sec:
            time.sleep(self.delay_sec)
        with self.lock:
            self.calls.append(dict(signed_payload))
            if self.mode == "timeout_once":
                self.mode = "accept"
                raise CoreApiError(
                    "CORE_TIMEOUT",
                    504,
                    "Core banking ingestion timed out; reconcile using same operation_id.",
                    retryable=True,
                )
            if self.mode == "reject":
                raise CoreApiError("ERR_INVALID_MAC", 401, "Bank HMAC authentication failed.", retryable=False)

            nonce = signed_payload["nonce"]
            if nonce in self.seen_nonces:
                raise CoreApiError("ERR_REPLAY_NONCE", 409, "Nonce already consumed.", retryable=False)
            self.seen_nonces.add(nonce)

            idem = signed_payload["idempotency_key"]
            if idem in self.idempotency_cache:
                cached = dict(self.idempotency_cache[idem])
                cached["idempotent_replay"] = True
                return cached

            res = {
                "txn_id": signed_payload["txn_id"],
                "status": "VALIDATED_PENDING_PROCESSING",
                "idempotent_replay": False,
                "amount_paise": signed_payload["amount_paise"],
                "currency": "INR",
                "src_bank": signed_payload["src_bank"],
                "dst_bank": signed_payload["dst_bank"],
                "src_account_token": "tok_v1_aaaaaaaaaaaaaaaaaaaaaaaa",
                "dst_account_token": "tok_v1_bbbbbbbbbbbbbbbbbbbbbbbb",
                "token_version": "v1",
                "ts": signed_payload["ts"],
                "audit_event_id": "aud_1",
                "assessment": {
                    "available": False,
                    "assessment_incomplete": True,
                    "risk_score": None,
                    "history_count": 1,
                    "feature_coverage": 0.5,
                    "approved_reason_codes": [],
                    "unavailable_reason": "insufficient_completed_history",
                    "recommended_level": "PENDING_REVIEW",
                },
            }
            self.idempotency_cache[idem] = res
            return res


@pytest.fixture
def controlled_gateway(monkeypatch):
    token_keys = {"v1": secrets.token_hex(32)}
    bank_keys = {b: {"k1": secrets.token_hex(32)} for b in ("HDFC", "ICIC", "PYTM", "SBIN")}
    monkeypatch.setenv("MULETRACE_TOKEN_KEYS", json.dumps(token_keys))
    monkeypatch.setenv("MULETRACE_BANK_AUTH_KEYS", json.dumps(bank_keys))
    monkeypatch.setenv("MULETRACE_LAN_ORIGIN", "http://192.168.1.42:8001")

    op_secret = secrets.token_hex(24)
    settings = GatewaySettings(
        core_api_url="http://127.0.0.1:8000",
        host="0.0.0.0",
        port=8001,
        operator_token=op_secret,
        operator_token_ephemeral=False,
        session_ttl_sec=1800,
        pair_code_ttl_sec=180,
        max_body_bytes=16384,
        rate_limit_rpm=30,
        pair_entry_path="/mobile",
        allowed_dev_origins=frozenset({"http://127.0.0.1:8001"}),
    )
    fake_core = _FakeCoreClient()
    store = DemoSessionStore()
    app = create_gateway_app(settings=settings, store=store, core_client=fake_core, serve_dist=False)

    op = TestClient(app, client=("127.0.0.1", 50001))
    phone = TestClient(app, client=("192.168.1.50", 50002))
    other_phone = TestClient(app, client=("192.168.1.51", 50003))

    op.post(
        "/demo/v1/operator/login",
        json={"operator_token": op_secret},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    s1 = op.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_hdfc_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()
    phone.post("/demo/v1/pair", json={"code": s1["pairing_code"]})

    return app, fake_core, store, op_secret, op, phone, other_phone, s1


def test_validation_unauth_cross_session_and_operator_lan_rejection(controlled_gateway):
    app, _, _, op_secret, op, phone, other_phone, s1 = controlled_gateway

    # Unauthenticated payment rejected
    unauth = other_phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "rcpt_pytm_01", "amount_paise": 50000, "operation_id": str(uuid.uuid4())},
    )
    assert unauth.status_code == 401

    # Invalid amount & invalid recipient
    bad_amt = phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "rcpt_pytm_01", "amount_paise": -100, "operation_id": str(uuid.uuid4())},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert bad_amt.status_code == 422

    bad_rcpt = phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "not_allowed", "amount_paise": 50000, "operation_id": str(uuid.uuid4())},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert bad_rcpt.status_code == 400
    assert bad_rcpt.json()["code"] == "ERR_INVALID_RECIPIENT"

    # Cross-session payment & Passport isolation
    s2 = op.post(
        "/demo/v1/sessions",
        json={"persona_id": "payer_pytm_01"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()
    other_phone.post("/demo/v1/pair", json={"code": s2["pairing_code"]})

    p1 = phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "rcpt_pytm_01", "amount_paise": 150000, "operation_id": str(uuid.uuid4())},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).json()

    assert other_phone.get(f"/demo/v1/payments/{p1['payment_id']}").status_code == 404
    assert other_phone.post(
        f"/demo/v1/payments/{p1['payment_id']}/response",
        json={"operation_id": str(uuid.uuid4()), "response": "CONCERN"},
        headers={"X-Requested-With": "MuleTraceDemo"},
    ).status_code == 404

    # Non-loopback client rejected on all operator-only endpoints
    for method, path, body in (
        ("GET", "/demo/v1/bank-summary", None),
        ("GET", "/demo/v1/analytics", None),
        ("GET", f"/demo/v1/explain/{p1['payment_id']}", None),
        ("POST", "/demo/v1/security-demo", {"kind": "VALID", "operation_id": str(uuid.uuid4())}),
    ):
        req_fn = phone.get if method == "GET" else phone.post
        kwargs = {"headers": {"Authorization": f"Bearer {op_secret}"}}
        if body is not None:
            kwargs["json"] = body
        res = req_fn(path, **kwargs)
        assert res.status_code == 403
        assert res.json()["code"] == "ERR_LOOPBACK_REQUIRED"

    # Analytics gracefully reports partial failure when overview is 503
    analytics = op.get("/demo/v1/analytics").json()
    assert analytics["historical_overview"]["available"] is False
    assert analytics["b4_benchmark"]["available"] is True


def test_concurrent_duplicate_conflict_rejection_and_timeout_reconciliation(controlled_gateway):
    app, fake_core, _, _, _, phone, _, _ = controlled_gateway

    # 1. Concurrent duplicate confirmation clicks with same operation_id
    fake_core.delay_sec = 0.08
    op_id = str(uuid.uuid4())

    def send_once():
        return phone.post(
            "/demo/v1/payments",
            json={"recipient_id": "rcpt_pytm_01", "amount_paise": 100000, "operation_id": op_id},
            headers={"X-Requested-With": "MuleTraceDemo"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(send_once)
        f2 = pool.submit(send_once)
        r1, r2 = f1.result(), f2.result()

    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["txn_id"] == r2.json()["txn_id"]
    assert len(fake_core.calls) == 1
    assert phone.get("/demo/v1/payments").json()["count"] == 1

    # 2. Conflicting reuse of same operation_id with different amount
    conflict = phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "rcpt_pytm_01", "amount_paise": 200000, "operation_id": op_id},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "ERR_OPERATION_CONFLICT"

    # 3. Ambiguous upstream timeout -> retry preserves txn_id + idempotency_key + uses fresh nonce
    fake_core.delay_sec = 0.0
    fake_core.mode = "timeout_once"
    timeout_op = str(uuid.uuid4())
    timed_out = phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "rcpt_icic_01", "amount_paise": 75000, "operation_id": timeout_op},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert timed_out.status_code == 504
    assert timed_out.json()["code"] == "ERR_CORE_TIMEOUT"
    assert timed_out.json()["retryable"] is True

    reconciled = phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "rcpt_icic_01", "amount_paise": 75000, "operation_id": timeout_op},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert reconciled.status_code == 200
    c_timeout, c_retry = fake_core.calls[-2], fake_core.calls[-1]
    assert c_timeout["txn_id"] == c_retry["txn_id"]
    assert c_timeout["idempotency_key"] == c_retry["idempotency_key"]
    assert c_timeout["nonce"] != c_retry["nonce"]

    # 4. Backend 4xx rejection emits PAYMENT_REJECTED
    fake_core.mode = "reject"
    rej = phone.post(
        "/demo/v1/payments",
        json={"recipient_id": "rcpt_sbin_01", "amount_paise": 50000, "operation_id": str(uuid.uuid4())},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert rej.status_code == 401
    events = phone.get("/demo/v1/events?after=0").json()["events"]
    assert any(ev["event_type"] == "PAYMENT_REJECTED" for ev in events)


def test_simultaneous_polling_and_429_retry_after_header(controlled_gateway):
    _, _, _, _, op, phone, _, _ = controlled_gateway

    # Simultaneous operator and customer polling stays well under limit without 429
    for _ in range(10):
        assert op.get("/demo/v1/events?after=0", headers={"X-Demo-Actor": "operator"}).status_code == 200
        assert phone.get("/demo/v1/events?after=0", headers={"X-Demo-Actor": "customer"}).status_code == 200

    # Burst past mutation limit (30 rpm in fixture) triggers 429 with Retry-After header
    hit_429 = None
    for _ in range(35):
        r = phone.post(
            "/demo/v1/pair",
            json={"code": "nonexistent_code"},
            headers={"X-Requested-With": "MuleTraceDemo"},
        )
        if r.status_code == 429:
            hit_429 = r
            break
    assert hit_429 is not None
    assert hit_429.json()["code"] == "ERR_RATE_LIMITED"
    assert hit_429.json()["retryable"] is True
    assert int(hit_429.headers["retry-after"]) >= 1
