"""
Complete end-to-end real HTTP integration tests spanning Issue #1, #2, and #3
against an isolated initialized SQLite environment and compiled dashboard/dist.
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
def integrated_live_stack(monkeypatch, tmp_path):
    token_keys = {"v1": secrets.token_hex(32)}
    bank_keys = {b: {"k1": secrets.token_hex(32)} for b in ("HDFC", "ICIC", "PYTM", "SBIN")}
    analyst_secret = secrets.token_hex(32)
    analyst_keys = {"analyst_e2e": {"role": "ANALYST", "secret": analyst_secret}}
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
        rate_limit_rpm=400,
        pair_entry_path="/",
        allowed_dev_origins=frozenset({f"http://127.0.0.1:{gw_port}", f"http://localhost:{gw_port}"}),
    )
    gw_app = create_gateway_app(settings=settings, serve_dist=True)

    try:
        with _RunningServer(core_app, core_port), _RunningServer(gw_app, gw_port):
            yield {
                "gw_url": f"http://127.0.0.1:{gw_port}",
                "gw_port": gw_port,
                "operator_secret": operator_secret,
                "token_secret": token_keys["v1"],
                "analyst_secret": analyst_secret,
            }
    finally:
        core_app.state.data_dir = prev_data_dir
        core_app.state.replay_dir = prev_replay_dir


def _op_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "operator"}


def _cust_headers() -> dict[str, str]:
    return {"X-Requested-With": "MuleTraceDemo", "X-Demo-Actor": "customer"}


def test_full_three_issue_demonstration_e2e(integrated_live_stack):
    gw = integrated_live_stack["gw_url"]
    op_tok = integrated_live_stack["operator_secret"]
    secret_snippets = [
        op_tok,
        integrated_live_stack["token_secret"],
        integrated_live_stack["analyst_secret"],
    ]

    with (
        httpx.Client(base_url=gw, timeout=15.0) as op,
        httpx.Client(base_url=gw, timeout=15.0) as phone,
        httpx.Client(base_url=gw, timeout=15.0) as anon,
    ):
        # 1. Compiled single-origin UI bundle served cleanly at /
        dist_html = anon.get("/")
        assert dist_html.status_code == 200
        assert '<div id="root">' in dist_html.text

        # 2. Unauthenticated access rejected
        assert anon.get("/demo/v1/bank-summary").status_code == 401
        assert anon.get("/demo/v1/payments").status_code == 401
        assert anon.get("/demo/v1/audit").status_code == 401

        # 3. Operator login + Bank Summary + Analytics + All 4 Security Demos
        login = op.post("/demo/v1/operator/login", json={"operator_token": op_tok}, headers=_op_headers())
        assert login.status_code == 200
        assert login.json()["authenticated"] is True

        bank_sum = op.get("/demo/v1/bank-summary", headers=_op_headers())
        assert bank_sum.status_code == 200
        sum_body = bank_sum.json()
        assert set(sum_body["banks"].keys()) == {"HDFC", "ICIC", "PYTM", "SBIN"}
        assert sum_body["context"] == "PRIMARY_SYNTHETIC"

        analytics = op.get("/demo/v1/analytics", headers=_op_headers())
        assert analytics.status_code == 200
        assert "historical_overview" in analytics.json()
        assert "b4_benchmark" in analytics.json()

        for kind, expected_http, expected_outcome in (
            ("VALID", 200, "ACCEPTED_PENDING"),
            ("TAMPER", 401, "REJECTED_AS_EXPECTED"),
            ("REPLAY", 409, "REPLAY_REJECTED_AS_EXPECTED"),
            ("RETRY", 200, "IDEMPOTENT_RETRY_MATCHED"),
        ):
            sec = op.post(
                "/demo/v1/security-demo",
                json={"kind": kind, "operation_id": str(uuid.uuid4())},
                headers=_op_headers(),
            )
            assert sec.status_code == 200
            sec_body = sec.json()
            assert sec_body["http_status"] == expected_http
            assert sec_body["final_http_status"] == expected_http
            assert sec_body["outcome"] == expected_outcome
            assert sec_body["duplicate_created"] is False
            raw_text = sec.text
            for s in secret_snippets:
                assert s not in raw_text

        # 4. Operator creates session -> unified /#/pair?code= QR URL -> Customer pairs -> Reuse rejected
        sess = op.post("/demo/v1/sessions", json={"persona_id": "payer_hdfc_01"}, headers=_op_headers())
        assert sess.status_code == 200
        sess_body = sess.json()
        session_id = sess_body["session_id"]
        assert sess_body["pairing_url"].startswith(
            f"http://192.168.1.42:{integrated_live_stack['gw_port']}/#/pair?code="
        )
        assert "<svg" in sess_body["pairing_qr_svg"]

        paired = phone.post("/demo/v1/pair", json={"code": sess_body["pairing_code"]}, headers=_cust_headers())
        assert paired.status_code == 200
        assert paired.json()["session_id"] == session_id

        reused = anon.post("/demo/v1/pair", json={"code": sess_body["pairing_code"]}, headers=_cust_headers())
        assert reused.status_code == 409
        assert reused.json()["code"] == "ERR_PAIR_CODE_USED"

        # 5. Customer submits signed payment -> Bank feed + Explain + Customer Response sync
        op_id_pay = str(uuid.uuid4())
        pay_res = phone.post(
            "/demo/v1/payments",
            json={"recipient_id": "rcpt_pytm_merchant", "amount_paise": 150_000, "operation_id": op_id_pay},
            headers=_cust_headers(),
        )
        assert pay_res.status_code == 200
        pay_body = pay_res.json()
        payment_id = pay_body["payment_id"]
        assert pay_body["status"] == "VALIDATED_PENDING_PROCESSING"
        assert pay_body["occurred_at"] == pay_body["created_at"]
        assert "src_account_token" not in pay_body

        # Conflicting operation_id rejected cleanly
        conflict_pay = phone.post(
            "/demo/v1/payments",
            json={"recipient_id": "rcpt_pytm_merchant", "amount_paise": 250_000, "operation_id": op_id_pay},
            headers=_cust_headers(),
        )
        assert conflict_pay.status_code == 409
        assert conflict_pay.json()["code"] == "ERR_OPERATION_CONFLICT"

        # Bank feed receives synchronized payment with operator fields + occurred_at
        op_pays = op.get(f"/demo/v1/payments?session_id={session_id}", headers=_op_headers())
        assert op_pays.status_code == 200
        op_list = op_pays.json()["payments"]
        assert len(op_list) == 1
        assert op_list[0]["payment_id"] == payment_id
        assert op_list[0]["occurred_at"]
        assert op_list[0]["evidence_source"] in ("TRAINED_MODEL", "UNAVAILABLE")

        explain = op.get(f"/demo/v1/explain/{payment_id}?session_id={session_id}", headers=_op_headers())
        assert explain.status_code == 200
        assert explain.json()["payment_id"] == payment_id

        resp = phone.post(
            f"/demo/v1/payments/{payment_id}/response",
            json={"response": "CONCERN", "operation_id": str(uuid.uuid4())},
            headers=_cust_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["customer_response"]["response"] == "CONCERN"

        events = op.get(f"/demo/v1/events?after=0&session_id={session_id}", headers=_op_headers()).json()["events"]
        assert any(ev["event_type"] == "CUSTOMER_RESPONSE" and ev["payment_id"] == payment_id for ev in events)

        # Customer session blocked from ALL operator endpoints (401 on loopback without op auth, 403 from LAN)
        assert phone.get("/demo/v1/bank-summary", headers=_cust_headers()).status_code == 401
        assert phone.get("/demo/v1/analytics", headers=_cust_headers()).status_code == 401
        assert phone.get(f"/demo/v1/explain/{payment_id}", headers=_cust_headers()).status_code == 401
        assert phone.post(
            "/demo/v1/security-demo",
            json={"kind": "VALID", "operation_id": str(uuid.uuid4())},
            headers=_cust_headers(),
        ).status_code == 401
        assert phone.get("/demo/v1/scenarios/SCN-06", headers=_cust_headers()).status_code == 401
        assert phone.get("/demo/v1/audit", headers=_cust_headers()).status_code == 401

        # 6. Investigation SCN-06 (5 steps), SCN-05 (hold + release), SCN-04 (release) + Audit chain
        st6 = op.get("/demo/v1/scenarios/SCN-06", headers=_op_headers()).json()
        gen6 = st6["generation"]
        for step_idx in range(st6["total_events"]):
            st6 = op.post(
                "/demo/v1/scenarios/SCN-06/step",
                json={
                    "operation_id": str(uuid.uuid4()),
                    "expected_generation": gen6,
                    "expected_step": step_idx,
                    "mode": "step",
                    "max_events": 1,
                },
                headers=_op_headers(),
            ).json()
        trace6 = op.get(f"/demo/v1/scenarios/SCN-06/trace?generation={gen6}", headers=_op_headers()).json()["trace"]
        assert trace6["seed_amount_paise"] == 20_000_000
        assert trace6["retained_total_paise"] == 4_500_000
        assert trace6["reserved_total_paise"] == 11_500_000
        assert trace6["exited_total_paise"] == 4_000_000
        assert trace6["discrepancy_paise"] == 0
        assert len({h["txn_id"] for h in trace6["hops"]}) == 5
        assert len(trace6["hops"]) == 9

        # SCN-05 hold & release
        st5 = op.get("/demo/v1/scenarios/SCN-05", headers=_op_headers()).json()
        gen5 = st5["generation"]
        for step_idx in range(st5["total_events"]):
            st5 = op.post(
                "/demo/v1/scenarios/SCN-05/step",
                json={
                    "operation_id": str(uuid.uuid4()),
                    "expected_generation": gen5,
                    "expected_step": step_idx,
                    "mode": "step",
                    "max_events": 1,
                },
                headers=_op_headers(),
            ).json()
        eval5 = op.post(
            "/demo/v1/scenarios/SCN-05/evaluate",
            json={"operation_id": str(uuid.uuid4()), "generation": gen5},
            headers=_op_headers(),
        ).json()
        dec5 = op.post(
            f"/demo/v1/cases/{eval5['case_id']}/decision",
            json={
                "decision": "APPROVE",
                "expected_version": eval5["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "RAPID_FORWARDING",
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
            },
            headers=_op_headers(),
        ).json()
        hold5 = op.post(
            f"/demo/v1/cases/{eval5['case_id']}/hold",
            json={
                "txn_id": "SCN05_TXN_002",
                "case_id": eval5["case_id"],
                "expected_version": dec5["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "RAPID_FORWARDING",
                "ttl_sec": 3600,
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
                "synthetic_confirmation": True,
            },
            headers=_op_headers(),
        ).json()
        assert hold5["ledger_result"]["status"] == "HELD"

        rel5 = op.post(
            f"/demo/v1/cases/{eval5['case_id']}/release",
            json={
                "txn_id": "SCN05_TXN_002",
                "case_id": eval5["case_id"],
                "expected_version": hold5["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "VERIFIED_LEGITIMATE_ACTIVITY",
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-05",
                "synthetic_confirmation": True,
            },
            headers=_op_headers(),
        ).json()
        assert rel5["ledger_result"]["status"] == "RELEASED"

        # SCN-04 legitimate merchant review
        st4 = op.get("/demo/v1/scenarios/SCN-04", headers=_op_headers()).json()
        gen4 = st4["generation"]
        for step_idx in range(st4["total_events"]):
            st4 = op.post(
                "/demo/v1/scenarios/SCN-04/step",
                json={
                    "operation_id": str(uuid.uuid4()),
                    "expected_generation": gen4,
                    "expected_step": step_idx,
                    "mode": "step",
                    "max_events": 1,
                },
                headers=_op_headers(),
            ).json()
        eval4 = op.post(
            "/demo/v1/scenarios/SCN-04/evaluate",
            json={
                "operation_id": str(uuid.uuid4()),
                "generation": gen4,
                "legitimate_activity_indicators": ["BUSINESS_PEAK"],
            },
            headers=_op_headers(),
        ).json()
        dec4 = op.post(
            f"/demo/v1/cases/{eval4['case_id']}/decision",
            json={
                "decision": "RELEASE",
                "expected_version": eval4["version"],
                "operation_id": str(uuid.uuid4()),
                "reason_code": "BUSINESS_PEAK",
                "data_context": "SCENARIO_REPLAY",
                "scenario_id": "SCN-04",
            },
            headers=_op_headers(),
        ).json()
        assert dec4["workflow_state"] == "RELEASED"

        # Scenario replay must never leak into PRIMARY_SYNTHETIC customer payments
        cust_pays = phone.get("/demo/v1/payments", headers=_cust_headers()).json()["payments"]
        assert len(cust_pays) == 1
        assert all(p["context"] == "PRIMARY_SYNTHETIC" for p in cust_pays)

        # Audit chain verification
        audit = op.get("/demo/v1/audit?verify_chain=true&data_context=SCENARIO_REPLAY", headers=_op_headers()).json()
        assert audit["chain_valid"] is True
        assert audit["checked_count"] > 0

        # Reset session invalidates customer access cleanly
        reset = op.post("/demo/v1/sessions/reset", json={"session_id": session_id}, headers=_op_headers())
        assert reset.status_code == 200
        assert phone.get("/demo/v1/payments", headers=_cust_headers()).status_code == 401
