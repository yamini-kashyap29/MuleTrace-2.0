"""Server-side orchestration and response normalization for Issue #3 gateway routes.

Reuses strict request builders and validators from ``demo_gateway.investigation.mappers``
and enforces loopback operator authorization, generation/step/version validation, and
strict isolation from primary mobile payments.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from demo_gateway.core_client import CoreApiClient, CoreApiError
from demo_gateway.investigation.mappers import (
    ALLOWED_SCENARIO_IDS,
    GatewayMappingError,
    build_audit_query,
    build_case_decision_body,
    build_evaluate_body,
    build_hold_body,
    build_release_body,
    build_replay_reset_body,
    build_replay_step_body,
    derive_eligible_hold_target,
    derive_trace_params_from_status,
    map_scenario_status_response,
    validate_generation_match,
    validate_scenario_id,
    validate_uuid,
)

# Thread-safe in-memory metadata cache bridging core case fields and UI expectations.
# Stores only non-secret synthetic case metadata (never credentials or raw account IDs).
_CACHE_LOCK = threading.Lock()
_CASE_META_CACHE: dict[str, dict[str, Any]] = {}
_LAST_ACTIVE_SCENARIO: str = "SCN-06"


def _remember_active_scenario(scenario_id: str) -> None:
    global _LAST_ACTIVE_SCENARIO
    with _CACHE_LOCK:
        _LAST_ACTIVE_SCENARIO = scenario_id


def _get_last_active_scenario() -> str:
    with _CACHE_LOCK:
        return _LAST_ACTIVE_SCENARIO


def _clear_scenario_cache(scenario_id: str) -> None:
    with _CACHE_LOCK:
        to_delete = [
            cid for cid, meta in _CASE_META_CACHE.items() if meta.get("scenario_id") == scenario_id
        ]
        for cid in to_delete:
            _CASE_META_CACHE.pop(cid, None)


def _derive_risk_provenance(
    *,
    raw_provenance: dict[str, Any] | None,
    scenario_id: str | None,
    data_context: str | None,
) -> str:
    source = str((raw_provenance or {}).get("evidence_source") or "")
    if source.startswith("scenario_fixture") or data_context == "SCENARIO_REPLAY":
        if source == "unavailable" or source == "none":
            return "UNAVAILABLE"
        if scenario_id == "SCN-06":
            return "UNAVAILABLE"
        return "SCENARIO_FIXTURE"
    if source.startswith("local_xgb"):
        return "TRAINED_MODEL"
    return "UNAVAILABLE"


def _normalize_case_response(
    raw_payload: dict[str, Any],
    *,
    scenario_id: str | None = None,
    evaluation_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Merge core case + policy fields into the exact shape consumed by Raksha's
    CaseReviewPanel / useCaseReview (both top-level and nested ``case``).
    """
    raw_case = dict(raw_payload.get("case") or {})
    case_id = raw_case.get("case_id") or raw_payload.get("case_id")

    with _CACHE_LOCK:
        cached = dict(_CASE_META_CACHE.get(str(case_id), {})) if case_id else {}

    resolved_scenario = (
        scenario_id
        or raw_case.get("scenario_id")
        or raw_payload.get("scenario_id")
        or cached.get("scenario_id")
    )
    data_context = raw_case.get("data_context") or raw_payload.get("data_context") or "SCENARIO_REPLAY"

    # Extract policy evaluation fields when present in /evaluate response
    if evaluation_meta is not None:
        meta = dict(evaluation_meta)
    elif "combined_risk" in raw_payload or "evidence_completeness" in raw_payload:
        provenance_obj = raw_payload.get("model_provenance") or raw_case.get("score_provenance") or {}
        reasons = list(raw_payload.get("reason_codes") or raw_case.get("reason_codes") or [])
        if raw_payload.get("status") == "MISSING_RISK_EVIDENCE" and "MISSING_RISK_EVIDENCE" not in reasons:
            reasons.append("MISSING_RISK_EVIDENCE")
        risk_prov = _derive_risk_provenance(
            raw_provenance=provenance_obj,
            scenario_id=resolved_scenario,
            data_context=data_context,
        )
        if "MISSING_RISK_EVIDENCE" in reasons:
            risk_prov = "UNAVAILABLE"
        meta = {
            "scenario_id": resolved_scenario,
            "risk_score": raw_payload.get("combined_risk"),
            "risk_provenance": risk_prov,
            "evidence_completeness": raw_payload.get("evidence_completeness") or "UNKNOWN",
            "attributed_amount_paise": (
                raw_payload.get("attributed_amount_paise")
                if raw_payload.get("attributed_amount_paise") is not None
                else raw_case.get("amount_paise")
            ),
            "approved_reason_codes": list(reasons),
        }
    else:
        meta = dict(cached)
        if not meta:
            provenance_obj = raw_case.get("score_provenance") or {}
            reasons = raw_case.get("reason_codes") or []
            meta = {
                "scenario_id": resolved_scenario,
                "risk_score": raw_case.get("risk_score"),
                "risk_provenance": _derive_risk_provenance(
                    raw_provenance=provenance_obj,
                    scenario_id=resolved_scenario,
                    data_context=data_context,
                ),
                "evidence_completeness": "COMPLETE" if raw_case.get("amount_paise") is not None else "UNKNOWN",
                "attributed_amount_paise": raw_case.get("amount_paise"),
                "approved_reason_codes": list(reasons),
            }

    if case_id:
        with _CACHE_LOCK:
            _CASE_META_CACHE[str(case_id)] = {
                **cached,
                **meta,
                "scenario_id": resolved_scenario,
            }

    enforcement_status = (
        raw_payload.get("enforcement_status")
        or raw_case.get("enforcement_state")
        or raw_case.get("enforced_level")
        or "NONE"
    )
    approved_reasons = list(
        meta.get("approved_reason_codes")
        or raw_case.get("reason_codes")
        or []
    )

    normalized_case = {
        **raw_case,
        "case_id": case_id,
        "scenario_id": resolved_scenario,
        "data_context": data_context,
        "risk_score": meta.get("risk_score"),
        "risk_provenance": meta.get("risk_provenance") or "UNAVAILABLE",
        "evidence_completeness": meta.get("evidence_completeness") or "UNKNOWN",
        "attributed_amount_paise": (
            meta.get("attributed_amount_paise")
            if meta.get("attributed_amount_paise") is not None
            else raw_case.get("amount_paise")
        ),
        "approved_reason_codes": list(approved_reasons),
        "enforcement_status": enforcement_status,
    }

    out = {
        **normalized_case,
        "case": normalized_case,
        "enforcement_status": enforcement_status,
        "idempotent_replay": bool(raw_payload.get("idempotent_replay", False)),
        "synthetic_demo": True,
    }
    if "ledger_result" in raw_payload:
        out["ledger_result"] = raw_payload["ledger_result"]
    return out


def _resolve_case_context(
    core_client: CoreApiClient,
    case_id: str,
    *,
    scenario_id: str | None = None,
) -> tuple[str, dict[str, Any]]:
    if scenario_id is not None:
        validate_scenario_id(scenario_id)
        res = core_client.get_case(
            case_id,
            {"data_context": "SCENARIO_REPLAY", "scenario_id": scenario_id},
        )
        return scenario_id, res

    with _CACHE_LOCK:
        cached_scn = (_CASE_META_CACHE.get(case_id) or {}).get("scenario_id")
    candidates = [cached_scn] if cached_scn in ALLOWED_SCENARIO_IDS else []
    for scn in ("SCN-05", "SCN-04", "SCN-06"):
        if scn not in candidates:
            candidates.append(scn)

    last_err: CoreApiError | None = None
    for scn in candidates:
        try:
            res = core_client.get_case(
                case_id,
                {"data_context": "SCENARIO_REPLAY", "scenario_id": scn},
            )
            return scn, res
        except CoreApiError as exc:
            if exc.status_code == 404:
                last_err = exc
                continue
            raise
    if last_err is not None:
        raise last_err
    raise GatewayMappingError("ERR_CASE_NOT_FOUND", "Case was not found.", status_code=404)


def get_scenario_status(core_client: CoreApiClient, scenario_id: str) -> dict[str, Any]:
    validate_scenario_id(scenario_id)
    _remember_active_scenario(scenario_id)
    raw = core_client.get_scenario_status(scenario_id)
    return map_scenario_status_response(raw)


def step_scenario(
    core_client: CoreApiClient,
    scenario_id: str,
    *,
    operation_id: str,
    expected_generation: int,
    expected_step: int,
) -> dict[str, Any]:
    validate_scenario_id(scenario_id)
    _remember_active_scenario(scenario_id)
    current = core_client.get_scenario_status(scenario_id)
    validate_generation_match(int(expected_generation), int(current.get("generation", -1)))
    if int(expected_step) != int(current.get("current_step", -1)):
        raise GatewayMappingError(
            "STALE_STEP",
            "Scenario step changed on the server; refresh status before stepping.",
            status_code=409,
            retryable=True,
        )
    body = build_replay_step_body(
        operation_id=operation_id,
        expected_generation=expected_generation,
        expected_step=expected_step,
    )
    core_client.step_scenario(scenario_id, body)
    # Re-read cumulative scenario status so events_processed always includes all
    # processed events (including the settled seed) rather than just the single delta event.
    cumulative = core_client.get_scenario_status(scenario_id)
    return map_scenario_status_response(cumulative)


def reset_scenario(
    core_client: CoreApiClient,
    scenario_id: str,
    *,
    operation_id: str,
    expected_generation: int,
) -> dict[str, Any]:
    validate_scenario_id(scenario_id)
    _remember_active_scenario(scenario_id)
    current = core_client.get_scenario_status(scenario_id)
    validate_generation_match(int(expected_generation), int(current.get("generation", -1)))
    body = build_replay_reset_body(
        operation_id=operation_id,
        expected_generation=expected_generation,
    )
    updated = core_client.reset_scenario(scenario_id, body)
    _clear_scenario_cache(scenario_id)
    return map_scenario_status_response(updated)


def get_scenario_trace(
    core_client: CoreApiClient,
    scenario_id: str,
    *,
    generation: int | None = None,
) -> dict[str, Any]:
    validate_scenario_id(scenario_id)
    _remember_active_scenario(scenario_id)
    status_resp = core_client.get_scenario_status(scenario_id)
    actual_gen = int(status_resp.get("generation", 0))
    if generation is not None:
        validate_generation_match(int(generation), actual_gen)

    derived = derive_trace_params_from_status(status_resp)
    if derived is None:
        raise GatewayMappingError(
            "SEED_NOT_SETTLED",
            "Tracing will be available once the first transfer has settled.",
            status_code=409,
            retryable=False,
        )
    trace_res = core_client.get_trace(derived["account_token"], derived["query"])
    return {
        **trace_res,
        "scenario_id": scenario_id,
        "generation": actual_gen,
    }


def evaluate_scenario(
    core_client: CoreApiClient,
    scenario_id: str,
    *,
    operation_id: str,
    generation: int | None = None,
    legitimate_activity_indicators: list[str] | None = None,
) -> dict[str, Any]:
    validate_scenario_id(scenario_id)
    validate_uuid(operation_id, "operation_id")
    _remember_active_scenario(scenario_id)

    status_resp = core_client.get_scenario_status(scenario_id)
    actual_gen = int(status_resp.get("generation", 0))
    if generation is not None:
        validate_generation_match(int(generation), actual_gen)

    derived = derive_trace_params_from_status(status_resp)
    if derived is None:
        raise GatewayMappingError(
            "SEED_NOT_SETTLED",
            "Complete at least one settled transfer step before evaluating a case.",
            status_code=409,
            retryable=False,
        )

    indicators = legitimate_activity_indicators
    if indicators is None and scenario_id == "SCN-04":
        indicators = ["BUSINESS_PEAK"]

    query = derived["query"]
    eval_body = build_evaluate_body(
        seed_txn_id=query["seed_txn_id"],
        start_ts=query["start_ts"],
        start_order=query["start_order"],
        as_of_ts=query["as_of_ts"],
        as_of_order=query["as_of_order"],
        scenario_id=scenario_id,
        operation_id=operation_id,
        data_context="SCENARIO_REPLAY",
        legitimate_activity_indicators=indicators,
    )
    raw = core_client.evaluate_intervention(derived["account_token"], eval_body)
    return _normalize_case_response(raw, scenario_id=scenario_id)


def get_case_detail(
    core_client: CoreApiClient,
    case_id: str,
    *,
    scenario_id: str | None = None,
) -> dict[str, Any]:
    resolved_scn, raw = _resolve_case_context(core_client, case_id, scenario_id=scenario_id)
    return _normalize_case_response(raw, scenario_id=resolved_scn)


def decide_case(
    core_client: CoreApiClient,
    case_id: str,
    *,
    decision: str,
    expected_version: int,
    operation_id: str,
    reason_code: str,
    data_context: str = "SCENARIO_REPLAY",
    scenario_id: str | None = None,
) -> dict[str, Any]:
    if data_context != "SCENARIO_REPLAY":
        raise GatewayMappingError(
            "UNSUPPORTED_CONTEXT",
            "Only SCENARIO_REPLAY case decisions are supported through the investigation gateway.",
            status_code=422,
        )
    resolved_scn, _ = _resolve_case_context(core_client, case_id, scenario_id=scenario_id)
    body = build_case_decision_body(
        operation_id=operation_id,
        expected_version=expected_version,
        decision=decision,
        reason_code=reason_code,
        data_context="SCENARIO_REPLAY",
        scenario_id=resolved_scn,
    )
    raw = core_client.decide_case(case_id, body)
    return _normalize_case_response(raw, scenario_id=resolved_scn)


def hold_case_transaction(
    core_client: CoreApiClient,
    case_id: str,
    *,
    txn_id: str | None,
    body_case_id: str | None,
    expected_version: int,
    operation_id: str,
    reason_code: str,
    ttl_sec: int = 3600,
    data_context: str = "SCENARIO_REPLAY",
    scenario_id: str | None = None,
    synthetic_confirmation: bool = False,
) -> dict[str, Any]:
    if body_case_id and body_case_id != case_id:
        raise GatewayMappingError(
            "CASE_ID_MISMATCH",
            "Body case_id must match URL case_id.",
            status_code=400,
        )
    if data_context != "SCENARIO_REPLAY":
        raise GatewayMappingError(
            "UNSUPPORTED_CONTEXT",
            "Only SCENARIO_REPLAY holds are supported through the investigation gateway.",
            status_code=422,
        )

    resolved_scn, case_payload = _resolve_case_context(core_client, case_id, scenario_id=scenario_id)
    raw_case = case_payload.get("case") or {}
    status_resp = core_client.get_scenario_status(resolved_scn)

    # Allow idempotent replay if already bound/enforced on the same operation_id
    if (
        raw_case.get("workflow_state") == "ENFORCED"
        and raw_case.get("last_operation_id") == operation_id
        and raw_case.get("enforcement_txn_id")
    ):
        target_txn_id = str(raw_case["enforcement_txn_id"])
    else:
        eligible = derive_eligible_hold_target(status_resp, raw_case)
        if eligible is None:
            raise GatewayMappingError(
                "ERR_NO_ELIGIBLE_HOLD_TARGET",
                "No pending outbound transaction is eligible for a case-bound hold in this scenario.",
                status_code=409,
            )
        eligible_txn_id = str(eligible["txn_id"])
        if txn_id and txn_id != eligible_txn_id:
            raise GatewayMappingError(
                "ERR_TXN_NOT_ELIGIBLE",
                "Requested transaction does not match the eligible pending outbound transaction for this case.",
                status_code=409,
            )
        target_txn_id = eligible_txn_id

    hold_body = build_hold_body(
        operation_id=operation_id,
        case_id=case_id,
        expected_version=expected_version,
        reason_code=reason_code,
        ttl_sec=ttl_sec,
        data_context="SCENARIO_REPLAY",
        scenario_id=resolved_scn,
        synthetic_confirmation=synthetic_confirmation,
    )
    raw = core_client.hold_transaction(target_txn_id, hold_body)
    return _normalize_case_response(raw, scenario_id=resolved_scn)


def release_case_transaction(
    core_client: CoreApiClient,
    case_id: str,
    *,
    txn_id: str | None,
    body_case_id: str | None,
    expected_version: int,
    operation_id: str,
    reason_code: str,
    data_context: str = "SCENARIO_REPLAY",
    scenario_id: str | None = None,
    synthetic_confirmation: bool = False,
) -> dict[str, Any]:
    if body_case_id and body_case_id != case_id:
        raise GatewayMappingError(
            "CASE_ID_MISMATCH",
            "Body case_id must match URL case_id.",
            status_code=400,
        )
    if data_context != "SCENARIO_REPLAY":
        raise GatewayMappingError(
            "UNSUPPORTED_CONTEXT",
            "Only SCENARIO_REPLAY releases are supported through the investigation gateway.",
            status_code=422,
        )

    resolved_scn, case_payload = _resolve_case_context(core_client, case_id, scenario_id=scenario_id)
    raw_case = case_payload.get("case") or {}
    bound_txn_id = raw_case.get("enforcement_txn_id")
    if bound_txn_id:
        if txn_id and txn_id != bound_txn_id:
            raise GatewayMappingError(
                "ERR_CASE_TXN_MISMATCH",
                "Requested transaction is not bound to this case.",
                status_code=409,
            )
        target_txn_id = str(bound_txn_id)
    elif txn_id:
        target_txn_id = str(txn_id)
    else:
        raise GatewayMappingError(
            "ERR_NOT_CASE_HELD",
            "No held transaction is bound to this case.",
            status_code=409,
        )

    release_body = build_release_body(
        operation_id=operation_id,
        case_id=case_id,
        expected_version=expected_version,
        reason_code=reason_code,
        data_context="SCENARIO_REPLAY",
        scenario_id=resolved_scn,
        synthetic_confirmation=synthetic_confirmation,
    )
    raw = core_client.release_transaction(target_txn_id, release_body)
    return _normalize_case_response(raw, scenario_id=resolved_scn)


def get_audit_records(
    core_client: CoreApiClient,
    *,
    verify_chain: bool = True,
    data_context: str = "SCENARIO_REPLAY",
    scenario_id: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    if data_context not in ("PRIMARY_SYNTHETIC", "ISOLATED_REPLAY", "SCENARIO_REPLAY"):
        raise GatewayMappingError(
            "UNSUPPORTED_CONTEXT",
            f"Audit data_context '{data_context}' is not supported.",
            status_code=422,
        )
    resolved_scn = scenario_id
    if data_context == "SCENARIO_REPLAY" and not resolved_scn:
        resolved_scn = _get_last_active_scenario()
    elif data_context != "SCENARIO_REPLAY":
        resolved_scn = None

    query = build_audit_query(
        verify_chain=verify_chain,
        data_context=data_context,
        scenario_id=resolved_scn,
        action=action,
        limit=limit,
        offset=offset,
    )
    raw = core_client.get_audit(query)

    normalized_items: list[dict[str, Any]] = []
    for item in raw.get("items") or []:
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        ts_val = item.get("timestamp")
        occurred_at = (
            datetime.fromtimestamp(int(ts_val), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if isinstance(ts_val, int) and ts_val >= 0
            else None
        )
        target_id = str(item.get("target_id") or "")
        target_token = (
            details.get("account_token")
            or details.get("src_token")
            or (target_id if target_id.startswith("tok_") else None)
        )
        outcome = (
            details.get("status")
            or details.get("decision")
            or details.get("enforcement_state")
            or details.get("error_code")
            or details.get("reason")
            or "RECORDED"
        )
        normalized_items.append(
            {
                "seq": item.get("seq"),
                "event_id": item.get("event_id"),
                "timestamp": ts_val,
                "occurred_at": occurred_at,
                "action": item.get("action"),
                "actor_role": item.get("actor_type"),
                "target_type": item.get("target_type"),
                "target_id": target_id,
                "target_token": target_token,
                "txn_id": details.get("txn_id") or (target_id if item.get("target_type") == "TRANSACTION" else None),
                "case_id": details.get("case_id") or (target_id if item.get("target_type") == "CASE" else None),
                "outcome": str(outcome),
                "data_context": raw.get("data_context", data_context),
                "scenario_id": raw.get("scenario_id", resolved_scn),
                "entry_hash": item.get("entry_hash"),
            }
        )

    return {
        "total": raw.get("total", len(normalized_items)),
        "limit": raw.get("limit", limit),
        "offset": raw.get("offset", offset),
        "chain_valid": raw.get("chain_valid"),
        "checked_count": raw.get("checked_count", 0),
        "first_invalid_seq": raw.get("first_invalid_seq"),
        "chain_reason": raw.get("chain_reason"),
        "chain_guarantee": raw.get("chain_guarantee", "tamper_evident_unanchored_sha256_chain"),
        "data_context": raw.get("data_context", data_context),
        "scenario_id": raw.get("scenario_id", resolved_scn),
        "items": normalized_items,
    }
