import uuid
import pytest

from demo_gateway.investigation.mappers import (
    GatewayMappingError,
    build_audit_query,
    build_case_decision_body,
    build_hold_body,
    build_release_body,
    build_replay_reset_body,
    build_replay_step_body,
    build_trace_query,
    map_scenario_status_response,
    sanitize_error,
    validate_generation_match,
    validate_operator_session,
    validate_scenario_id,
)


def test_replay_step_and_reset_strict_allowlisting():
    op_id = str(uuid.uuid4())
    step_body = build_replay_step_body(
        operation_id=op_id,
        expected_generation=2,
        expected_step=1,
    )
    assert set(step_body.keys()) == {
        "operation_id",
        "expected_generation",
        "expected_step",
        "mode",
        "max_events",
    }
    assert step_body["mode"] == "step"
    assert step_body["max_events"] == 1

    reset_body = build_replay_reset_body(operation_id=op_id, expected_generation=2)
    assert set(reset_body.keys()) == {"operation_id", "expected_generation"}


def test_invalid_scenario_id_and_uuid_rejected():
    with pytest.raises(GatewayMappingError) as exc1:
        validate_scenario_id("SCN-99")
    assert exc1.value.code == "INVALID_SCENARIO_ID"

    with pytest.raises(GatewayMappingError) as exc2:
        build_replay_step_body(operation_id="not-a-uuid", expected_generation=1, expected_step=0)
    assert exc2.value.code == "INVALID_UUID"


def test_stale_generation_rejected():
    with pytest.raises(GatewayMappingError) as exc:
        validate_generation_match(expected_generation=1, actual_generation=2)
    assert exc.value.code == "STALE_GENERATION"
    assert exc.value.status_code == 409
    assert exc.value.retryable is True


def test_missing_session_and_unauthorized_mutation():
    with pytest.raises(GatewayMappingError) as exc1:
        validate_operator_session(None)
    assert exc1.value.code == "MISSING_SESSION"

    with pytest.raises(GatewayMappingError) as exc2:
        validate_operator_session({"session_id": "s1", "role": "CUSTOMER"})
    assert exc2.value.code == "FORBIDDEN_ROLE"

    with pytest.raises(GatewayMappingError) as exc3:
        validate_operator_session({"session_id": "s1", "role": "AUDITOR"}, require_analyst=True)
    assert exc3.value.code == "UNAUTHORIZED_MUTATION"


def test_trace_query_excludes_generation_and_maps_status():
    q = build_trace_query(
        seed_txn_id="TXN-1",
        start_ts=100,
        start_order=1,
        as_of_ts=200,
        as_of_order=5,
        scenario_id="SCN-06",
    )
    assert "generation" not in q
    assert q["data_context"] == "SCENARIO_REPLAY"

    mapped = map_scenario_status_response(
        {"scenario_id": "SCN-06", "generation": 1, "extra_secret": "hide-me"}
    )
    assert "extra_secret" not in mapped
    assert mapped["scenario_id"] == "SCN-06"


def test_case_hold_release_and_audit_queries():
    op_id = str(uuid.uuid4())
    dec = build_case_decision_body(
        operation_id=op_id,
        expected_version=3,
        decision="APPROVE",
        reason_code="SUSPICIOUS_MULE_PATTERN",
        scenario_id="SCN-05",
    )
    assert dec["expected_version"] == 3

    with pytest.raises(GatewayMappingError):
        build_hold_body(
            operation_id=op_id,
            case_id="CASE-1",
            expected_version=3,
            reason_code="HOLD",
            ttl_sec=3600,
            synthetic_confirmation=False,
        )

    hold = build_hold_body(
        operation_id=op_id,
        case_id="CASE-1",
        expected_version=3,
        reason_code="HOLD",
        ttl_sec=3600,
        synthetic_confirmation=True,
    )
    assert hold["synthetic_confirmation"] is True

    rel = build_release_body(
        operation_id=op_id,
        case_id="CASE-1",
        expected_version=4,
        reason_code="BUSINESS_PEAK",
        synthetic_confirmation=True,
    )
    assert rel["reason_code"] == "BUSINESS_PEAK"

    audit_q = build_audit_query(scenario_id="SCN-04", limit=500)
    assert audit_q["limit"] == 200
    assert audit_q["verify_chain"] is True


def test_sanitize_error_strips_credentials():
    err = sanitize_error(401, "Invalid Bearer analyst_01:secret123")
    assert "Bearer" not in err["message"]
    assert "secret123" not in err["message"]
    assert err["code"] == "HTTP_401"
    assert err["retryable"] is False
