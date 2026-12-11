"""
Real HTTP integration tests for Issue #1 + Issue #3 investigation gateway routes.

Boots real FastAPI core backend + real demo_gateway over loopback TCP sockets
against an isolated temporary SQLite database and scenario replay root.
Tests SCN-06, SCN-05, SCN-04, audit chain verification, and customer/LAN denial.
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
def live_investigation_stack(monkeypatch, tmp_path):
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
    monkeypatch.setenv("MULETRACE_DEMO_OPERATOR_TOKEN", operator_secret)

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
        rate_limit_rpm=300,
        pair_entry_path="/mobile",
        allowed_dev_origins=frozenset({f"http://127.0.0.1:{gw_port}", f"http://localhost:{gw_port}"}),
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


def test_real_http_scn06_scn05_scn04_and_audit_chain(live_investigation_stack):
    gw_url = live_investigation_stack["gw_url"]
    op_secret = live_investigation_stack["operator_secret"]

    with (
        httpx.Client(base_url=gw_url, timeout=10.0) as op,
        httpx.Client(base_url=gw_url, timeout=10.0) as phone,
    ):
        # Verify temporary investigation React bundle is served on loopback
        inv_html = op.get("/investigation/")
        assert inv_html.status_code == 200
        assert "muletrace-investigation-root" in inv_html.text

        # Operator logs in & creates mobile session to confirm context isolation
        assert op.post(
            "/demo/v1/operator/login",
            json={"operator_token": op_secret},
            headers=_op_headers(),
        ).status_code == 200
        sess = op.post(
            "/demo/v1/sessions",
            json={"persona_id": "payer_hdfc_01"},
            headers=_op_headers(),
        ).json()
        sid = sess["session_id"]
        assert phone.post(
            "/demo/v1/pair",
            json={"code": sess["pairing_code"]},
            headers={"X-Requested-With": "MuleTraceDemo"},
        ).status_code == 200

        # ------------------------------------------------------------------
        # 1. SCN-06: 5 events, ₹2L seed, ₹45k retained, ₹1.15L reserved, ₹40k exit, ₹0 discrepancy
        # ------------------------------------------------------------------
        s6 = op.get(f"/demo/v1/scenarios/SCN-06?session_id={sid}", headers=_op_headers()).json()
        s6 = op.post(
            f"/demo/v1/scenarios/SCN-06/reset?session_id={sid}",
            json={"operation_id": str(uuid.uuid4()), "expected_generation": s6["generation"]},
            headers=_op_headers(),
        ).json()
        assert s6["current_step"] == 0
        assert s6["total_events"] == 5

        for step_idx in range(5):
            r = op.post(
                f"/demo/v1/scenarios/SCN-06/step?session_id={sid}",
                json={
                    "operation_id": str(uuid.uuid4()),
                    "expected_generation": s6["generation"],
                    "expected_step": step_idx,
                    "mode": "step",
                    "max_events": 1,
                },
                headers=_op_headers(),
            )
            assert r.status_code == 200, r.text
            s6 = r.json()
        assert s6["current_step"] == 5
        assert s6["remaining_events"] == 0
        # Cumulative events_processed preserves seed_txn_id on every step
        assert len(s6["events_processed"]) == 5
        assert any(ev["txn_id"] == s6["seed_txn_id"] for ev in s6["events_processed"])

        t6 = op.get(
            f"/demo/v1/scenarios/SCN-06/trace?generation={s6['generation']}&session_id={sid}",
            headers=_op_headers(),
        )
        assert t6.status_code == 200, t6.text
        t6_body = t6.json()
        trace6 = t6_body["trace"]
        assert t6_body["history_status"] == "COMPLETE"
        assert len({h["txn_id"] for h in trace6["hops"]}) == 5
        assert len(trace6["hops"]) == 9
        assert trace6["hops"][0]["from_bank"] == "HDFC"
        assert trace6["hops"][0]["to_bank"] == "PYTM"
        assert trace6["hops"][0]["txn_amount_paise"] == 20_000_000
        assert trace6["hops"][-1]["event_type"] == "EXPLICIT_EXIT"
        assert trace6["hops"][-1]["to_bank"] == "TRACE_BOUNDARY"
        assert trace6["seed_amount_paise"] == 20_000_000
        assert trace6["retained_total_paise"] == 4_500_000
        assert trace6["reserved_total_paise"] == 11_500_000
        assert trace6["exited_total_paise"] == 4_000_000
        assert trace6["unknown_total_paise"] == 0
        assert trace6["discrepancy_paise"] == 0

        # Evaluate SCN-06 -> missing risk evidence, never fabricated
        e6 = op.post(
            f"/demo/v1/scenarios/SCN-06/evaluate?session_id={sid}",
            json={"operation_id": str(uuid.uuid4()), "generation": s6["generation"]},
            headers=_op_headers(),
        )
        assert e6.status_code == 200, e6.text
        e6_body = e6.json()
        assert e6_body["risk_score"] is None
        assert e6_body["risk_provenance"] == "UNAVAILABLE"
        assert "MISSING_RISK_EVIDENCE" in e6_body["approved_reason_codes"]

        # ------------------------------------------------------------------
        # 2. SCN-05: evaluate (0.974), approve, transaction-specific hold & release
        # ------------------------------------------------------------------
        s5 = op.get("/demo/v1/scenarios/SCN-05", headers=_op_headers()).json()
        s5 = op.post(
            "/demo/v1/scenarios/SCN-05/reset",
            json={"operation_id": str(uuid.uuid4()), "expected_generation": s5["generation"]},
            headers=_op_headers(),
        ).json()
        for step_idx in range(s5["total_events"]):
            s5 = op.post(
                "/demo/v1/scenarios/SCN-05/step",
                json={
                    "operation_id": str(uuid.uuid4()),
                    "expected_generation": s5["generation"],
                    "expected_step": step_idx,
                    "mode": "step",
                    "max_events": 1,
                },
                headers=_op_headers(),
            ).json()

        e5 = op.post(
            "/demo/v1/scenarios/SCN-05/evaluate",
            json={"operation_id": str(uuid.uuid4()), "generation": s5["generation"]},
            headers=_op_headers(),
        )
        assert e5.status_code == 200, e5.text
        c5 = e5.json()
        assert c5["risk_score"] == 0.974
        assert c5["risk_provenance"] == "SCENARIO_FIXTURE"
        assert c5["recommended_level"] == "RECOMMEND_LIEN"
        assert c5["workflow_state"] == "PENDING_ANALYST_AUTH"

        # Case read works without explicit scenario_id
        c5_read = op.get(f"/demo/v1/cases/{c5['case_id']}", headers=_op_headers())
        assert c5_read.status_code == 200
        assert c5_read.json()["risk_score"] == 0.974

        # Approve recommendation (no lien applied yet)
        dec5 = op.post(
            f"/demo/v1/cases/{c5['case_id']}/decision",
            json={
                "decision": "APPROVE",
                "expected_version": c5["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "RAPID_FORWARDING",
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
            },
            headers=_op_headers(),
        )
        assert dec5.status_code == 200, dec5.text
        c5_approved = dec5.json()
        assert c5_approved["workflow_state"] == "APPROVED"

        # Hold without synthetic_confirmation rejected (400 CONFIRMATION_REQUIRED)
        bad_hold = op.post(
            f"/demo/v1/cases/{c5['case_id']}/hold",
            json={
                "txn_id": "SCN05_TXN_002",
                "case_id": c5["case_id"],
                "expected_version": c5_approved["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "RAPID_FORWARDING",
                "ttl_sec": 3600,
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
                "synthetic_confirmation": False,
            },
            headers=_op_headers(),
        )
        assert bad_hold.status_code == 400

        # Hold on seed transaction (ineligible) rejected (409 ERR_TXN_NOT_ELIGIBLE)
        seed_hold = op.post(
            f"/demo/v1/cases/{c5['case_id']}/hold",
            json={
                "txn_id": s5["seed_txn_id"],
                "case_id": c5["case_id"],
                "expected_version": c5_approved["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "RAPID_FORWARDING",
                "ttl_sec": 3600,
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
                "synthetic_confirmation": True,
            },
            headers=_op_headers(),
        )
        assert seed_hold.status_code == 409

        # Authorized hold on SCN05_TXN_002
        held5 = op.post(
            f"/demo/v1/cases/{c5['case_id']}/hold",
            json={
                "txn_id": "SCN05_TXN_002",
                "case_id": c5["case_id"],
                "expected_version": c5_approved["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "RAPID_FORWARDING",
                "ttl_sec": 3600,
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
                "synthetic_confirmation": True,
            },
            headers=_op_headers(),
        )
        assert held5.status_code == 200, held5.text
        c5_held = held5.json()
        assert c5_held["workflow_state"] == "ENFORCED"
        assert c5_held["ledger_result"]["status"] == "HELD"
        assert c5_held["ledger_result"]["reservation_bank"] == "PYTM"
        assert c5_held["ledger_result"]["sender_reserved_paise"] == 11_500_000
        assert c5_held["ledger_result"]["destination_credited_paise"] == 0

        # Authorized release on SCN05_TXN_002
        rel5 = op.post(
            f"/demo/v1/cases/{c5['case_id']}/release",
            json={
                "txn_id": "SCN05_TXN_002",
                "case_id": c5["case_id"],
                "expected_version": c5_held["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "VERIFIED_LEGITIMATE_ACTIVITY",
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
                "synthetic_confirmation": True,
            },
            headers=_op_headers(),
        )
        assert rel5.status_code == 200, rel5.text
        assert rel5.json()["workflow_state"] == "RELEASED"
        assert rel5.json()["ledger_result"]["status"] == "RELEASED"

        # ------------------------------------------------------------------
        # 3. SCN-04: legitimate merchant review & authorized RELEASE decision
        # ------------------------------------------------------------------
        s4 = op.get("/demo/v1/scenarios/SCN-04", headers=_op_headers()).json()
        s4 = op.post(
            "/demo/v1/scenarios/SCN-04/reset",
            json={"operation_id": str(uuid.uuid4()), "expected_generation": s4["generation"]},
            headers=_op_headers(),
        ).json()
        for step_idx in range(s4["total_events"]):
            s4 = op.post(
                "/demo/v1/scenarios/SCN-04/step",
                json={
                    "operation_id": str(uuid.uuid4()),
                    "expected_generation": s4["generation"],
                    "expected_step": step_idx,
                    "mode": "step",
                    "max_events": 1,
                },
                headers=_op_headers(),
            ).json()

        e4 = op.post(
            "/demo/v1/scenarios/SCN-04/evaluate",
            json={"operation_id": str(uuid.uuid4()), "generation": s4["generation"]},
            headers=_op_headers(),
        )
        assert e4.status_code == 200, e4.text
        c4 = e4.json()
        assert c4["risk_score"] == 0.89
        assert c4["recommended_level"] == "RESTRICT"
        assert c4["risk_provenance"] == "SCENARIO_FIXTURE"

        dec4 = op.post(
            f"/demo/v1/cases/{c4['case_id']}/decision",
            json={
                "decision": "RELEASE",
                "expected_version": c4["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "BUSINESS_PEAK",
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-04",
            },
            headers=_op_headers(),
        )
        assert dec4.status_code == 200, dec4.text
        assert dec4.json()["workflow_state"] == "RELEASED"

        # ------------------------------------------------------------------
        # 4. Audit chain verification, filtering & pagination
        # ------------------------------------------------------------------
        audit_res = op.get(
            "/demo/v1/audit?verify_chain=true&data_context=SCENARIO_REPLAY&scenario_id=SCN-05&limit=5&offset=0",
            headers=_op_headers(),
        )
        assert audit_res.status_code == 200, audit_res.text
        audit = audit_res.json()
        assert audit["chain_valid"] is True
        assert audit["checked_count"] > 0
        assert audit["chain_guarantee"] == "tamper_evident_unanchored_sha256_chain"
        assert len(audit["items"]) > 0
        assert audit["items"][0]["actor_role"] in ("ANALYST", "BANK", "SYSTEM", "HUB", "LEDGER")
        assert audit["items"][0]["occurred_at"]

        # Stale generation rejected with 409 STALE_GENERATION
        stale = op.post(
            "/demo/v1/scenarios/SCN-06/step",
            json={
                "operation_id": str(uuid.uuid4()),
                "expected_generation": s6["generation"] + 99,
                "expected_step": 0,
                "mode": "step",
                "max_events": 1,
            },
            headers=_op_headers(),
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "STALE_GENERATION"

        # Primary mobile payments remain completely untouched/separate from scenarios
        assert phone.get("/demo/v1/payments").json()["count"] == 0

        # Customer (even on loopback client cookie) cannot call investigation endpoints
        assert phone.get("/demo/v1/scenarios/SCN-06", headers={"X-Demo-Actor": "customer"}).status_code == 401
        assert phone.get("/demo/v1/audit?scenario_id=SCN-06", headers={"X-Demo-Actor": "customer"}).status_code == 401


def test_non_loopback_denied_on_all_investigation_routes_and_ui(live_investigation_stack):
    gw_app = live_investigation_stack["gw_app"]
    op_secret = live_investigation_stack["operator_secret"]

    lan_client = TestClient(gw_app, client=("192.168.1.77", 54321))
    headers = {"Authorization": f"Bearer {op_secret}", "X-Requested-With": "MuleTraceDemo"}

    assert lan_client.get("/investigation/", headers=headers).status_code == 403
    for method, path, body in (
        ("GET", "/demo/v1/scenarios/SCN-06", None),
        ("POST", "/demo/v1/scenarios/SCN-06/step", {"operation_id": str(uuid.uuid4()), "expected_generation": 0, "expected_step": 0}),
        ("POST", "/demo/v1/scenarios/SCN-06/reset", {"operation_id": str(uuid.uuid4()), "expected_generation": 0}),
        ("GET", "/demo/v1/scenarios/SCN-06/trace", None),
        ("POST", "/demo/v1/scenarios/SCN-06/evaluate", {"operation_id": str(uuid.uuid4()), "generation": 0}),
        ("GET", "/demo/v1/cases/CASE_1", None),
        ("POST", "/demo/v1/cases/CASE_1/decision", {"decision": "APPROVE", "expected_version": 1, "operation_id": str(uuid.uuid4()), "reason_code": "RAPID_FORWARDING"}),
        ("POST", "/demo/v1/cases/CASE_1/hold", {"expected_version": 1, "operation_id": str(uuid.uuid4()), "reason_code": "RAPID_FORWARDING", "synthetic_confirmation": True}),
        ("POST", "/demo/v1/cases/CASE_1/release", {"expected_version": 1, "operation_id": str(uuid.uuid4()), "reason_code": "BUSINESS_PEAK", "synthetic_confirmation": True}),
        ("GET", "/demo/v1/audit?scenario_id=SCN-06", None),
    ):
        fn = lan_client.get if method == "GET" else lan_client.post
        res = fn(path, json=body, headers=headers) if body else fn(path, headers=headers)
        assert res.status_code == 403, f"Expected 403 for LAN {method} {path}, got {res.status_code}"
        assert res.json()["code"] == "ERR_LOOPBACK_REQUIRED"
