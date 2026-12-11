"""Operator-authenticated gateway adapters for Issue #3 core routes."""

from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from demo_gateway.config import GatewaySettings
from demo_gateway.core_client import CoreApiClient, CoreApiError
from demo_gateway.security import (
    ActorContext,
    authenticate_operator,
    validate_mutation_origin_and_csrf,
)

from .mappers import (
    GatewayMappingError,
    build_audit_query,
    build_case_decision_body,
    build_evaluate_body,
    build_hold_body,
    build_release_body,
    build_replay_reset_body,
    build_replay_step_body,
    derive_trace_params_from_status,
    map_scenario_status_response,
    sanitize_error,
    validate_generation_match,
    validate_scenario_id,
)

_OPERATION_ID_PATTERN = (
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-"
    r"[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
)


class ScenarioStepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation_id: StrictStr = Field(pattern=_OPERATION_ID_PATTERN)
    expected_generation: StrictInt = Field(ge=0)
    expected_step: StrictInt = Field(ge=0)
    mode: Literal["step"] = "step"
    max_events: StrictInt = Field(default=1, ge=1, le=1)


class ScenarioResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation_id: StrictStr = Field(pattern=_OPERATION_ID_PATTERN)
    expected_generation: StrictInt = Field(ge=0)


class ScenarioEvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation_id: StrictStr = Field(pattern=_OPERATION_ID_PATTERN)
    generation: StrictInt = Field(ge=0)
    legitimate_activity_indicators: list[StrictStr] = Field(default_factory=list, max_length=16)


class CaseDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decision: Literal["APPROVE", "RELEASE", "OVERRIDE"]
    expected_version: StrictInt = Field(ge=1)
    operation_id: StrictStr = Field(pattern=_OPERATION_ID_PATTERN)
    reason_code: StrictStr = Field(min_length=1, max_length=80)
    data_context: Literal["SCENARIO_REPLAY"] = "SCENARIO_REPLAY"
    scenario_id: StrictStr = Field(min_length=1, max_length=32)


class CaseHoldRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    txn_id: StrictStr = Field(min_length=1, max_length=160)
    case_id: StrictStr = Field(min_length=1, max_length=160)
    expected_version: StrictInt = Field(ge=1)
    operation_id: StrictStr = Field(pattern=_OPERATION_ID_PATTERN)
    reason_code: StrictStr = Field(min_length=1, max_length=80)
    ttl_sec: StrictInt = Field(default=3600, ge=60, le=86400)
    data_context: Literal["SCENARIO_REPLAY"] = "SCENARIO_REPLAY"
    scenario_id: StrictStr = Field(min_length=1, max_length=32)
    synthetic_confirmation: Literal[True]


class CaseReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    txn_id: StrictStr = Field(min_length=1, max_length=160)
    case_id: StrictStr = Field(min_length=1, max_length=160)
    expected_version: StrictInt = Field(ge=1)
    operation_id: StrictStr = Field(pattern=_OPERATION_ID_PATTERN)
    reason_code: StrictStr = Field(min_length=1, max_length=80)
    data_context: Literal["SCENARIO_REPLAY"] = "SCENARIO_REPLAY"
    scenario_id: StrictStr = Field(min_length=1, max_length=32)
    synthetic_confirmation: Literal[True]


def _call_core(operation: Callable[..., dict[str, Any]], *args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        return operation(*args, **kwargs)
    except CoreApiError as exc:
        safe = sanitize_error(exc.status_code, exc.message)
        raise GatewayMappingError(
            exc.code,
            safe["message"],
            status_code=exc.status_code,
            retryable=exc.retryable,
        ) from exc


def create_investigation_router(
    settings: GatewaySettings,
    core_client: CoreApiClient,
) -> APIRouter:
    router = APIRouter(prefix="/demo/v1", tags=["investigation"])

    def require_operator(request: Request) -> ActorContext:
        return authenticate_operator(request, settings)

    def require_operator_mutation(request: Request) -> ActorContext:
        actor = authenticate_operator(request, settings)
        validate_mutation_origin_and_csrf(
            request,
            settings,
            auth_via_cookie=actor.auth_via_cookie,
        )
        return actor

    @router.get("/scenarios/{scenario_id}/status")
    def get_scenario_status(
        scenario_id: str,
        _actor: ActorContext = Depends(require_operator),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(scenario_id)
        status = _call_core(core_client.scenario_status, scenario)
        return map_scenario_status_response(status)

    @router.post("/scenarios/{scenario_id}/step")
    def step_scenario(
        scenario_id: str,
        body: ScenarioStepRequest,
        _actor: ActorContext = Depends(require_operator_mutation),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(scenario_id)
        upstream_body = build_replay_step_body(
            operation_id=body.operation_id,
            expected_generation=body.expected_generation,
            expected_step=body.expected_step,
        )
        result = _call_core(core_client.step_scenario, scenario, upstream_body)
        return map_scenario_status_response(result)

    @router.post("/scenarios/{scenario_id}/reset")
    def reset_scenario(
        scenario_id: str,
        body: ScenarioResetRequest,
        _actor: ActorContext = Depends(require_operator_mutation),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(scenario_id)
        upstream_body = build_replay_reset_body(
            operation_id=body.operation_id,
            expected_generation=body.expected_generation,
        )
        result = _call_core(core_client.reset_scenario, scenario, upstream_body)
        return map_scenario_status_response(result)

    @router.get("/scenarios/{scenario_id}/trace")
    def get_scenario_trace(
        scenario_id: str,
        generation: int | None = Query(default=None, ge=0),
        _actor: ActorContext = Depends(require_operator),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(scenario_id)
        status = _call_core(core_client.scenario_status, scenario)
        actual_generation = int(status["generation"])
        if generation is not None:
            validate_generation_match(generation, actual_generation)
        trace_params = derive_trace_params_from_status(status)
        if trace_params is None:
            raise GatewayMappingError(
                "TRACE_NOT_READY",
                "A settled seed transaction is required before tracing this scenario.",
                status_code=409,
                retryable=True,
            )
        result = _call_core(
            core_client.trace_account,
            trace_params["account_token"],
            trace_params["query"],
        )
        return {**result, "scenario_id": scenario, "generation": actual_generation}

    @router.post("/scenarios/{scenario_id}/evaluate")
    def evaluate_scenario(
        scenario_id: str,
        body: ScenarioEvaluationRequest,
        _actor: ActorContext = Depends(require_operator_mutation),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(scenario_id)
        status = _call_core(core_client.scenario_status, scenario)
        validate_generation_match(body.generation, int(status["generation"]))
        trace_params = derive_trace_params_from_status(status)
        if trace_params is None:
            raise GatewayMappingError(
                "EVALUATION_NOT_READY",
                "A settled seed transaction is required before evaluating this scenario.",
                status_code=409,
                retryable=True,
            )
        query = trace_params["query"]
        upstream_body = build_evaluate_body(
            seed_txn_id=query["seed_txn_id"],
            start_ts=query["start_ts"],
            start_order=query["start_order"],
            as_of_ts=query["as_of_ts"],
            as_of_order=query["as_of_order"],
            scenario_id=scenario,
            operation_id=body.operation_id,
            legitimate_activity_indicators=body.legitimate_activity_indicators,
        )
        return _call_core(
            core_client.evaluate_intervention,
            trace_params["account_token"],
            upstream_body,
        )

    @router.get("/cases/{case_id}")
    def get_case(
        case_id: str,
        scenario_id: str = Query(..., min_length=1, max_length=32),
        _actor: ActorContext = Depends(require_operator),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(scenario_id)
        return _call_core(
            core_client.get_intervention_case,
            case_id,
            {"data_context": "SCENARIO_REPLAY", "scenario_id": scenario},
        )

    @router.post("/cases/{case_id}/decision")
    def decide_case(
        case_id: str,
        body: CaseDecisionRequest,
        _actor: ActorContext = Depends(require_operator_mutation),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(body.scenario_id)
        upstream_body = build_case_decision_body(
            operation_id=body.operation_id,
            expected_version=body.expected_version,
            decision=body.decision,
            reason_code=body.reason_code,
            data_context=body.data_context,
            scenario_id=scenario,
        )
        return _call_core(core_client.decide_intervention, case_id, upstream_body)

    @router.post("/cases/{case_id}/transactions/{txn_id}/hold")
    def hold_transaction(
        case_id: str,
        txn_id: str,
        body: CaseHoldRequest,
        _actor: ActorContext = Depends(require_operator_mutation),
    ) -> dict[str, Any]:
        if body.case_id != case_id or body.txn_id != txn_id:
            raise GatewayMappingError(
                "ERR_CASE_TXN_MISMATCH",
                "Transaction and case path identifiers must match the request body.",
                status_code=409,
            )
        scenario = validate_scenario_id(body.scenario_id)
        upstream_body = build_hold_body(
            operation_id=body.operation_id,
            case_id=case_id,
            expected_version=body.expected_version,
            reason_code=body.reason_code,
            ttl_sec=body.ttl_sec,
            data_context=body.data_context,
            scenario_id=scenario,
            synthetic_confirmation=body.synthetic_confirmation,
        )
        return _call_core(core_client.hold_transaction, txn_id, upstream_body)

    @router.post("/cases/{case_id}/transactions/{txn_id}/release")
    def release_transaction(
        case_id: str,
        txn_id: str,
        body: CaseReleaseRequest,
        _actor: ActorContext = Depends(require_operator_mutation),
    ) -> dict[str, Any]:
        if body.case_id != case_id or body.txn_id != txn_id:
            raise GatewayMappingError(
                "ERR_CASE_TXN_MISMATCH",
                "Transaction and case path identifiers must match the request body.",
                status_code=409,
            )
        scenario = validate_scenario_id(body.scenario_id)
        upstream_body = build_release_body(
            operation_id=body.operation_id,
            case_id=case_id,
            expected_version=body.expected_version,
            reason_code=body.reason_code,
            data_context=body.data_context,
            scenario_id=scenario,
            synthetic_confirmation=body.synthetic_confirmation,
        )
        return _call_core(core_client.release_transaction, txn_id, upstream_body)

    @router.get("/audit")
    def get_audit_logs(
        scenario_id: str = Query(..., min_length=1, max_length=32),
        action: str | None = Query(default=None, min_length=1, max_length=80),
        verify_chain: bool = True,
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        _actor: ActorContext = Depends(require_operator),
    ) -> dict[str, Any]:
        scenario = validate_scenario_id(scenario_id)
        params = build_audit_query(
            verify_chain=verify_chain,
            data_context="SCENARIO_REPLAY",
            scenario_id=scenario,
            action=action,
            limit=limit,
            offset=offset,
        )
        return _call_core(core_client.audit_logs, params)

    return router
