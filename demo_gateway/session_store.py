"""Thread-safe in-memory demo session, pairing code, payment, and event store."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from demo_gateway.config import SYNTHETIC_PERSONAS

ALLOWLISTED_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "PAYMENT_REQUESTED",
        "PAYMENT_ACCEPTED",
        "PAYMENT_REJECTED",
        "ASSESSMENT_AVAILABLE",
        "ASSESSMENT_UNAVAILABLE",
        "REVIEW_NOTICE",
        "BEHAVIOURAL_RULE_ALERT",
        "CUSTOMER_RESPONSE",
        "BANK_REVIEW_UPDATED",
        "SCENARIO_STEP",
        "TRACE_READY",
        "CASE_UPDATED",
        "LEDGER_CONFIRMED",
        "AUDIT_VERIFIED",
    }
)

ALLOWLISTED_EVIDENCE_SOURCES: frozenset[str] = frozenset(
    {
        "CORE_RESPONSE",
        "TRAINED_MODEL",
        "RULE_BASED",
        "SCENARIO_FIXTURE",
        "GATEWAY_REPORT",
        "UNAVAILABLE",
    }
)

STATUS_DISPLAY_LABELS: dict[str, str] = {
    "REQUESTED": "Checking payment",
    "VALIDATED_PENDING_PROCESSING": "Payment received — pending review",
    "SETTLED": "Settled",
    "RESERVED": "Money reserved at sender",
    "HELD": "Money reserved at sender",
    "RELEASED": "Released",
    "REJECTED": "Payment rejected",
}


class SessionStoreError(Exception):
    """Domain error raised by the gateway session store with sanitized API mapping."""

    def __init__(self, code: str, status_code: int, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message
        self.retryable = retryable


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _utc_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def status_display_label(status: str) -> str:
    return STATUS_DISPLAY_LABELS.get(status, status.replace("_", " ").title())


def sanitize_assessment_for_client(raw_assessment: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return customer/operator-safe assessment summary without raw SHAP internals."""
    if not isinstance(raw_assessment, dict):
        return None
    reasons = raw_assessment.get("approved_reason_codes")
    safe_reasons = []
    if isinstance(reasons, list):
        for item in reasons:
            if isinstance(item, dict):
                safe_reasons.append(
                    {
                        "code": str(item.get("code") or ""),
                        "label": str(item.get("label") or item.get("description") or item.get("code") or ""),
                        "direction": str(item.get("direction") or ""),
                    }
                )
            elif isinstance(item, str):
                safe_reasons.append({"code": item, "label": item, "direction": ""})

    return {
        "available": bool(raw_assessment.get("available", False)),
        "assessment_incomplete": bool(raw_assessment.get("assessment_incomplete", True)),
        "risk_score": raw_assessment.get("risk_score"),
        "risk_score_type": raw_assessment.get("risk_score_type") or "uncalibrated_xgboost_predict_proba",
        "history_count": raw_assessment.get("history_count"),
        "feature_coverage": raw_assessment.get("feature_coverage"),
        "approved_reason_codes": safe_reasons,
        "unavailable_reason": raw_assessment.get("unavailable_reason"),
        "recommended_level": str(raw_assessment.get("recommended_level") or "PENDING_REVIEW"),
    }


@dataclass
class PairingRecord:
    code_hash: str
    session_id: str
    created_at: float
    expires_at: float
    redeemed_at: float | None = None


@dataclass
class CustomerGrant:
    token_hash: str
    session_id: str
    persona_id: str
    created_at: float
    expires_at: float
    revoked: bool = False


@dataclass
class OperationRecord:
    operation_id: str
    fingerprint: tuple[Any, ...]
    state: str  # "IN_FLIGHT" | "COMPLETED" | "TIMEOUT_RECONCILE"
    done_event: threading.Event = field(default_factory=threading.Event)
    payment_id: str | None = None
    txn_id: str | None = None
    idempotency_key: str | None = None
    cached_result: dict[str, Any] | None = None
    cached_error: tuple[str, int, str, bool] | None = None


@dataclass
class DemoSession:
    session_id: str
    persona_id: str
    created_at: float
    expires_at: float
    terminated: bool = False
    next_seq: int = 1
    events: list[dict[str, Any]] = field(default_factory=list)
    payments: dict[str, dict[str, Any]] = field(default_factory=dict)
    payment_order: list[str] = field(default_factory=list)
    payment_ops: dict[str, OperationRecord] = field(default_factory=dict)
    response_ops: dict[str, OperationRecord] = field(default_factory=dict)
    review_ops: dict[str, OperationRecord] = field(default_factory=dict)


class DemoSessionStore:
    """
    Thread-safe in-memory store for isolated MuleTrace 2.0 demo sessions.

    All pairing codes and customer bearer/cookie tokens are stored hashed by SHA-256.
    """

    def __init__(
        self,
        *,
        default_session_ttl_sec: int = 1800,
        default_pair_ttl_sec: int = 180,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._default_session_ttl_sec = default_session_ttl_sec
        self._default_pair_ttl_sec = default_pair_ttl_sec
        self._clock = clock or time.time
        self._sessions: dict[str, DemoSession] = {}
        self._pairing_codes: dict[str, PairingRecord] = {}
        self._customer_grants: dict[str, CustomerGrant] = {}
        self._operator_ops: dict[str, OperationRecord] = {}
        self._active_session_id: str | None = None

    def now(self) -> float:
        return float(self._clock())

    def _is_session_active(self, session: DemoSession, now_ts: float) -> bool:
        return not session.terminated and now_ts < session.expires_at

    def create_session(
        self,
        *,
        persona_id: str = "payer_hdfc_01",
        ttl_seconds: int | None = None,
        pair_ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        if persona_id not in SYNTHETIC_PERSONAS:
            raise SessionStoreError(
                "ERR_INVALID_PERSONA",
                400,
                "Requested synthetic persona is not in the server allowlist.",
            )

        ttl = self._default_session_ttl_sec if ttl_seconds is None else int(ttl_seconds)
        pair_ttl = self._default_pair_ttl_sec if pair_ttl_seconds is None else int(pair_ttl_seconds)
        if ttl < 60 or ttl > 7200:
            raise SessionStoreError("ERR_INVALID_TTL", 400, "Session TTL must be between 60 and 7200 seconds.")
        if pair_ttl < 1 or pair_ttl > 600:
            raise SessionStoreError("ERR_INVALID_PAIR_TTL", 400, "Pairing TTL must be between 1 and 600 seconds.")

        with self._lock:
            now_ts = self.now()
            session_id = f"sess_{secrets.token_urlsafe(16)}"
            expires_at = now_ts + ttl
            pair_expires_at = min(expires_at, now_ts + pair_ttl)

            session = DemoSession(
                session_id=session_id,
                persona_id=persona_id,
                created_at=now_ts,
                expires_at=expires_at,
            )
            self._sessions[session_id] = session
            self._active_session_id = session_id

            raw_code = secrets.token_urlsafe(12)
            code_hash = _sha256_hex(raw_code)
            self._pairing_codes[code_hash] = PairingRecord(
                code_hash=code_hash,
                session_id=session_id,
                created_at=now_ts,
                expires_at=pair_expires_at,
            )

            return {
                "session_id": session_id,
                "persona_id": persona_id,
                "created_at": _utc_iso(now_ts),
                "expires_at": _utc_iso(expires_at),
                "pairing_code": raw_code,
                "pair_expires_at": _utc_iso(pair_expires_at),
            }

    def redeem_pairing_code(self, code: str) -> tuple[str, dict[str, Any]]:
        """
        Redeem a one-time pairing code and return ``(raw_customer_token, summary)``.

        Codes cannot be reused and expire strictly at ``pair_expires_at``.
        """
        cleaned = code.strip() if isinstance(code, str) else ""
        if not cleaned or len(cleaned) > 128:
            raise SessionStoreError("ERR_PAIR_CODE_INVALID", 401, "Invalid pairing code.")

        code_hash = _sha256_hex(cleaned)
        with self._lock:
            now_ts = self.now()
            record = self._pairing_codes.get(code_hash)
            if record is None:
                raise SessionStoreError("ERR_PAIR_CODE_INVALID", 401, "Pairing code is invalid.")
            if record.redeemed_at is not None:
                raise SessionStoreError(
                    "ERR_PAIR_CODE_USED",
                    409,
                    "Pairing code has already been redeemed; generate a new code on the laptop.",
                )

            session = self._sessions.get(record.session_id)
            if session is None or session.terminated:
                raise SessionStoreError(
                    "ERR_SESSION_TERMINATED",
                    410,
                    "This demo session has been reset or terminated.",
                )
            if now_ts >= record.expires_at or now_ts >= session.expires_at:
                raise SessionStoreError(
                    "ERR_PAIR_CODE_EXPIRED",
                    410,
                    "Pairing code has expired; generate a new QR code on the laptop.",
                )

            record.redeemed_at = now_ts
            raw_token = f"cust_{secrets.token_urlsafe(24)}"
            token_hash = _sha256_hex(raw_token)
            self._customer_grants[token_hash] = CustomerGrant(
                token_hash=token_hash,
                session_id=session.session_id,
                persona_id=session.persona_id,
                created_at=now_ts,
                expires_at=session.expires_at,
            )

            return raw_token, {
                "paired": True,
                "role": "customer",
                "session_id": session.session_id,
                "persona_id": session.persona_id,
                "expires_at": _utc_iso(session.expires_at),
            }

    def authenticate_customer_token(self, raw_token: str) -> CustomerGrant:
        """Verify an opaque customer token and return its active grant."""
        cleaned = raw_token.strip() if isinstance(raw_token, str) else ""
        if not cleaned:
            raise SessionStoreError("ERR_UNAUTHENTICATED", 401, "Customer session authentication required.")

        token_hash = _sha256_hex(cleaned)
        with self._lock:
            now_ts = self.now()
            grant = self._customer_grants.get(token_hash)
            if grant is None:
                raise SessionStoreError("ERR_UNAUTHENTICATED", 401, "Customer session is invalid or signed out.")
            session = self._sessions.get(grant.session_id)
            if session is None or session.terminated:
                raise SessionStoreError("ERR_SESSION_EXPIRED", 401, "Demo session was terminated or reset.")
            if grant.revoked:
                raise SessionStoreError("ERR_UNAUTHENTICATED", 401, "Customer session is invalid or signed out.")
            if now_ts >= grant.expires_at or now_ts >= session.expires_at:
                raise SessionStoreError("ERR_SESSION_EXPIRED", 401, "Demo session has expired; pair again.")
            return grant

    def get_session_summary(self, session_id: str | None = None) -> dict[str, Any] | None:
        """Return safe session summary for an active session, or None if none exists."""
        with self._lock:
            now_ts = self.now()
            target_id = session_id or self._active_session_id
            if not target_id:
                return None
            session = self._sessions.get(target_id)
            if session is None or not self._is_session_active(session, now_ts):
                return None
            return {
                "session_id": session.session_id,
                "persona_id": session.persona_id,
                "created_at": _utc_iso(session.created_at),
                "expires_at": _utc_iso(session.expires_at),
                "event_cursor": session.next_seq - 1,
                "payment_count": len(session.payment_order),
            }

    def require_active_session(self, session_id: str) -> DemoSession:
        with self._lock:
            now_ts = self.now()
            session = self._sessions.get(session_id)
            if session is None:
                raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "Demo session not found.")
            if session.terminated or now_ts >= session.expires_at:
                raise SessionStoreError("ERR_SESSION_EXPIRED", 401, "Demo session has expired or been reset.")
            return session

    def reset_session(self, session_id: str | None = None) -> str | None:
        """Explicitly terminate the specified (or active) session and revoke its grants."""
        with self._lock:
            target_id = session_id or self._active_session_id
            if not target_id:
                return None
            session = self._sessions.get(target_id)
            if session is None:
                raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "Demo session not found.")
            session.terminated = True
            for grant in self._customer_grants.values():
                if grant.session_id == target_id:
                    grant.revoked = True
            if self._active_session_id == target_id:
                self._active_session_id = None
            return target_id

    def append_event(
        self,
        session_id: str,
        *,
        event_type: str,
        evidence_source: str,
        status: str,
        message: str,
        payment_id: str | None = None,
        txn_id: str | None = None,
        context: str = "PRIMARY_SYNTHETIC",
        scenario_id: str | None = None,
        generation: int | None = None,
        amount_paise: int | None = None,
        src_bank: str | None = None,
        dst_bank: str | None = None,
    ) -> dict[str, Any]:
        """Append a sanitized event following the ARCHITECTURE.md schema."""
        if event_type not in ALLOWLISTED_EVENT_TYPES:
            raise ValueError(f"Unsupported event_type '{event_type}'.")
        if evidence_source not in ALLOWLISTED_EVIDENCE_SOURCES:
            raise ValueError(f"Unsupported evidence_source '{evidence_source}'.")

        with self._lock:
            session = self.require_active_session(session_id)
            seq = session.next_seq
            session.next_seq += 1
            event = {
                "schema_version": 1,
                "session_id": session.session_id,
                "seq": seq,
                "event_id": str(uuid.uuid4()),
                "occurred_at": _utc_iso(self.now()),
                "event_type": event_type,
                "payment_id": payment_id,
                "txn_id": txn_id,
                "context": context,
                "scenario_id": scenario_id,
                "generation": generation,
                "evidence_source": evidence_source,
                "status": status,
                "amount_paise": amount_paise,
                "src_bank": src_bank,
                "dst_bank": dst_bank,
                "message": message,
            }
            session.events.append(event)
            return dict(event)

    def get_events(self, session_id: str, *, after: int = 0, limit: int = 100) -> dict[str, Any]:
        """Return ordered events with seq > after and updated cursor."""
        with self._lock:
            session = self.require_active_session(session_id)
            matching = [ev for ev in session.events if ev["seq"] > after]
            sliced = [dict(ev) for ev in matching[:limit]]
            has_more = len(matching) > limit
            cursor = sliced[-1]["seq"] if sliced else max(after, session.next_seq - 1)
            return {
                "session_id": session.session_id,
                "events": sliced,
                "after": after,
                "cursor": cursor,
                "has_more": has_more,
            }

    # ------------------------------------------------------------------
    # Payment & Operation Idempotency Support
    # ------------------------------------------------------------------

    def begin_payment_operation(
        self,
        session_id: str,
        *,
        operation_id: str,
        recipient_id: str,
        amount_paise: int,
    ) -> tuple[str, OperationRecord]:
        """
        Coordinate concurrent/replayed payment operations by (session_id, operation_id).

        Returns ``(action, record)`` where action is one of:
        - ``"EXECUTE_NEW"``: caller owns execution of a brand-new operation
        - ``"EXECUTE_RECONCILE"``: caller owns timeout reconciliation using existing txn_id/idempotency_key
        - ``"RETURN_CACHED"``: already completed (wait completed if previously in-flight)
        """
        fingerprint = (recipient_id, amount_paise)
        wait_event: threading.Event | None = None

        while True:
            with self._lock:
                session = self.require_active_session(session_id)
                existing = session.payment_ops.get(operation_id)
                if existing is None:
                    payment_id = f"pay_{uuid.uuid4().hex[:16]}"
                    txn_id = f"PAY_{uuid.uuid4().hex[:16].upper()}"
                    idem_key = f"idem_{session_id[:16]}_{operation_id}"
                    rec = OperationRecord(
                        operation_id=operation_id,
                        fingerprint=fingerprint,
                        state="IN_FLIGHT",
                        payment_id=payment_id,
                        txn_id=txn_id,
                        idempotency_key=idem_key,
                    )
                    session.payment_ops[operation_id] = rec
                    return "EXECUTE_NEW", rec

                if existing.fingerprint != fingerprint:
                    raise SessionStoreError(
                        "ERR_OPERATION_CONFLICT",
                        409,
                        "Operation ID was already used with a different recipient or amount.",
                    )

                if existing.state == "COMPLETED":
                    return "RETURN_CACHED", existing

                if existing.state == "TIMEOUT_RECONCILE":
                    existing.state = "IN_FLIGHT"
                    existing.done_event = threading.Event()
                    return "EXECUTE_RECONCILE", existing

                wait_event = existing.done_event

            # Wait outside lock for concurrent in-flight caller to finish
            if wait_event is not None:
                wait_event.wait(timeout=15.0)

    def complete_payment_operation(
        self,
        session_id: str,
        operation_id: str,
        *,
        payment_record: dict[str, Any] | None = None,
        cached_result: dict[str, Any] | None = None,
        cached_error: tuple[str, int, str, bool] | None = None,
        timeout_reconcile: bool = False,
    ) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return
            op = session.payment_ops.get(operation_id)
            if op is None:
                return
            if payment_record is not None:
                pid = payment_record["payment_id"]
                if pid not in session.payments:
                    session.payment_order.append(pid)
                session.payments[pid] = payment_record

            if timeout_reconcile:
                op.state = "TIMEOUT_RECONCILE"
                op.cached_error = cached_error
            else:
                op.state = "COMPLETED"
                op.cached_result = cached_result
                op.cached_error = cached_error
            op.done_event.set()

    def evaluate_behavioural_rules_for_accepted_payment(
        self,
        session_id: str,
        *,
        payment_id: str,
        persona_id: str,
        amount_paise: int,
        high_value_paise: int = 10_000_000,
        velocity_count: int = 3,
        velocity_window_sec: int = 60,
        cumulative_amount_paise: int = 30_000_000,
        cumulative_window_sec: int = 300,
    ) -> tuple[int, list[dict[str, Any]]]:
        """
        Thread-safely evaluate gateway-level behavioural demo rules across distinct accepted
        PRIMARY_SYNTHETIC payments for the same payer without altering model evidence.
        """
        with self._lock:
            session = self.require_active_session(session_id)
            now_ts = int(self.now())
            prior_accepted = [
                p
                for p in session.payments.values()
                if p.get("payment_id") != payment_id
                and p.get("context", "PRIMARY_SYNTHETIC") == "PRIMARY_SYNTHETIC"
                and p.get("status") not in ("REJECTED", "ERROR")
                and p.get("persona_id") == persona_id
            ]

            rules: list[dict[str, Any]] = []
            amt = int(amount_paise)

            def _fmt_inr(paise_val: int) -> str:
                whole, frac = divmod(int(paise_val), 100)
                return f"₹{whole:,}.{frac:02d}"

            # Rule 1: High-value payment request
            if amt >= int(high_value_paise):
                rules.append(
                    {
                        "rule_id": "HIGH_VALUE_PAYMENT",
                        "rule_name": "High-value payment threshold",
                        "evidence_source": "RULE_BASED",
                        "advisory_only": True,
                        "payer_id": persona_id,
                        "observed_amount_paise": amt,
                        "threshold_paise": int(high_value_paise),
                        "observed_count": 1,
                        "window_sec": None,
                        "triggered_at_ts": now_ts,
                        "message": (
                            f"Rule triggered: High-value payment ({_fmt_inr(amt)} >= "
                            f"{_fmt_inr(high_value_paise)} threshold). Recommended for bank review only."
                        ),
                    }
                )

            # Rule 2: Rapid payment velocity (>= N distinct accepted payments within W sec)
            vel_recent = [
                p
                for p in prior_accepted
                if 0 <= (now_ts - int(p.get("accepted_ts", now_ts))) <= int(velocity_window_sec)
            ]
            vel_count = len(vel_recent) + 1
            vel_amount_sum = sum(int(p.get("amount_paise", 0)) for p in vel_recent) + amt
            if vel_count >= int(velocity_count):
                rules.append(
                    {
                        "rule_id": "HIGH_VELOCITY_PAYMENTS",
                        "rule_name": "High payment velocity",
                        "evidence_source": "RULE_BASED",
                        "advisory_only": True,
                        "payer_id": persona_id,
                        "observed_amount_paise": vel_amount_sum,
                        "threshold_count": int(velocity_count),
                        "observed_count": vel_count,
                        "window_sec": int(velocity_window_sec),
                        "triggered_at_ts": now_ts,
                        "message": (
                            f"Rule triggered: {vel_count} distinct payments by {persona_id} within "
                            f"{int(velocity_window_sec)}s (threshold {int(velocity_count)}, combined "
                            f"{_fmt_inr(vel_amount_sum)}). Recommended for bank review only."
                        ),
                    }
                )

            # Rule 3: Cumulative amount >= threshold within cumulative window
            cum_recent = [
                p
                for p in prior_accepted
                if 0 <= (now_ts - int(p.get("accepted_ts", now_ts))) <= int(cumulative_window_sec)
            ]
            cum_amount_paise = sum(int(p.get("amount_paise", 0)) for p in cum_recent) + amt
            cum_count = len(cum_recent) + 1
            if cum_amount_paise >= int(cumulative_amount_paise):
                rules.append(
                    {
                        "rule_id": "CUMULATIVE_HIGH_VALUE",
                        "rule_name": "High cumulative spend in short window",
                        "evidence_source": "RULE_BASED",
                        "advisory_only": True,
                        "payer_id": persona_id,
                        "observed_amount_paise": cum_amount_paise,
                        "threshold_paise": int(cumulative_amount_paise),
                        "observed_count": cum_count,
                        "window_sec": int(cumulative_window_sec),
                        "triggered_at_ts": now_ts,
                        "message": (
                            f"Rule triggered: Cumulative { _fmt_inr(cum_amount_paise) } across {cum_count} "
                            f"distinct payments within {int(cumulative_window_sec)}s "
                            f"(>= {_fmt_inr(cumulative_amount_paise)} threshold). Recommended for bank review only."
                        ),
                    }
                )

            return now_ts, rules

    def begin_review_operation(
        self,
        session_id: str | None,
        *,
        payment_id: str,
        operation_id: str,
        disposition: str,
        note: str,
    ) -> tuple[str, str, OperationRecord]:
        fingerprint = (payment_id, disposition, note)
        wait_event: threading.Event | None = None
        while True:
            with self._lock:
                target_id = session_id or self._active_session_id
                if not target_id:
                    raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "No active session found.")
                session = self.require_active_session(target_id)
                if payment_id not in session.payments:
                    raise SessionStoreError(
                        "ERR_PAYMENT_NOT_FOUND",
                        404,
                        "Payment was not found in this session.",
                    )
                existing = session.review_ops.get(operation_id)
                if existing is None:
                    rec = OperationRecord(
                        operation_id=operation_id,
                        fingerprint=fingerprint,
                        state="IN_FLIGHT",
                        payment_id=payment_id,
                    )
                    session.review_ops[operation_id] = rec
                    return "EXECUTE_NEW", target_id, rec
                if existing.fingerprint != fingerprint:
                    raise SessionStoreError(
                        "ERR_OPERATION_CONFLICT",
                        409,
                        "Operation ID was already used for a different review disposition.",
                    )
                if existing.state == "COMPLETED":
                    return "RETURN_CACHED", target_id, existing
                wait_event = existing.done_event
            if wait_event is not None:
                wait_event.wait(timeout=10.0)

    def complete_review_operation(
        self,
        session_id: str,
        operation_id: str,
        *,
        payment_id: str,
        review_payload: dict[str, Any] | None = None,
        cached_error: tuple[str, int, str, bool] | None = None,
    ) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return
            op = session.review_ops.get(operation_id)
            if op is None:
                return
            if review_payload is not None and payment_id in session.payments:
                session.payments[payment_id]["gateway_review"] = review_payload["gateway_review"]
            op.state = "COMPLETED"
            op.cached_result = review_payload
            op.cached_error = cached_error
            op.done_event.set()

    def begin_response_operation(
        self,
        session_id: str,
        *,
        payment_id: str,
        operation_id: str,
        response_value: str,
    ) -> tuple[str, OperationRecord]:
        fingerprint = (payment_id, response_value)
        wait_event: threading.Event | None = None
        while True:
            with self._lock:
                session = self.require_active_session(session_id)
                if payment_id not in session.payments:
                    raise SessionStoreError(
                        "ERR_PAYMENT_NOT_FOUND",
                        404,
                        "Payment was not found in this session.",
                    )
                existing = session.response_ops.get(operation_id)
                if existing is None:
                    rec = OperationRecord(
                        operation_id=operation_id,
                        fingerprint=fingerprint,
                        state="IN_FLIGHT",
                        payment_id=payment_id,
                    )
                    session.response_ops[operation_id] = rec
                    return "EXECUTE_NEW", rec
                if existing.fingerprint != fingerprint:
                    raise SessionStoreError(
                        "ERR_OPERATION_CONFLICT",
                        409,
                        "Operation ID was already used for a different payment response.",
                    )
                if existing.state == "COMPLETED":
                    return "RETURN_CACHED", existing
                wait_event = existing.done_event
            if wait_event is not None:
                wait_event.wait(timeout=10.0)

    def complete_response_operation(
        self,
        session_id: str,
        operation_id: str,
        *,
        payment_id: str,
        response_payload: dict[str, Any] | None = None,
        cached_error: tuple[str, int, str, bool] | None = None,
    ) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return
            op = session.response_ops.get(operation_id)
            if op is None:
                return
            if response_payload is not None and payment_id in session.payments:
                session.payments[payment_id]["customer_response"] = response_payload["customer_response"]
            op.state = "COMPLETED"
            op.cached_result = response_payload
            op.cached_error = cached_error
            op.done_event.set()

    def begin_operator_operation(
        self,
        operation_id: str,
        *,
        fingerprint: tuple[Any, ...],
    ) -> tuple[str, OperationRecord]:
        wait_event: threading.Event | None = None
        while True:
            with self._lock:
                existing = self._operator_ops.get(operation_id)
                if existing is None:
                    rec = OperationRecord(
                        operation_id=operation_id,
                        fingerprint=fingerprint,
                        state="IN_FLIGHT",
                    )
                    self._operator_ops[operation_id] = rec
                    return "EXECUTE_NEW", rec
                if existing.fingerprint != fingerprint:
                    raise SessionStoreError(
                        "ERR_OPERATION_CONFLICT",
                        409,
                        "Operation ID was already used with a different security demo kind.",
                    )
                if existing.state == "COMPLETED":
                    return "RETURN_CACHED", existing
                wait_event = existing.done_event
            if wait_event is not None:
                wait_event.wait(timeout=10.0)

    def complete_operator_operation(
        self,
        operation_id: str,
        *,
        cached_result: dict[str, Any] | None = None,
        cached_error: tuple[str, int, str, bool] | None = None,
    ) -> None:
        with self._lock:
            op = self._operator_ops.get(operation_id)
            if op is None:
                return
            op.state = "COMPLETED"
            op.cached_result = cached_result
            op.cached_error = cached_error
            op.done_event.set()

    def serialize_payment(self, rec: dict[str, Any], *, role: str) -> dict[str, Any]:
        """Serialize a stored payment with role-aware redaction."""
        assessment = rec.get("assessment")
        evidence_source = "TRAINED_MODEL" if isinstance(assessment, dict) and assessment.get("available") else "UNAVAILABLE"
        customer_response = rec.get("customer_response")
        gateway_review = rec.get("gateway_review")
        behavioural_rules = list(rec.get("behavioural_rules") or [])
        concern_open = (
            isinstance(customer_response, dict)
            and customer_response.get("response") == "CONCERN"
            and gateway_review is None
        )
        out: dict[str, Any] = {
            "payment_id": rec["payment_id"],
            "txn_id": rec.get("txn_id"),
            "status": rec["status"],
            "status_label": status_display_label(rec["status"]),
            "amount_paise": rec["amount_paise"],
            "currency": rec.get("currency", "INR"),
            "src_bank": rec["src_bank"],
            "dst_bank": rec["dst_bank"],
            "sender_name": rec.get("sender_name"),
            "recipient_id": rec.get("recipient_id"),
            "recipient_name": rec.get("recipient_name"),
            "context": rec.get("context", "PRIMARY_SYNTHETIC"),
            "created_at": rec["created_at"],
            "occurred_at": rec["created_at"],
            "ts": rec.get("ts"),
            "evidence_source": evidence_source,
            "assessment": assessment,
            "behavioural_rules": behavioural_rules,
            "behavioural_alert": rec.get("behavioural_alert"),
            "customer_response": customer_response,
            "gateway_review": gateway_review,
            "concern_review_required": concern_open,
            "review_notice": rec.get("review_notice"),
            "error_code": rec.get("error_code"),
            "error_message": rec.get("error_message"),
        }
        if role == "operator":
            out["src_account_token"] = rec.get("src_account_token")
            out["dst_account_token"] = rec.get("dst_account_token")
            out["audit_event_id"] = rec.get("audit_event_id")
            out["model_provenance"] = rec.get("model_provenance")
        return out

    def get_payments(self, session_id: str, *, role: str) -> dict[str, Any]:
        """Return sanitized payment list for the active session."""
        with self._lock:
            session = self.require_active_session(session_id)
            items = [
                self.serialize_payment(session.payments[pid], role=role)
                for pid in reversed(session.payment_order)
            ]
            return {
                "session_id": session.session_id,
                "payments": items,
                "count": len(items),
                "context": "PRIMARY_SYNTHETIC",
            }

    def get_payment(self, session_id: str, payment_id: str, *, role: str) -> dict[str, Any]:
        """Return Money Passport detail and payment-matched events for one payment."""
        with self._lock:
            session = self.require_active_session(session_id)
            rec = session.payments.get(payment_id)
            if rec is None:
                raise SessionStoreError("ERR_PAYMENT_NOT_FOUND", 404, "Payment not found in this session.")
            detail = self.serialize_payment(rec, role=role)
            detail["session_id"] = session.session_id
            detail["events"] = [dict(ev) for ev in session.events if ev.get("payment_id") == payment_id]
            return detail

    def get_operator_payment_lookup(self, payment_id: str, *, session_id: str | None = None) -> dict[str, Any]:
        """Resolve stored bank + src_account_token server-side for operator /explain/{payment_id}."""
        with self._lock:
            target_id = session_id or self._active_session_id
            if not target_id:
                raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "No active session found.")
            session = self.require_active_session(target_id)
            rec = session.payments.get(payment_id)
            if rec is None:
                raise SessionStoreError("ERR_PAYMENT_NOT_FOUND", 404, "Payment not found in this session.")
            return {
                "session_id": session.session_id,
                "payment_id": payment_id,
                "txn_id": rec.get("txn_id"),
                "src_bank": rec["src_bank"],
                "src_account_token": rec.get("src_account_token"),
            }
