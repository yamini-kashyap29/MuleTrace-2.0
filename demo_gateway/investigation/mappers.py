"""Strict request construction and response mapping for Issue #3 gateway routes.

Maps /demo/v1/* investigation operations to existing core FastAPI routes without
forwarding gateway-only fields or exposing analyst credentials.
"""

from __future__ import annotations

import uuid
from typing import Any, Mapping

ALLOWED_SCENARIO_IDS = frozenset({"SCN-04", "SCN-05", "SCN-06"})
ALLOWED_SCENARIO_STATUS_FIELDS = (
    "scenario_id",
    "generation",
    "current_step",
    "total_events",
    "remaining_events",
    "seed_txn_id",
    "events_processed",
    "risk_provenance",
    "data_context",
)


class GatewayMappingError(ValueError):
    """Raised when a gateway investigation input fails strict validation."""

    def __init__(self, code: str, message: str, status_code: int = 400, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


def validate_scenario_id(scenario_id: str) -> str:
    if scenario_id not in ALLOWED_SCENARIO_IDS:
        raise GatewayMappingError(
            code="INVALID_SCENARIO_ID",
            message=f"Scenario '{scenario_id}' is not allowlisted.",
            status_code=400,
        )
    return scenario_id


def validate_uuid(value: str, field_name: str = "operation_id") -> str:
    try:
        parsed = uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise GatewayMappingError(
            code="INVALID_UUID",
            message=f"{field_name} must be a valid UUID.",
            status_code=400,
        ) from exc
    return str(parsed)


def validate_operator_session(session: Mapping[str, Any] | None, *, require_analyst: bool = False) -> None:
    if not session or not session.get("session_id"):
        raise GatewayMappingError(
            code="MISSING_SESSION",
            message="Active demo session is required.",
            status_code=401,
        )
    role = str(session.get("role", "")).upper()
    if role not in {"OPERATOR", "ANALYST", "AUDITOR"}:
        raise GatewayMappingError(
            code="FORBIDDEN_ROLE",
            message="Operator session required for investigation routes.",
            status_code=403,
        )
    if require_analyst and role == "AUDITOR":
        raise GatewayMappingError(
            code="UNAUTHORIZED_MUTATION",
            message="Auditor role is read-only and cannot perform mutations.",
            status_code=403,
        )


def validate_generation_match(expected_generation: int, actual_generation: int) -> None:
    if expected_generation != actual_generation:
        raise GatewayMappingError(
            code="STALE_GENERATION",
            message="Scenario generation changed; refresh status before retrying.",
            status_code=409,
            retryable=True,
        )


def build_replay_step_body(*, operation_id: str, expected_generation: int, expected_step: int) -> dict[str, Any]:
    return {
        "operation_id": validate_uuid(operation_id, "operation_id"),
        "expected_generation": int(expected_generation),
        "expected_step": int(expected_step),
        "mode": "step",
        "max_events": 1,
    }


def build_replay_reset_body(*, operation_id: str, expected_generation: int) -> dict[str, Any]:
    return {
        "operation_id": validate_uuid(operation_id, "operation_id"),
        "expected_generation": int(expected_generation),
    }


def map_scenario_status_response(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {field: raw.get(field) for field in ALLOWED_SCENARIO_STATUS_FIELDS}


def build_trace_query(
    *,
    seed_txn_id: str,
    start_ts: int,
    start_order: int,
    as_of_ts: int,
    as_of_order: int,
    scenario_id: str,
) -> dict[str, Any]:
    validate_scenario_id(scenario_id)
    return {
        "seed_txn_id": str(seed_txn_id),
        "start_ts": int(start_ts),
        "start_order": int(start_order),
        "as_of_ts": int(as_of_ts),
        "as_of_order": int(as_of_order),
        "data_context": "SCENARIO_REPLAY",
        "scenario_id": scenario_id,
    }


def derive_trace_params_from_status(status_response: Mapping[str, Any]) -> dict[str, Any] | None:
    """Derive core GET /trace/{account_token} path and query params from scenario status.

    Returns None if no settled seed event exists yet.
    """
    scenario_id = validate_scenario_id(str(status_response.get("scenario_id", "")))
    seed_txn_id = status_response.get("seed_txn_id")
    events = status_response.get("events_processed") or []
    if not seed_txn_id or not events:
        return None

    seed_event = next((ev for ev in events if ev.get("txn_id") == seed_txn_id), None)
    if not seed_event:
        return None

    if str(seed_event.get("status", "")).upper() not in {"SETTLED", "COMPLETED"}:
        return None

    account_token = seed_event.get("dst_account_token")
    if not account_token:
        raise GatewayMappingError(
            code="MISSING_SEED_TOKEN",
            message="Settled seed event is missing dst_account_token.",
            status_code=502,
        )

    latest_event = events[-1]
    as_of_ts = latest_event.get("effective_ts")
    as_of_order = latest_event.get("accepted_event_order") or latest_event.get("ledger_event_order")

    query = build_trace_query(
        seed_txn_id=str(seed_txn_id),
        start_ts=int(seed_event["effective_ts"]),
        start_order=int(seed_event["ledger_event_order"]),
        as_of_ts=int(as_of_ts),
        as_of_order=int(as_of_order),
        scenario_id=scenario_id,
    )
    return {
        "account_token": str(account_token),
        "query": query,
    }


def build_evaluate_body(
    *,
    seed_txn_id: str,
    start_ts: int,
    start_order: int,
    as_of_ts: int,
    as_of_order: int,
    scenario_id: str,
    operation_id: str,
    data_context: str = "SCENARIO_REPLAY",
    legitimate_activity_indicators: list[str] | None = None,
) -> dict[str, Any]:
    """Build strict POST /interventions/{account_token}/evaluate request body."""
    validate_scenario_id(scenario_id)
    body: dict[str, Any] = {
        "seed_txn_id": str(seed_txn_id),
        "start_ts": int(start_ts),
        "start_order": int(start_order),
        "as_of_ts": int(as_of_ts),
        "as_of_order": int(as_of_order),
        "data_context": str(data_context),
        "scenario_id": scenario_id,
        "operation_id": validate_uuid(operation_id, "operation_id"),
    }
    if legitimate_activity_indicators:
        body["legitimate_activity_indicators"] = [
            str(item) for item in legitimate_activity_indicators
        ]
    return body


def build_case_decision_body(
    *,
    operation_id: str,
    expected_version: int,
    decision: str,
    reason_code: str,
    data_context: str = "SCENARIO_REPLAY",
    scenario_id: str | None = None,
) -> dict[str, Any]:
    if scenario_id is not None:
        validate_scenario_id(scenario_id)
    body: dict[str, Any] = {
        "operation_id": validate_uuid(operation_id, "operation_id"),
        "expected_version": int(expected_version),
        "decision": str(decision),
        "reason_code": str(reason_code),
        "data_context": str(data_context),
    }
    if scenario_id is not None:
        body["scenario_id"] = scenario_id
    return body


def build_hold_body(
    *,
    operation_id: str,
    case_id: str,
    expected_version: int,
    reason_code: str,
    ttl_sec: int = 3600,
    data_context: str = "SCENARIO_REPLAY",
    scenario_id: str | None = None,
    synthetic_confirmation: bool,
) -> dict[str, Any]:
    if synthetic_confirmation is not True:
        raise GatewayMappingError(
            code="CONFIRMATION_REQUIRED",
            message="Explicit operator confirmation is required.",
            status_code=400,
        )
    ttl = int(ttl_sec)
    if ttl < 60 or ttl > 86400:
        raise GatewayMappingError(
            code="UNSUPPORTED_TTL",
            message="ttl_sec must be between 60 and 86400 seconds.",
            status_code=400,
        )
    if scenario_id is not None:
        validate_scenario_id(scenario_id)
    body: dict[str, Any] = {
        "operation_id": validate_uuid(operation_id, "operation_id"),
        "case_id": str(case_id),
        "expected_version": int(expected_version),
        "reason_code": str(reason_code),
        "ttl_sec": ttl,
        "data_context": str(data_context),
        "synthetic_confirmation": True,
    }
    if scenario_id is not None:
        body["scenario_id"] = scenario_id
    return body


def build_release_body(
    *,
    operation_id: str,
    case_id: str,
    expected_version: int,
    reason_code: str,
    data_context: str = "SCENARIO_REPLAY",
    scenario_id: str | None = None,
    synthetic_confirmation: bool,
) -> dict[str, Any]:
    if synthetic_confirmation is not True:
        raise GatewayMappingError(
            code="CONFIRMATION_REQUIRED",
            message="Explicit operator confirmation is required.",
            status_code=400,
        )
    if scenario_id is not None:
        validate_scenario_id(scenario_id)
    body: dict[str, Any] = {
        "operation_id": validate_uuid(operation_id, "operation_id"),
        "case_id": str(case_id),
        "expected_version": int(expected_version),
        "reason_code": str(reason_code),
        "data_context": str(data_context),
        "synthetic_confirmation": True,
    }
    if scenario_id is not None:
        body["scenario_id"] = scenario_id
    return body


def derive_eligible_hold_target(
    status_response: Mapping[str, Any],
    case_data: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Derive the eligible outgoing pending transaction for case-bound hold."""
    seed_txn_id = status_response.get("seed_txn_id")
    target_account = case_data.get("account_token")
    events = status_response.get("events_processed") or []
    for ev in events:
        txn_id = ev.get("txn_id")
        if not txn_id or txn_id == seed_txn_id:
            continue
        if target_account and ev.get("src_account_token") != target_account:
            continue
        status_upper = str(ev.get("status", "")).upper()
        if status_upper in {"PENDING", "VALIDATED_PENDING_PROCESSING"}:
            return ev
    return None


def build_audit_query(
    *,
    verify_chain: bool = True,
    data_context: str | None = None,
    scenario_id: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    if scenario_id is not None:
        validate_scenario_id(scenario_id)
    query: dict[str, Any] = {
        "verify_chain": bool(verify_chain),
        "limit": max(1, min(int(limit), 200)),
        "offset": max(0, int(offset)),
    }
    if data_context:
        query["data_context"] = str(data_context)
    if scenario_id:
        query["scenario_id"] = scenario_id
    if action:
        query["action"] = str(action)
    return query


def sanitize_error(status_code: int, detail: str | None = None) -> dict[str, Any]:
    """Return a sanitized {code, message, retryable} error without secrets."""
    safe_msg = str(detail or "Gateway request failed.")
    for secret_marker in ("Bearer ", "analyst_", "MULETRACE_"):
        if secret_marker in safe_msg:
            safe_msg = "Upstream authorization or configuration error."
            break
    return {
        "code": f"HTTP_{int(status_code)}",
        "message": safe_msg,
        "retryable": int(status_code) in {408, 409, 429, 502, 503, 504},
    }
