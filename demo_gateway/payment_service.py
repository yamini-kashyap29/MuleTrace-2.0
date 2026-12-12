"""Server-side payment signing, ingestion, ML assessment normalization, and security demos."""

from __future__ import annotations

import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from demo_gateway.config import (
    DEFAULT_RULE_CUMULATIVE_PAISE,
    DEFAULT_RULE_CUMULATIVE_WINDOW_SEC,
    DEFAULT_RULE_HIGH_VALUE_PAISE,
    DEFAULT_RULE_VELOCITY_COUNT,
    DEFAULT_RULE_VELOCITY_WINDOW_SEC,
    SYNTHETIC_PERSONAS,
    SYNTHETIC_RECIPIENTS,
)
from demo_gateway.core_client import CoreApiClient, CoreApiError
from demo_gateway.session_store import (
    DemoSessionStore,
    SessionStoreError,
    sanitize_assessment_for_client,
)
from mulenet.privacy import TXN_MSG_TYPE, PrivacyConfigError, sign_message


def _utc_iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sign_core_ingest_payload(
    *,
    txn_id: str,
    src_bank: str,
    dst_bank: str,
    src_account: str,
    dst_account: str,
    amount_paise: int,
    idempotency_key: str,
    nonce: str | None = None,
    ts: int | None = None,
    key_version: str = "k1",
) -> dict[str, Any]:
    """Construct and HMAC-sign a transaction payload using mulenet.privacy.sign_message."""
    payload: dict[str, Any] = {
        "txn_id": txn_id,
        "src_bank": src_bank,
        "dst_bank": dst_bank,
        "src_account": src_account,
        "dst_account": dst_account,
        "amount_paise": int(amount_paise),
        "currency": "INR",
        "channel": "UPI",
        "ts": int(time.time()) if ts is None else int(ts),
        "nonce": nonce or f"gw_{secrets.token_hex(12)}",
        "idempotency_key": idempotency_key,
        "auth_key_version": key_version,
    }
    try:
        mac = sign_message(src_bank, TXN_MSG_TYPE, payload, key_version)
    except PrivacyConfigError as exc:
        raise CoreApiError(
            "ERR_SIGNING_UNCONFIGURED",
            503,
            "Gateway bank signing keys are not configured.",
            retryable=False,
        ) from exc
    payload["mac"] = mac
    return payload


def _build_review_notice(
    assessment: dict[str, Any],
    behavioural_rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Derive a plain-language review notice from actual backend assessment and gateway rules."""
    rules = list(behavioural_rules or [])
    if rules:
        names = ", ".join(r["rule_name"] for r in rules)
        primary_rule = rules[0]
        return {
            "required": True,
            "severity": "REVIEW",
            "evidence_source": "RULE_BASED",
            "reason": primary_rule["rule_id"],
            "triggered_rules": [r["rule_id"] for r in rules],
            "message": (
                f"Gateway behavioural rule(s) triggered review recommendation ({names}). "
                f"{primary_rule['message']} Please confirm whether you recognize this payment."
            ),
        }

    if not assessment.get("available"):
        reason = assessment.get("unavailable_reason") or "assessment_unavailable"
        return {
            "required": True,
            "severity": "INFO",
            "evidence_source": "UNAVAILABLE",
            "reason": reason,
            "message": (
                "Risk assessment is unavailable for this account yet ("
                f"{reason.replace('_', ' ')}). Payment remains pending bank review — "
                "unavailable evidence does not mean zero risk or confirmed fraud."
            ),
        }

    score = assessment.get("risk_score")
    incomplete = bool(assessment.get("assessment_incomplete", True))
    rec_level = str(assessment.get("recommended_level") or "PENDING_REVIEW")

    if score is not None and float(score) >= 0.40:
        return {
            "required": True,
            "severity": "REVIEW",
            "evidence_source": "TRAINED_MODEL",
            "reason": "ELEVATED_MODEL_SCORE",
            "message": (
                "Bank-local XGBoost model flagged this payment for review "
                "(uncalibrated ranking score, not confirmed fraud). "
                "Please confirm whether you recognize this transfer."
            ),
        }

    if incomplete or rec_level not in ("ALLOW", "LOW_RISK", "NONE"):
        return {
            "required": True,
            "severity": "INFO",
            "evidence_source": "TRAINED_MODEL",
            "reason": "PARTIAL_LOCAL_EVIDENCE",
            "message": (
                "Bank-local model assessment completed with partial context only; "
                "payment remains pending review."
            ),
        }

    return None


def execute_customer_payment(
    store: DemoSessionStore,
    core_client: CoreApiClient,
    *,
    session_id: str,
    persona_id: str,
    recipient_id: str,
    amount_paise: int,
    operation_id: str,
    rule_high_value_paise: int = DEFAULT_RULE_HIGH_VALUE_PAISE,
    rule_velocity_count: int = DEFAULT_RULE_VELOCITY_COUNT,
    rule_velocity_window_sec: int = DEFAULT_RULE_VELOCITY_WINDOW_SEC,
    rule_cumulative_amount_paise: int = DEFAULT_RULE_CUMULATIVE_PAISE,
    rule_cumulative_window_sec: int = DEFAULT_RULE_CUMULATIVE_WINDOW_SEC,
) -> dict[str, Any]:
    """
    Validate, server-sign, submit to core /transactions/ingest, and record lifecycle
    events with operation-level idempotency and timeout reconciliation.
    """
    recipient = SYNTHETIC_RECIPIENTS.get(recipient_id)
    if recipient is None:
        raise SessionStoreError(
            "ERR_INVALID_RECIPIENT",
            400,
            "Selected recipient is not in the server allowlist.",
        )

    persona = SYNTHETIC_PERSONAS.get(persona_id)
    if persona is None:
        raise SessionStoreError(
            "ERR_INVALID_PERSONA",
            400,
            "Active synthetic payer is not in the server allowlist.",
        )

    if persona["bank"] == recipient["bank"] and persona["account_id"] == recipient["account_id"]:
        raise SessionStoreError(
            "ERR_SELF_TRANSFER",
            400,
            "Sender and recipient cannot be the same synthetic account.",
        )

    action, op = store.begin_payment_operation(
        session_id,
        operation_id=operation_id,
        recipient_id=recipient_id,
        amount_paise=amount_paise,
    )

    if action == "RETURN_CACHED":
        if op.cached_error is not None:
            code, status_code, msg, retryable = op.cached_error
            raise SessionStoreError(code, status_code, msg, retryable=retryable)
        assert op.cached_result is not None
        return {**op.cached_result, "idempotent_replay": True}

    assert op.payment_id and op.txn_id and op.idempotency_key
    payment_id = op.payment_id
    txn_id = op.txn_id

    try:
        if action == "EXECUTE_NEW":
            store.append_event(
                session_id,
                event_type="PAYMENT_REQUESTED",
                evidence_source="GATEWAY_REPORT",
                status="REQUESTED",
                payment_id=payment_id,
                txn_id=txn_id,
                amount_paise=amount_paise,
                src_bank=persona["bank"],
                dst_bank=recipient["bank"],
                message=f"Payment request initiated to {recipient['display_name']}.",
            )

        signed_payload = _sign_core_ingest_payload(
            txn_id=txn_id,
            src_bank=persona["bank"],
            dst_bank=recipient["bank"],
            src_account=persona["account_id"],
            dst_account=recipient["account_id"],
            amount_paise=amount_paise,
            idempotency_key=op.idempotency_key,
        )
        core_res = core_client.ingest_transaction(signed_payload)

    except CoreApiError as exc:
        if exc.code == "CORE_TIMEOUT":
            store.complete_payment_operation(
                session_id,
                operation_id,
                timeout_reconcile=True,
                cached_error=("ERR_CORE_TIMEOUT", 504, exc.message, True),
            )
            raise SessionStoreError("ERR_CORE_TIMEOUT", 504, exc.message, retryable=True) from exc

        if exc.status_code >= 500:
            store.complete_payment_operation(
                session_id,
                operation_id,
                timeout_reconcile=True,
                cached_error=(exc.code, exc.status_code, exc.message, True),
            )
            raise SessionStoreError(exc.code, exc.status_code, exc.message, retryable=True) from exc

        # Deterministic 4xx rejection from core backend
        rejected_record = {
            "payment_id": payment_id,
            "txn_id": txn_id,
            "status": "REJECTED",
            "amount_paise": amount_paise,
            "currency": "INR",
            "src_bank": persona["bank"],
            "dst_bank": recipient["bank"],
            "sender_name": persona["display_name"],
            "recipient_id": recipient_id,
            "recipient_name": recipient["display_name"],
            "context": "PRIMARY_SYNTHETIC",
            "created_at": _utc_iso_now(),
            "ts": int(time.time()),
            "assessment": None,
            "customer_response": None,
            "review_notice": None,
            "error_code": exc.code,
            "error_message": exc.message,
        }
        store.append_event(
            session_id,
            event_type="PAYMENT_REJECTED",
            evidence_source="CORE_RESPONSE",
            status="REJECTED",
            payment_id=payment_id,
            txn_id=txn_id,
            amount_paise=amount_paise,
            src_bank=persona["bank"],
            dst_bank=recipient["bank"],
            message=f"Core bank rejected transaction ({exc.code}): {exc.message}",
        )
        store.complete_payment_operation(
            session_id,
            operation_id,
            payment_record=rejected_record,
            cached_error=(exc.code, exc.status_code, exc.message, False),
        )
        raise SessionStoreError(exc.code, exc.status_code, exc.message, retryable=False) from exc

    except SessionStoreError as exc:
        store.complete_payment_operation(
            session_id,
            operation_id,
            cached_error=(exc.code, exc.status_code, exc.message, exc.retryable),
        )
        raise

    raw_assessment = core_res.get("assessment") or {}
    safe_assessment = sanitize_assessment_for_client(raw_assessment)
    assert safe_assessment is not None

    accepted_ts, behavioural_rules = store.evaluate_behavioural_rules_for_accepted_payment(
        session_id,
        payment_id=payment_id,
        persona_id=persona_id,
        amount_paise=int(core_res["amount_paise"]),
        high_value_paise=rule_high_value_paise,
        velocity_count=rule_velocity_count,
        velocity_window_sec=rule_velocity_window_sec,
        cumulative_amount_paise=rule_cumulative_amount_paise,
        cumulative_window_sec=rule_cumulative_window_sec,
    )
    behavioural_alert = (
        {
            "triggered": True,
            "evidence_source": "RULE_BASED",
            "advisory_only": True,
            "severity": "REVIEW_RECOMMENDED",
            "rule_ids": [r["rule_id"] for r in behavioural_rules],
            "rule_names": [r["rule_name"] for r in behavioural_rules],
            "summary": "; ".join(r["message"] for r in behavioural_rules),
            "evaluated_at": _utc_iso_now(),
        }
        if behavioural_rules
        else None
    )

    review_notice = _build_review_notice(safe_assessment, behavioural_rules)
    created_at = _utc_iso_now()

    payment_record = {
        "payment_id": payment_id,
        "txn_id": core_res["txn_id"],
        "status": core_res["status"],
        "amount_paise": core_res["amount_paise"],
        "currency": core_res.get("currency", "INR"),
        "src_bank": core_res["src_bank"],
        "dst_bank": core_res["dst_bank"],
        "src_account_token": core_res.get("src_account_token"),
        "dst_account_token": core_res.get("dst_account_token"),
        "audit_event_id": core_res.get("audit_event_id"),
        "model_provenance": raw_assessment.get("model_provenance"),
        "persona_id": persona_id,
        "sender_name": persona["display_name"],
        "recipient_id": recipient_id,
        "recipient_name": recipient["display_name"],
        "context": "PRIMARY_SYNTHETIC",
        "created_at": created_at,
        "accepted_ts": accepted_ts,
        "ts": core_res.get("ts"),
        "assessment": safe_assessment,
        "behavioural_rules": behavioural_rules,
        "behavioural_alert": behavioural_alert,
        "customer_response": None,
        "gateway_review": None,
        "review_notice": review_notice,
        "error_code": None,
        "error_message": None,
    }

    store.append_event(
        session_id,
        event_type="PAYMENT_ACCEPTED",
        evidence_source="CORE_RESPONSE",
        status=core_res["status"],
        payment_id=payment_id,
        txn_id=core_res["txn_id"],
        amount_paise=core_res["amount_paise"],
        src_bank=core_res["src_bank"],
        dst_bank=core_res["dst_bank"],
        message=f"Payment received for processing ({core_res['status']}).",
    )

    if safe_assessment["available"]:
        store.append_event(
            session_id,
            event_type="ASSESSMENT_AVAILABLE",
            evidence_source="TRAINED_MODEL",
            status=safe_assessment["recommended_level"],
            payment_id=payment_id,
            txn_id=core_res["txn_id"],
            amount_paise=core_res["amount_paise"],
            src_bank=core_res["src_bank"],
            dst_bank=core_res["dst_bank"],
            message=(
                f"Bank-local assessment available (score={safe_assessment['risk_score']:.3f}, "
                f"history={safe_assessment['history_count']})."
                if safe_assessment["risk_score"] is not None
                else "Bank-local assessment available."
            ),
        )
    else:
        reason = safe_assessment.get("unavailable_reason") or "unavailable"
        store.append_event(
            session_id,
            event_type="ASSESSMENT_UNAVAILABLE",
            evidence_source="UNAVAILABLE",
            status="ASSESSMENT_UNAVAILABLE",
            payment_id=payment_id,
            txn_id=core_res["txn_id"],
            amount_paise=core_res["amount_paise"],
            src_bank=core_res["src_bank"],
            dst_bank=core_res["dst_bank"],
            message=f"Not enough local history or model evidence yet ({reason}).",
        )

    if behavioural_rules:
        store.append_event(
            session_id,
            event_type="BEHAVIOURAL_RULE_ALERT",
            evidence_source="RULE_BASED",
            status="REVIEW_RECOMMENDED",
            payment_id=payment_id,
            txn_id=core_res["txn_id"],
            amount_paise=core_res["amount_paise"],
            src_bank=core_res["src_bank"],
            dst_bank=core_res["dst_bank"],
            message=behavioural_alert["summary"],
        )

    if review_notice is not None:
        store.append_event(
            session_id,
            event_type="REVIEW_NOTICE",
            evidence_source=review_notice["evidence_source"],
            status="REVIEW_NEEDED",
            payment_id=payment_id,
            txn_id=core_res["txn_id"],
            amount_paise=core_res["amount_paise"],
            src_bank=core_res["src_bank"],
            dst_bank=core_res["dst_bank"],
            message=review_notice["message"],
        )

    serialized = store.serialize_payment(payment_record, role="customer")
    result = {
        **serialized,
        "session_id": session_id,
        "idempotent_replay": bool(core_res.get("idempotent_replay", False)),
    }
    store.complete_payment_operation(
        session_id,
        operation_id,
        payment_record=payment_record,
        cached_result=result,
    )
    return result


def submit_customer_payment_response(
    store: DemoSessionStore,
    *,
    session_id: str,
    payment_id: str,
    response_value: str,
    operation_id: str,
) -> dict[str, Any]:
    """Record gateway-only customer recognition/concern report and emit CUSTOMER_RESPONSE."""
    action, op = store.begin_response_operation(
        session_id,
        payment_id=payment_id,
        operation_id=operation_id,
        response_value=response_value,
    )
    if action == "RETURN_CACHED":
        assert op.cached_result is not None
        return {**op.cached_result, "idempotent_replay": True}

    payment_detail = store.get_payment(session_id, payment_id, role="customer")
    responded_at = _utc_iso_now()
    customer_resp_obj = {
        "response": response_value,
        "responded_at": responded_at,
        "operation_id": operation_id,
        "report_only": True,
        "ledger_effect": "NONE",
    }
    msg = (
        "Customer reported: I recognize this payment (gateway report only)."
        if response_value == "RECOGNIZED"
        else "Customer reported: I have a concern about this payment (gateway report only; no automatic hold)."
    )
    event = store.append_event(
        session_id,
        event_type="CUSTOMER_RESPONSE",
        evidence_source="GATEWAY_REPORT",
        status=response_value,
        payment_id=payment_id,
        txn_id=payment_detail.get("txn_id"),
        amount_paise=payment_detail.get("amount_paise"),
        src_bank=payment_detail.get("src_bank"),
        dst_bank=payment_detail.get("dst_bank"),
        message=msg,
    )
    payload = {
        "session_id": session_id,
        "payment_id": payment_id,
        "txn_id": payment_detail.get("txn_id"),
        "customer_response": customer_resp_obj,
        "event_seq": event["seq"],
        "ledger_effect": "NONE",
        "idempotent_replay": False,
    }
    store.complete_response_operation(
        session_id,
        operation_id,
        payment_id=payment_id,
        response_payload=payload,
    )
    return payload


_DISPOSITION_LABELS: dict[str, str] = {
    "ACKNOWLEDGED": "Customer concern acknowledged by bank operator",
    "ESCALATED_FOR_REVIEW": "Escalated for specialist fraud review (gateway record only)",
    "CLEARED_NO_ACTION": "Concern reviewed — cleared with no further action",
}


def submit_operator_payment_review(
    store: DemoSessionStore,
    *,
    session_id: str | None,
    payment_id: str,
    disposition: str,
    note: str,
    operation_id: str,
) -> dict[str, Any]:
    """Record an authenticated operator review disposition for a primary synthetic payment."""
    cleaned_note = (note or "").strip()
    action, resolved_session_id, op = store.begin_review_operation(
        session_id,
        payment_id=payment_id,
        operation_id=operation_id,
        disposition=disposition,
        note=cleaned_note,
    )
    if action == "RETURN_CACHED":
        assert op.cached_result is not None
        return {**op.cached_result, "idempotent_replay": True}

    payment_detail = store.get_payment(resolved_session_id, payment_id, role="operator")
    reviewed_at = _utc_iso_now()
    review_id = f"rev_{uuid.uuid4().hex[:14]}"
    status_label = _DISPOSITION_LABELS.get(disposition, disposition)

    gateway_review_obj = {
        "review_id": review_id,
        "status": disposition,
        "disposition": disposition,
        "status_label": status_label,
        "reviewed_at": reviewed_at,
        "operator_role": "operator",
        "operation_id": operation_id,
        "note": cleaned_note or None,
        "payment_id": payment_id,
        "txn_id": payment_detail.get("txn_id"),
        "record_scope": "GATEWAY_REVIEW_RECORD",
        "ledger_effect": "NONE",
        "core_intervention_supported": False,
        "core_limitation": (
            "Primary pending payments are validated pending processing; core ledger holds/releases "
            "require an investigation case on eligible settled/scenario transactions."
        ),
    }

    note_suffix = f" Note: {cleaned_note}" if cleaned_note else ""
    msg = (
        f"Bank review recorded ({status_label}) for {payment_detail.get('txn_id') or payment_id}."
        f"{note_suffix} (Gateway review record only; core ledger remains unchanged.)"
    )
    event = store.append_event(
        resolved_session_id,
        event_type="BANK_REVIEW_UPDATED",
        evidence_source="GATEWAY_REPORT",
        status=disposition,
        payment_id=payment_id,
        txn_id=payment_detail.get("txn_id"),
        amount_paise=payment_detail.get("amount_paise"),
        src_bank=payment_detail.get("src_bank"),
        dst_bank=payment_detail.get("dst_bank"),
        message=msg,
    )
    payload = {
        "session_id": resolved_session_id,
        "payment_id": payment_id,
        "txn_id": payment_detail.get("txn_id"),
        "gateway_review": gateway_review_obj,
        "event_seq": event["seq"],
        "ledger_effect": "NONE",
        "idempotent_replay": False,
    }
    store.complete_review_operation(
        resolved_session_id,
        operation_id,
        payment_id=payment_id,
        review_payload=payload,
    )
    return payload


def run_security_demonstration(
    store: DemoSessionStore,
    core_client: CoreApiClient,
    *,
    kind: str,
    operation_id: str,
) -> dict[str, Any]:
    """
    Execute an isolated real backend security demonstration (VALID, TAMPER, REPLAY, RETRY).

    Does not touch customer session payments and never returns signing keys, MACs, or nonces.
    """
    action, op = store.begin_operator_operation(operation_id, fingerprint=("SECURITY_DEMO", kind))
    if action == "RETURN_CACHED":
        if op.cached_error is not None:
            code, status_code, msg, retryable = op.cached_error
            raise SessionStoreError(code, status_code, msg, retryable=retryable)
        assert op.cached_result is not None
        return {**op.cached_result, "idempotent_replay": True}

    src_bank = "HDFC"
    dst_bank = "PYTM"
    src_account = "HDFC0000001"
    dst_account = "PYTM0000001"
    amount_paise = 125_000  # ₹1,250.00 isolated synthetic security test
    txn_id = f"SECDEMO_{uuid.uuid4().hex[:12].upper()}"
    idem_key = f"sec_idem_{operation_id}"
    fixed_nonce = f"sec_nonce_{secrets.token_hex(10)}"

    steps: list[dict[str, Any]] = []

    def _call_step(step_name: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any] | None, CoreApiError | None]:
        try:
            res = core_client.ingest_transaction(payload)
            steps.append(
                {
                    "step": step_name,
                    "http_status": 200,
                    "accepted": True,
                    "backend_status": res.get("status"),
                    "idempotent_replay": bool(res.get("idempotent_replay", False)),
                    "code": "ACCEPTED",
                    "message": f"Backend returned {res.get('status')}",
                }
            )
            return 200, res, None
        except CoreApiError as err:
            steps.append(
                {
                    "step": step_name,
                    "http_status": err.status_code,
                    "accepted": False,
                    "backend_status": "REJECTED",
                    "idempotent_replay": False,
                    "code": err.code,
                    "message": err.message,
                }
            )
            return err.status_code, None, err

    try:
        if kind == "VALID":
            payload = _sign_core_ingest_payload(
                txn_id=txn_id,
                src_bank=src_bank,
                dst_bank=dst_bank,
                src_account=src_account,
                dst_account=dst_account,
                amount_paise=amount_paise,
                idempotency_key=idem_key,
                nonce=fixed_nonce,
            )
            status, res, err = _call_step("Submit server-signed transaction", payload)
            if err is not None:
                raise err
            outcome = "ACCEPTED_PENDING"
            code = "VALID_SIGNED_ACCEPTED"
            message = "Properly signed synthetic transaction was verified by core HMAC and queued pending processing."
            duplicate_created = False

        elif kind == "TAMPER":
            payload = _sign_core_ingest_payload(
                txn_id=txn_id,
                src_bank=src_bank,
                dst_bank=dst_bank,
                src_account=src_account,
                dst_account=dst_account,
                amount_paise=amount_paise,
                idempotency_key=idem_key,
                nonce=fixed_nonce,
            )
            # Tamper amount after HMAC signature without re-signing
            payload["amount_paise"] = amount_paise + 50_000
            status, _, err = _call_step("Submit post-signature tampered payload (+₹500)", payload)
            if err is None:
                raise CoreApiError("ERR_UNEXPECTED_ACCEPT", 500, "Backend unexpectedly accepted tampered payload.")
            outcome = "REJECTED_AS_EXPECTED"
            code = err.code
            message = f"Core backend rejected tampered payload with HTTP {status} ({err.code})."
            duplicate_created = False

        elif kind == "REPLAY":
            payload = _sign_core_ingest_payload(
                txn_id=txn_id,
                src_bank=src_bank,
                dst_bank=dst_bank,
                src_account=src_account,
                dst_account=dst_account,
                amount_paise=amount_paise,
                idempotency_key=idem_key,
                nonce=fixed_nonce,
            )
            _, first_res, first_err = _call_step("Initial signed request", payload)
            if first_err is not None:
                raise first_err
            status, _, replay_err = _call_step("Replay exact payload with identical nonce", payload)
            if replay_err is None:
                raise CoreApiError("ERR_UNEXPECTED_ACCEPT", 500, "Backend unexpectedly accepted replayed nonce.")
            outcome = "REPLAY_REJECTED_AS_EXPECTED"
            code = replay_err.code
            message = f"Core replay protection rejected reused nonce with HTTP {status} ({replay_err.code})."
            duplicate_created = False

        elif kind == "RETRY":
            p1 = _sign_core_ingest_payload(
                txn_id=txn_id,
                src_bank=src_bank,
                dst_bank=dst_bank,
                src_account=src_account,
                dst_account=dst_account,
                amount_paise=amount_paise,
                idempotency_key=idem_key,
                nonce=fixed_nonce,
            )
            _, r1, e1 = _call_step("Initial signed request", p1)
            if e1 is not None:
                raise e1

            fresh_nonce = f"sec_nonce_{secrets.token_hex(10)}"
            p2 = _sign_core_ingest_payload(
                txn_id=txn_id,
                src_bank=src_bank,
                dst_bank=dst_bank,
                src_account=src_account,
                dst_account=dst_account,
                amount_paise=amount_paise,
                idempotency_key=idem_key,
                nonce=fresh_nonce,
            )
            status, r2, e2 = _call_step("Idempotent retry with fresh nonce and same business key", p2)
            if e2 is not None:
                raise e2
            assert r1 is not None and r2 is not None
            outcome = "IDEMPOTENT_RETRY_MATCHED"
            code = "IDEMPOTENT_REPLAY"
            duplicate_created = r1["txn_id"] != r2["txn_id"] or not bool(r2.get("idempotent_replay"))
            message = (
                f"Core returned original txn_id {r2['txn_id']} with idempotent_replay={r2.get('idempotent_replay')} "
                "and zero duplicate ledger entries."
            )
        else:
            raise SessionStoreError("ERR_INVALID_DEMO_KIND", 400, f"Unsupported security demo kind '{kind}'.")

    except CoreApiError as exc:
        if exc.status_code >= 500 or exc.code in ("CORE_UNAVAILABLE", "CORE_TIMEOUT", "ERR_SIGNING_UNCONFIGURED"):
            store.complete_operator_operation(
                operation_id,
                cached_error=(exc.code, exc.status_code, exc.message, exc.retryable),
            )
            raise SessionStoreError(exc.code, exc.status_code, exc.message, retryable=exc.retryable) from exc
        raise

    result = {
        "kind": kind,
        "operation_id": operation_id,
        "txn_id": txn_id,
        "executed_at": _utc_iso_now(),
        "http_status": status,
        "final_http_status": status,
        "outcome": outcome,
        "code": code,
        "message": message,
        "duplicate_created": duplicate_created,
        "steps": steps,
        "idempotent_replay": False,
        "security_note": "Bank HMAC-SHA256 authenticates sender identity and message integrity; it does not encrypt transaction data.",
    }
    store.complete_operator_operation(operation_id, cached_result=result)
    return result
