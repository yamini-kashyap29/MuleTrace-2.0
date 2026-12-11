"""Agreed Issue #3 investigation request/response mappers for demo_gateway."""

from .mappers import (
    ALLOWED_SCENARIO_IDS,
    GatewayMappingError,
    build_audit_query,
    build_case_decision_body,
    build_evaluate_body,
    build_hold_body,
    build_release_body,
    build_replay_reset_body,
    build_replay_step_body,
    build_trace_query,
    derive_trace_params_from_status,
    map_scenario_status_response,
    sanitize_error,
    validate_generation_match,
    validate_operator_session,
    validate_scenario_id,
    validate_uuid,
)

__all__ = [
    "ALLOWED_SCENARIO_IDS",
    "GatewayMappingError",
    "build_audit_query",
    "build_case_decision_body",
    "build_hold_body",
    "build_release_body",
    "build_replay_reset_body",
    "build_replay_step_body",
    "build_trace_query",
    "map_scenario_status_response",
    "sanitize_error",
    "validate_generation_match",
    "validate_operator_session",
    "validate_scenario_id",
    "validate_uuid",
]
