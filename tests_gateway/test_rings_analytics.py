"""
Focused tests for read-only NetworkX historical ring gateway endpoints,
pseudonymization of account IDs, fault isolation, and authorization enforcement.
"""

from __future__ import annotations

import json
import re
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
from demo_gateway.core_client import CoreApiClient, CoreApiError  # noqa: E402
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
        deadline = time.time() + 20.0
        while not self.server.started and time.time() < deadline:
            time.sleep(0.05)
        if not self.server.started:
            raise RuntimeError("Server failed to start within 20s.")
        return self

    def __exit__(self, *_args):
        self.server.should_exit = True
        self.thread.join(timeout=5.0)


@pytest.fixture
def ring_live_stack(monkeypatch, tmp_path):
    token_keys = {"v1": secrets.token_hex(32)}
    bank_keys = {b: {"k1": secrets.token_hex(32)} for b in ("HDFC", "ICIC", "PYTM", "SBIN")}
    analyst_secret = secrets.token_hex(32)
    analyst_keys = {"analyst_ring": {"role": "ANALYST", "secret": analyst_secret}}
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
                "core_port": core_port,
                "operator_secret": operator_secret,
            }
    finally:
        core_app.state.data_dir = prev_data_dir
        core_app.state.replay_dir = prev_replay_dir


def _op_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "operator"}


def _cust_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "customer"}


def test_historical_rings_endpoint_pseudonymization_and_smoke(ring_live_stack):
    gw = ring_live_stack["gw_url"]
    with (
        httpx.Client(base_url=gw, timeout=15.0) as op,
        httpx.Client(base_url=gw, timeout=15.0) as phone,
        httpx.Client(base_url=gw, timeout=15.0) as anon,
    ):
        assert anon.get("/demo/v1/rings").status_code == 401
        assert anon.get("/demo/v1/rings/6").status_code == 401

        assert op.post(
            "/demo/v1/operator/login",
            json={"operator_token": ring_live_stack["operator_secret"]},
            headers=_op_headers(),
        ).status_code == 200

        # Analytics & Rings load cleanly
        analytics = op.get("/demo/v1/analytics", headers=_op_headers())
        assert analytics.status_code == 200
        assert analytics.json()["historical_overview"]["available"] is True

        rings_res = op.get("/demo/v1/rings", headers=_op_headers())
        assert rings_res.status_code == 200
        rings_body = rings_res.json()
        assert rings_body["available"] is True
        assert rings_body["source"] == "HISTORICAL_SYNTHETIC_ANALYSIS"
        assert rings_body["summary"]["total_rings"] == len(rings_body["rings"])
        assert rings_body["summary"]["total_rings"] >= 1
        assert rings_body["summary"]["largest_ring_size"] >= 3

        # Inspect an actual detected ring cluster (Ring #6 from rings.csv)
        detail_res = op.get("/demo/v1/rings/6", headers=_op_headers())
        assert detail_res.status_code == 200
        detail = detail_res.json()
        assert detail["cluster"] == 6
        assert detail["source"] == "HISTORICAL_SYNTHETIC_ANALYSIS"
        assert detail["network_available"] is True
        assert len(detail["members"]) == detail["summary"]["size"]
        assert len(detail["nodes"]) >= len(detail["members"])
        assert any(edge["internal_to_ring"] is True for edge in detail["edges"])

        # Raw account identifiers (e.g. HDFC0001234) MUST never be exposed by gateway
        raw_acct_pattern = re.compile(r"\b(?:HDFC|ICIC|PYTM|SBIN)\d{5,}\b")
        assert not raw_acct_pattern.search(detail_res.text)

        # Invalid / missing cluster validation
        assert op.get("/demo/v1/rings/-1", headers=_op_headers()).status_code == 422
        assert op.get("/demo/v1/rings/notanumber", headers=_op_headers()).status_code == 422
        assert op.get("/demo/v1/rings/9999", headers=_op_headers()).status_code == 404

        # Pair customer -> verify customer and non-loopback LAN clients are denied rings access
        sess = op.post("/demo/v1/sessions", json={"persona_id": "payer_hdfc_01"}, headers=_op_headers()).json()
        assert phone.post("/demo/v1/pair", json={"code": sess["pairing_code"]}, headers=_cust_headers()).status_code == 200
        assert phone.get("/demo/v1/rings", headers=_cust_headers()).status_code == 401
        assert phone.get("/demo/v1/rings/6", headers=_cust_headers()).status_code == 401

        lan_client = TestClient(ring_live_stack["gw_app"], client=("192.168.1.99", 55000))
        assert lan_client.get("/demo/v1/rings", headers=_op_headers()).status_code == 403
        assert lan_client.get("/demo/v1/rings/6", headers=_op_headers()).status_code == 403

        # Smoke test: primary high-value payment, behavioural alert, concern review, security demo, SCN-06 & audit
        pay = phone.post(
            "/demo/v1/payments",
            json={"recipient_id": "rcpt_pytm_merchant", "amount_paise": 10_000_000, "operation_id": str(uuid.uuid4())},
            headers=_cust_headers(),
        )
        assert pay.status_code == 200
        assert pay.json()["behavioural_rules"][0]["rule_id"] == "HIGH_VALUE_PAYMENT"
        pid = pay.json()["payment_id"]

        assert phone.post(
            f"/demo/v1/payments/{pid}/response",
            json={"response": "CONCERN", "operation_id": str(uuid.uuid4())},
            headers=_cust_headers(),
        ).status_code == 200
        assert op.post(
            f"/demo/v1/payments/{pid}/review?session_id={sess['session_id']}",
            json={"disposition": "ACKNOWLEDGED", "note": "Smoke check", "operation_id": str(uuid.uuid4())},
            headers=_op_headers(),
        ).status_code == 200
        assert op.get(f"/demo/v1/explain/{pid}?session_id={sess['session_id']}", headers=_op_headers()).status_code == 200
        assert op.post(
            "/demo/v1/security-demo",
            json={"kind": "VALID", "operation_id": str(uuid.uuid4())},
            headers=_op_headers(),
        ).status_code == 200
        assert op.get("/demo/v1/scenarios/SCN-06", headers=_op_headers()).status_code == 200
        assert op.get("/demo/v1/audit?verify_chain=true&data_context=SCENARIO_REPLAY", headers=_op_headers()).status_code == 200


def test_ring_detail_fault_isolation_when_network_unavailable(monkeypatch, ring_live_stack):
    """If core /accounts/.../network fails, gateway returns summary & members gracefully with network_available=False."""

    def _failing_network(_self, _account_id, *, hops=2, cap=80):
        raise CoreApiError("CORE_HTTP_503", 503, "Simulated network graph outage.")

    monkeypatch.setattr(CoreApiClient, "account_network", _failing_network)
    with httpx.Client(base_url=ring_live_stack["gw_url"], timeout=15.0) as op:
        assert op.post(
            "/demo/v1/operator/login",
            json={"operator_token": ring_live_stack["operator_secret"]},
            headers=_op_headers(),
        ).status_code == 200

        res = op.get("/demo/v1/rings/6", headers=_op_headers())
        assert res.status_code == 200
        body = res.json()
        assert body["network_available"] is False
        assert "outage" in (body["network_unavailable_reason"] or "").lower()
        assert len(body["members"]) == body["summary"]["size"]
        assert body["edges"] == []
