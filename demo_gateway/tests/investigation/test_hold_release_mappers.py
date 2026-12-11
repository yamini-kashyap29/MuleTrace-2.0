import uuid
import pytest

from demo_gateway.investigation.mappers import (
    GatewayMappingError,
    build_hold_body,
    build_release_body,
    derive_eligible_hold_target,
)


def test_derive_eligible_hold_target_excludes_seed_and_requires_pending():
    status = {
        "seed_txn_id": "TXN-SEED",
        "events_processed": [
            {"txn_id": "TXN-SEED", "src_account_token": "tok_pytm", "status": "SETTLED"},
            {"txn_id": "TXN-OUT", "src_account_token": "tok_pytm", "status": "PENDING"},
        ],
    }
    target = derive_eligible_hold_target(status, {"account_token": "tok_pytm"})
    assert target["txn_id"] == "TXN-OUT"

    wrong_acct = derive_eligible_hold_target(status, {"account_token": "tok_other"})
    assert wrong_acct is None


def test_hold_rejects_unsupported_ttl_and_includes_context():
    op_id = str(uuid.uuid4())
    with pytest.raises(GatewayMappingError) as exc:
        build_hold_body(
            operation_id=op_id,
            case_id="C-1",
            expected_version=2,
            reason_code="RAPID_FORWARDING",
            ttl_sec=10,
            scenario_id="SCN-05",
            synthetic_confirmation=True,
        )
    assert exc.value.code == "UNSUPPORTED_TTL"

    body = build_hold_body(
        operation_id=op_id,
        case_id="C-1",
        expected_version=2,
        reason_code="RAPID_FORWARDING",
        ttl_sec=3600,
        scenario_id="SCN-05",
        synthetic_confirmation=True,
    )
    assert body["data_context"] == "SCENARIO_REPLAY"
    assert body["scenario_id"] == "SCN-05"


def test_release_includes_context_and_confirmation():
    op_id = str(uuid.uuid4())
    body = build_release_body(
        operation_id=op_id,
        case_id="C-1",
        expected_version=3,
        reason_code="VERIFIED_LEGITIMATE_ACTIVITY",
        scenario_id="SCN-04",
        synthetic_confirmation=True,
    )
    assert body["data_context"] == "SCENARIO_REPLAY"
    assert body["scenario_id"] == "SCN-04"
    assert body["synthetic_confirmation"] is True
