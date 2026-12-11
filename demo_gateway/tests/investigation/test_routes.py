from __future__ import annotations

import json
import secrets
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from demo_gateway.app import create_gateway_app
from demo_gateway.config import GatewaySettings
from demo_gateway.core_client import CoreApiClient, CoreApiError, CORE_ANALYST_KEYS_ENV


TOKEN = "tok_v1_0123456789abcdef01234567"


class FakeCoreClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.status = {
            "scenario_id": "SCN-05",
            "generation": 3,
            "current_step": 2,
            "total_events": 3,
            "remaining_events": 1,
            "seed_txn_id": "seed-txn",
            "data_context": "SCENARIO_REPLAY",
            "risk_provenance": "SCENARIO_FIXTURE",
            "events_processed": [
                {
                    "txn_id": "seed-txn",
                    "status": "SETTLED",
                    "dst_account_token": TOKEN,
                    "effective_ts": 100,
                    "ledger_event_order": 1,
                },
                {
                    "txn_id": "pending-txn",
                    "status": "VALIDATED_PENDING_PROCESSING",
                    "src_account_token": TOKEN,
                    "effective_ts": 200,
                    "accepted_event_order": 2,
                    "ledger_event_order": 2,
                },
            ],
        }

    def _record(self, name: str, *args, **kwargs) -> None:
        self.calls.append((name, args, kwargs))

    def scenario_status(self, scenario_id: str) -> dict:
        self._record("scenario_status", scenario_id)
        return {**self.status, "scenario_id": scenario_id}

    def step_scenario(self, scenario_id: str, body: dict) -> dict:
        self._record("step_scenario", scenario_id, body)
        return {**self.status, "scenario_id": scenario_id}

    def reset_scenario(self, scenario_id: str, body: dict) -> dict:
        self._record("reset_scenario", scenario_id, body)
        return {**self.status, "scenario_id": scenario_id, "generation": 4, "current_step": 0}

    def trace_account(self, account_token: str, params: dict) -> dict:
        self._record("trace_account", account_token, params)
        return {"data_context": "SCENARIO_REPLAY", "trace": {"hops": []}}

    def evaluate_intervention(self, account_token: str, body: dict) -> dict:
        self._record("evaluate_intervention", account_token, body)
        return {"case": {"case_id": "case-1"}, "synthetic_demo": True}

    def get_intervention_case(self, case_id: str, params: dict) -> dict:
        self._record("get_intervention_case", case_id, params)
        return {"data_context": params["data_context"], "case": {"case_id": case_id}}

    def decide_intervention(self, case_id: str, body: dict) -> dict:
        self._record("decide_intervention", case_id, body)
        return {"case": {"case_id": case_id, "workflow_state": "APPROVED"}}

    def hold_transaction(self, txn_id: str, body: dict) -> dict:
        self._record("hold_transaction", txn_id, body)
        return {"case": {"case_id": body["case_id"]}, "enforcement_status": "CONFIRMED"}

    def release_transaction(self, txn_id: str, body: dict) -> dict:
        self._record("release_transaction", txn_id, body)
        return {"case": {"case_id": body["case_id"]}, "enforcement_status": "RELEASED"}

    def audit_logs(self, params: dict) -> dict:
        self._record("audit_logs", params)
        return {
            "data_context": params["data_context"],
            "scenario_id": params["scenario_id"],
            "chain_valid": True,
            "checked_count": 1,
            "items": [],
            "total": 0,
        }


@pytest.fixture
def gateway():
    operator_token = secrets.token_urlsafe(24)
    settings = GatewaySettings(
        core_api_url="http://127.0.0.1:8000",
        host="127.0.0.1",
        port=8001,
        operator_token=operator_token,
        operator_token_ephemeral=False,
        session_ttl_sec=1800,
        pair_code_ttl_sec=180,
        max_body_bytes=16_384,
        rate_limit_rpm=120,
        pair_entry_path="/stage1-test",
        allowed_dev_origins=frozenset({"http://127.0.0.1:8001", "http://localhost:5173"}),
    )
    core = FakeCoreClient()
    app = create_gateway_app(settings=settings, core_client=core, serve_dist=False)
    client = TestClient(app, client=("127.0.0.1", 51001))
    login = client.post(
        "/demo/v1/operator/login",
        json={"operator_token": operator_token},
        headers={"X-Requested-With": "MuleTraceDemo"},
    )
    assert login.status_code == 200
    yield client, core


def test_investigation_and_audit_routes_map_to_existing_core_operations(gateway):
    client, core = gateway
    headers = {"X-Requested-With": "MuleTraceDemo"}
    operation_id = str(uuid.uuid4())

    status = client.get("/demo/v1/scenarios/SCN-05/status")
    assert status.status_code == 200
    assert status.json()["scenario_id"] == "SCN-05"
    assert "session_isolation" not in status.json()

    step = client.post(
        "/demo/v1/scenarios/SCN-05/step",
        json={
            "operation_id": operation_id,
            "expected_generation": 3,
            "expected_step": 2,
            "mode": "step",
            "max_events": 1,
        },
        headers=headers,
    )
    assert step.status_code == 200
    assert core.calls[-1][0] == "step_scenario"
    assert core.calls[-1][1][1] == {
        "operation_id": operation_id,
        "expected_generation": 3,
        "expected_step": 2,
        "mode": "step",
        "max_events": 1,
    }

    reset = client.post(
        "/demo/v1/scenarios/SCN-05/reset",
        json={"operation_id": str(uuid.uuid4()), "expected_generation": 3},
        headers=headers,
    )
    assert reset.status_code == 200
    assert reset.json()["generation"] == 4

    trace = client.get("/demo/v1/scenarios/SCN-05/trace?generation=3")
    assert trace.status_code == 200
    trace_call = next(call for call in core.calls if call[0] == "trace_account")
    assert trace_call[1][0] == TOKEN
    assert trace_call[1][1] == {
        "seed_txn_id": "seed-txn",
        "start_ts": 100,
        "start_order": 1,
        "as_of_ts": 200,
        "as_of_order": 2,
        "data_context": "SCENARIO_REPLAY",
        "scenario_id": "SCN-05",
    }
    assert trace.json()["generation"] == 3

    evaluation = client.post(
        "/demo/v1/scenarios/SCN-05/evaluate",
        json={"operation_id": str(uuid.uuid4()), "generation": 3},
        headers=headers,
    )
    assert evaluation.status_code == 200
    evaluation_call = next(call for call in core.calls if call[0] == "evaluate_intervention")
    assert evaluation_call[1][0] == TOKEN
    assert evaluation_call[1][1]["data_context"] == "SCENARIO_REPLAY"
    assert evaluation_call[1][1]["scenario_id"] == "SCN-05"

    case = client.get("/demo/v1/cases/case-1?scenario_id=SCN-05")
    assert case.status_code == 200
    assert case.json()["data_context"] == "SCENARIO_REPLAY"

    decision = client.post(
        "/demo/v1/cases/case-1/decision",
        json={
            "decision": "APPROVE",
            "expected_version": 1,
            "operation_id": str(uuid.uuid4()),
            "reason_code": "RAPID_FORWARDING",
            "scenario_id": "SCN-05",
        },
        headers=headers,
    )
    assert decision.status_code == 200

    hold = client.post(
        "/demo/v1/cases/case-1/transactions/pending-txn/hold",
        json={
            "txn_id": "pending-txn",
            "case_id": "case-1",
            "expected_version": 1,
            "operation_id": str(uuid.uuid4()),
            "reason_code": "RAPID_FORWARDING",
            "ttl_sec": 3600,
            "scenario_id": "SCN-05",
            "synthetic_confirmation": True,
        },
        headers=headers,
    )
    assert hold.status_code == 200
    assert core.calls[-1][0] == "hold_transaction"
    assert core.calls[-1][1][1]["synthetic_confirmation"] is True

    release = client.post(
        "/demo/v1/cases/case-1/transactions/pending-txn/release",
        json={
            "txn_id": "pending-txn",
            "case_id": "case-1",
            "expected_version": 2,
            "operation_id": str(uuid.uuid4()),
            "reason_code": "BUSINESS_PEAK",
            "scenario_id": "SCN-05",
            "synthetic_confirmation": True,
        },
        headers=headers,
    )
    assert release.status_code == 200
    assert core.calls[-1][0] == "release_transaction"

    audit = client.get(
        "/demo/v1/audit?verify_chain=true&scenario_id=SCN-05&limit=20&offset=0"
    )
    assert audit.status_code == 200
    assert audit.json()["chain_valid"] is True
    assert core.calls[-1][0] == "audit_logs"
    assert core.calls[-1][1][0]["data_context"] == "SCENARIO_REPLAY"


def test_investigation_routes_require_operator_csrf_and_allowlisted_scenario(gateway):
    client, core = gateway
    headers = {"X-Requested-With": "MuleTraceDemo"}

    authorized = client.get("/demo/v1/scenarios/SCN-05/status")
    assert authorized.status_code == 200

    unauthenticated = TestClient(
        client.app,
        client=("127.0.0.1", 51002),
    ).get("/demo/v1/audit?scenario_id=SCN-05")
    assert unauthenticated.status_code == 401

    invalid = client.get("/demo/v1/scenarios/SCN-99/status")
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "INVALID_SCENARIO_ID"

    csrf = client.post(
        "/demo/v1/scenarios/SCN-05/reset",
        json={"operation_id": str(uuid.uuid4()), "expected_generation": 3},
    )
    assert csrf.status_code == 403
    assert csrf.json()["code"] == "ERR_CSRF_REQUIRED"

    mismatch = client.post(
        "/demo/v1/cases/case-1/transactions/pending-txn/hold",
        json={
            "txn_id": "other-txn",
            "case_id": "case-1",
            "expected_version": 1,
            "operation_id": str(uuid.uuid4()),
            "reason_code": "RAPID_FORWARDING",
            "ttl_sec": 3600,
            "scenario_id": "SCN-05",
            "synthetic_confirmation": True,
        },
        headers=headers,
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["code"] == "ERR_CASE_TXN_MISMATCH"
    assert not any(call[0] == "hold_transaction" for call in core.calls)


def test_core_client_uses_server_credentials_by_role_and_fixed_routes(monkeypatch):
    analyst_secret = "a" * 64
    auditor_secret = "b" * 64
    monkeypatch.setenv(
        CORE_ANALYST_KEYS_ENV,
        json.dumps(
            {
                "auditor_01": {"role": "AUDITOR", "secret": auditor_secret},
                "analyst_01": {"role": "ANALYST", "secret": analyst_secret},
            }
        ),
    )
    client = CoreApiClient("http://core.test")
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(
        client,
        "_client",
        lambda: httpx.Client(
            base_url=client.base_url,
            transport=httpx.MockTransport(handler),
        ),
    )

    assert client.audit_logs({"scenario_id": "SCN-05"}) == {"ok": True}
    assert requests[-1].url.path == "/audit"
    assert requests[-1].headers["Authorization"] == f"Bearer auditor_01:{auditor_secret}"

    assert client.step_scenario("SCN-05", {"operation_id": str(uuid.uuid4())}) == {"ok": True}
    assert requests[-1].url.path == "/replay/scenarios/SCN-05/start"
    assert requests[-1].headers["Authorization"] == f"Bearer analyst_01:{analyst_secret}"

    monkeypatch.setenv(
        CORE_ANALYST_KEYS_ENV,
        json.dumps({"auditor_01": {"role": "AUDITOR", "secret": auditor_secret}}),
    )
    with pytest.raises(CoreApiError) as error:
        client.hold_transaction("txn-1", {})
    assert error.value.code == "ERR_CORE_AUTH_UNCONFIGURED"
