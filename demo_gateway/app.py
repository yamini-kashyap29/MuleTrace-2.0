"""
MuleTrace 2.0 Lightweight Demo Gateway.

Runs separately from the frozen core banking backend (http://127.0.0.1:8000),
defaulting to port 8001. Enforces loopback + authorized operator routes,
single-use QR pairing, scoped customer sessions, server-signed synthetic
payments, Money Passport endpoints, operator analytics/explain/security-demo
adapters, and sanitized JSON errors.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Path as FastAPIPath, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr
from starlette.exceptions import HTTPException as StarletteHTTPException

from demo_gateway.config import (
    GatewayConfigError,
    GatewaySettings,
    load_gateway_settings,
    public_personas,
    public_recipients,
    resolve_effective_pairing_mode,
    resolve_lan_origin,
    resolve_session_pairing_urls,
)
from demo_gateway.core_client import CoreApiClient, CoreApiError
from demo_gateway.investigation.mappers import GatewayMappingError
from demo_gateway.investigation.service import (
    decide_case as inv_decide_case,
    evaluate_scenario as inv_evaluate_scenario,
    get_audit_records as inv_get_audit_records,
    get_case_detail as inv_get_case_detail,
    get_scenario_status as inv_get_scenario_status,
    get_scenario_trace as inv_get_scenario_trace,
    hold_case_transaction as inv_hold_case_transaction,
    release_case_transaction as inv_release_case_transaction,
    reset_scenario as inv_reset_scenario,
    step_scenario as inv_step_scenario,
)
from demo_gateway.payment_service import (
    execute_customer_payment,
    run_security_demonstration,
    submit_customer_payment_response,
    submit_operator_payment_review,
)
from demo_gateway.qr_util import generate_qr_svg
from demo_gateway.security import (
    CUSTOMER_COOKIE_NAME,
    OPERATOR_COOKIE_NAME,
    GatewaySecurityError,
    SlidingWindowRateLimiter,
    authenticate_operator,
    authenticate_scoped_actor,
    is_loopback_request,
    normalize_ip_for_bucket,
    validate_mutation_origin_and_csrf,
    verify_operator_token,
)
from demo_gateway.session_store import DemoSessionStore, SessionStoreError

UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
BANK_ORDER = ("HDFC", "ICIC", "PYTM", "SBIN")


class OperatorLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operator_token: StrictStr = Field(min_length=12, max_length=256)


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    persona_id: StrictStr = Field(default="payer_hdfc_01", min_length=1, max_length=64)
    ttl_seconds: StrictInt | None = Field(default=None, ge=60, le=7200)
    pair_ttl_seconds: StrictInt | None = Field(default=None, ge=1, le=600)


class ResetSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: StrictStr | None = Field(default=None, min_length=1, max_length=128)


class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: StrictStr = Field(min_length=4, max_length=128)


class CreatePaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    recipient_id: StrictStr = Field(min_length=1, max_length=64)
    amount_paise: StrictInt = Field(ge=100, le=50_000_000)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)


class CustomerResponseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    response: Literal["RECOGNIZED", "CONCERN"]


class OperatorReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    disposition: Literal["ACKNOWLEDGED", "ESCALATED_FOR_REVIEW", "CLEARED_NO_ACTION"]
    note: StrictStr = Field(default="", max_length=280)


class SecurityDemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["VALID", "TAMPER", "REPLAY", "RETRY"]
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)


class ScenarioStepBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    expected_generation: StrictInt = Field(ge=0)
    expected_step: StrictInt = Field(ge=0)
    mode: Literal["step"] = "step"
    max_events: StrictInt = Field(default=1, ge=1, le=1)


class ScenarioResetBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    expected_generation: StrictInt = Field(ge=0)


class ScenarioEvaluateBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    generation: StrictInt | None = Field(default=None, ge=0)
    legitimate_activity_indicators: list[StrictStr] | None = Field(default=None, max_length=16)


class CaseDecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    decision: Literal["APPROVE", "RELEASE", "OVERRIDE"]
    expected_version: StrictInt = Field(ge=1)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    reason_code: StrictStr = Field(min_length=1, max_length=128)
    data_context: StrictStr = Field(default="SCENARIO_REPLAY", min_length=1, max_length=64)
    scenario_id: StrictStr | None = Field(default=None, min_length=1, max_length=32)


class CaseHoldBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    txn_id: StrictStr | None = Field(default=None, min_length=1, max_length=160)
    case_id: StrictStr | None = Field(default=None, min_length=1, max_length=160)
    expected_version: StrictInt = Field(ge=1)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    reason_code: StrictStr = Field(min_length=1, max_length=128)
    ttl_sec: StrictInt = Field(default=3600, ge=60, le=86400)
    data_context: StrictStr = Field(default="SCENARIO_REPLAY", min_length=1, max_length=64)
    scenario_id: StrictStr | None = Field(default=None, min_length=1, max_length=32)
    synthetic_confirmation: bool = False


class CaseReleaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    txn_id: StrictStr | None = Field(default=None, min_length=1, max_length=160)
    case_id: StrictStr | None = Field(default=None, min_length=1, max_length=160)
    expected_version: StrictInt = Field(ge=1)
    operation_id: StrictStr = Field(pattern=UUID_PATTERN)
    reason_code: StrictStr = Field(min_length=1, max_length=128)
    data_context: StrictStr = Field(default="SCENARIO_REPLAY", min_length=1, max_length=64)
    scenario_id: StrictStr | None = Field(default=None, min_length=1, max_length=32)
    synthetic_confirmation: bool = False


def _error_json(
    code: str,
    status_code: int,
    message: str,
    *,
    retryable: bool = False,
    retry_after_sec: int | None = None,
) -> JSONResponse:
    headers = {"Retry-After": str(retry_after_sec)} if retry_after_sec else None
    return JSONResponse(
        status_code=status_code,
        content={
            "code": code,
            "message": message,
            "retryable": retryable,
        },
        headers=headers,
    )


def create_gateway_app(
    *,
    settings: GatewaySettings | None = None,
    store: DemoSessionStore | None = None,
    core_client: CoreApiClient | None = None,
    serve_dist: bool = True,
) -> FastAPI:
    cfg = settings or load_gateway_settings()
    session_store = store or DemoSessionStore(
        default_session_ttl_sec=cfg.session_ttl_sec,
        default_pair_ttl_sec=cfg.pair_code_ttl_sec,
    )
    upstream = core_client or CoreApiClient(cfg.core_api_url)
    rate_limiter = SlidingWindowRateLimiter(cfg.rate_limit_rpm)

    app = FastAPI(title="MuleTrace Demo Gateway", version="0.2.0", docs_url=None, redoc_url=None)
    app.state.settings = cfg
    app.state.store = session_store
    app.state.core_client = upstream

    @app.middleware("http")
    async def gateway_guard_middleware(request: Request, call_next):
        path = request.url.path

        # Never expose core /api proxy routes on the gateway
        if path == "/api" or path.startswith("/api/"):
            return _error_json(
                "ERR_ROUTE_NOT_EXPOSED",
                403,
                "Core banking API routes are not exposed through the demo gateway.",
            )

        # Operator-only investigation UI is loopback-restricted
        if (path == "/investigation" or path.startswith("/investigation/")) and not is_loopback_request(request):
            return _error_json(
                "ERR_LOOPBACK_REQUIRED",
                403,
                "Investigation interface is restricted to the local loopback interface.",
            )

        # Bounded request size check for mutations
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            content_len = request.headers.get("content-length")
            if content_len:
                try:
                    if int(content_len) > cfg.max_body_bytes:
                        return _error_json(
                            "ERR_PAYLOAD_TOO_LARGE",
                            413,
                            f"Request payload exceeds {cfg.max_body_bytes} byte limit.",
                        )
                except ValueError:
                    return _error_json("ERR_INVALID_CONTENT_LENGTH", 400, "Invalid Content-Length header.")
            body = await request.body()
            if len(body) > cfg.max_body_bytes:
                return _error_json(
                    "ERR_PAYLOAD_TOO_LARGE",
                    413,
                    f"Request payload exceeds {cfg.max_body_bytes} byte limit.",
                )

        # Rate-limit /demo/v1 API requests per client IP + actor hint + method group
        if path.startswith("/demo/v1/"):
            group = "mutation" if request.method in ("POST", "PUT", "PATCH", "DELETE") else "read"
            actor_bucket = (request.headers.get("x-demo-actor") or "anon").strip().lower()[:16]
            limit = max(cfg.rate_limit_rpm, 180) if group == "read" else cfg.rate_limit_rpm
            try:
                rate_limiter.check(
                    f"{normalize_ip_for_bucket(request)}:{actor_bucket}:{group}",
                    limit_override=limit,
                )
            except GatewaySecurityError as exc:
                return _error_json(
                    exc.code,
                    exc.status_code,
                    exc.message,
                    retryable=exc.retryable,
                    retry_after_sec=exc.retry_after_sec,
                )

        return await call_next(request)

    @app.exception_handler(GatewaySecurityError)
    async def handle_security_error(_request: Request, exc: GatewaySecurityError):
        return _error_json(
            exc.code,
            exc.status_code,
            exc.message,
            retryable=exc.retryable,
            retry_after_sec=exc.retry_after_sec,
        )

    @app.exception_handler(SessionStoreError)
    async def handle_store_error(_request: Request, exc: SessionStoreError):
        return _error_json(exc.code, exc.status_code, exc.message, retryable=exc.retryable)

    @app.exception_handler(CoreApiError)
    async def handle_core_error(_request: Request, exc: CoreApiError):
        return _error_json(exc.code, exc.status_code, exc.message, retryable=exc.retryable)

    @app.exception_handler(GatewayMappingError)
    async def handle_mapping_error(_request: Request, exc: GatewayMappingError):
        return _error_json(exc.code, exc.status_code, exc.message, retryable=exc.retryable)

    @app.exception_handler(GatewayConfigError)
    async def handle_config_error(_request: Request, exc: GatewayConfigError):
        return _error_json("ERR_GATEWAY_CONFIG", 500, str(exc), retryable=False)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, _exc: RequestValidationError):
        return _error_json(
            "ERR_INVALID_REQUEST",
            422,
            "Request failed strict schema validation.",
            retryable=False,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return _error_json("ERR_NOT_FOUND", 404, "Endpoint not found.", retryable=False)
        return _error_json(f"ERR_HTTP_{exc.status_code}", exc.status_code, "Request rejected.", retryable=False)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception):
        return _error_json(
            "ERR_INTERNAL",
            500,
            "Internal gateway error.",
            retryable=True,
        )

    def _cookie_secure(request: Request) -> bool:
        return request.url.scheme == "https"

    # ------------------------------------------------------------------
    # Scoped Operator Login / Logout / Reset (loopback-only)
    # ------------------------------------------------------------------

    @app.post("/demo/v1/operator/login")
    def operator_login(body: OperatorLoginRequest, request: Request, response: Response) -> dict[str, Any]:
        if not is_loopback_request(request):
            raise GatewaySecurityError(
                "ERR_LOOPBACK_REQUIRED",
                403,
                "Operator login is restricted to the local loopback interface.",
            )
        validate_mutation_origin_and_csrf(
            request, cfg, auth_via_cookie=False, require_csrf_for_cookie=False
        )
        if not verify_operator_token(body.operator_token, cfg.operator_token):
            raise GatewaySecurityError(
                "ERR_OPERATOR_UNAUTHORIZED",
                401,
                "Invalid demo operator token.",
            )
        response.set_cookie(
            key=OPERATOR_COOKIE_NAME,
            value=cfg.operator_token,
            httponly=True,
            samesite="lax",
            secure=_cookie_secure(request),
            path="/demo/v1",
            max_age=cfg.session_ttl_sec,
        )
        return {"authenticated": True, "role": "operator"}

    @app.post("/demo/v1/operator/logout")
    def operator_logout(request: Request, response: Response) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        response.delete_cookie(key=OPERATOR_COOKIE_NAME, path="/demo/v1")
        return {"authenticated": False}

    @app.post("/demo/v1/sessions/reset")
    def reset_session(
        request: Request,
        body: ResetSessionRequest | None = None,
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        target_id = session_store.reset_session(body.session_id if body else None)
        return {"reset": True, "session_id": target_id}

    # ------------------------------------------------------------------
    # Session & Pairing Endpoints
    # ------------------------------------------------------------------

    @app.post("/demo/v1/sessions")
    def create_session(
        request: Request,
        body: CreateSessionRequest | None = None,
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)

        req_body = body or CreateSessionRequest()
        created = session_store.create_session(
            persona_id=req_body.persona_id,
            ttl_seconds=req_body.ttl_seconds,
            pair_ttl_seconds=req_body.pair_ttl_seconds,
        )
        pairing_info = resolve_session_pairing_urls(cfg, created["pairing_code"])
        qr_svg = generate_qr_svg(pairing_info["qr_target_url"]) if pairing_info["qr_target_url"] else None

        if pairing_info["gateway_mode"] == "local_only":
            transport_sec = "loopback_local_only"
            warning_msg = (
                "LocalOnly mode is active on 127.0.0.1. Use the laptop simulator URL; "
                "physical phone QR pairing requires restarting in PrivateLan mode."
            )
        else:
            transport_sec = "https" if pairing_info["is_https"] else "private_lan_http_demo_only"
            warning_msg = (
                None
                if pairing_info["is_https"]
                else "Synthetic demo over private LAN/hotspot HTTP only; do not use real credentials or public networks."
            )

        return {
            **created,
            "gateway_mode": pairing_info["gateway_mode"],
            "physical_phone_supported": pairing_info["physical_phone_supported"],
            "lan_origin": pairing_info["lan_origin"],
            "lan_pairing_url": pairing_info["lan_pairing_url"],
            "local_pairing_url": pairing_info["local_pairing_url"],
            "pairing_url": pairing_info["pairing_url"],
            "pairing_qr_svg": qr_svg,
            "transport_security": transport_sec,
            "private_network_warning": warning_msg,
        }

    @app.post("/demo/v1/pair")
    def pair_customer(body: PairRequest, request: Request, response: Response) -> dict[str, Any]:
        validate_mutation_origin_and_csrf(
            request, cfg, auth_via_cookie=False, require_csrf_for_cookie=False
        )
        raw_customer_token, summary = session_store.redeem_pairing_code(body.code)
        response.set_cookie(
            key=CUSTOMER_COOKIE_NAME,
            value=raw_customer_token,
            httponly=True,
            samesite="lax",
            secure=_cookie_secure(request),
            path="/demo/v1",
            max_age=cfg.session_ttl_sec,
        )
        personas = public_personas()
        active_persona = next((p for p in personas if p["id"] == summary["persona_id"]), personas[0])
        return {
            **summary,
            "active_persona": active_persona,
            "personas": personas,
            "recipients": public_recipients(),
        }

    @app.get("/demo/v1/session")
    def get_session(
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_scoped_actor(
            request, cfg, session_store, requested_session_id=session_id
        )
        personas = public_personas()
        recipients = public_recipients()

        if actor.role == "customer":
            assert actor.session_id is not None
            summary = session_store.get_session_summary(actor.session_id)
            if summary is None:
                raise SessionStoreError("ERR_SESSION_EXPIRED", 401, "Demo session expired or reset.")
            active_persona = next((p for p in personas if p["id"] == summary["persona_id"]), personas[0])
            return {
                "role": "customer",
                "session_id": summary["session_id"],
                "expires_at": summary["expires_at"],
                "active_persona": active_persona,
                "personas": [active_persona],
                "recipients": recipients,
                "event_cursor": summary["event_cursor"],
                "payment_count": summary["payment_count"],
                "synthetic_demo_only": True,
            }

        summary = session_store.get_session_summary(session_id)
        if session_id and summary is None:
            raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "Requested session not found or expired.")
        active_persona = (
            next((p for p in personas if p["id"] == summary["persona_id"]), personas[0])
            if summary
            else None
        )
        effective_mode = resolve_effective_pairing_mode(cfg)
        return {
            "role": "operator",
            "gateway_mode": effective_mode,
            "physical_phone_supported": effective_mode == "private_lan",
            "session_id": summary["session_id"] if summary else None,
            "expires_at": summary["expires_at"] if summary else None,
            "active_persona": active_persona,
            "personas": personas,
            "recipients": recipients,
            "event_cursor": summary["event_cursor"] if summary else 0,
            "payment_count": summary["payment_count"] if summary else 0,
            "synthetic_demo_only": True,
        }

    @app.get("/demo/v1/events")
    def get_events(
        request: Request,
        after: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_scoped_actor(
            request, cfg, session_store, requested_session_id=session_id
        )
        if actor.role == "customer":
            assert actor.session_id is not None
            return session_store.get_events(actor.session_id, after=after, limit=limit)

        summary = session_store.get_session_summary(session_id)
        if summary is None:
            if session_id:
                raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "Demo session not found or expired.")
            return {
                "session_id": None,
                "events": [],
                "after": after,
                "cursor": after,
                "has_more": False,
            }
        return session_store.get_events(summary["session_id"], after=after, limit=limit)

    # ------------------------------------------------------------------
    # Payments, Money Passport & Customer Response Endpoints
    # ------------------------------------------------------------------

    @app.get("/demo/v1/payments")
    def get_payments(
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_scoped_actor(
            request, cfg, session_store, requested_session_id=session_id
        )
        if actor.role == "customer":
            assert actor.session_id is not None
            return session_store.get_payments(actor.session_id, role="customer")

        summary = session_store.get_session_summary(session_id)
        if summary is None:
            if session_id:
                raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "Demo session not found or expired.")
            return {
                "session_id": None,
                "payments": [],
                "count": 0,
                "context": "PRIMARY_SYNTHETIC",
            }
        return session_store.get_payments(summary["session_id"], role="operator")

    @app.post("/demo/v1/payments")
    def create_payment(body: CreatePaymentRequest, request: Request) -> dict[str, Any]:
        actor = authenticate_scoped_actor(request, cfg, session_store)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        if actor.role != "customer" or not actor.session_id or not actor.persona_id:
            raise GatewaySecurityError(
                "ERR_CUSTOMER_SESSION_REQUIRED",
                403,
                "Payments must be initiated from a paired customer session.",
            )
        return execute_customer_payment(
            session_store,
            upstream,
            session_id=actor.session_id,
            persona_id=actor.persona_id,
            recipient_id=body.recipient_id,
            amount_paise=body.amount_paise,
            operation_id=body.operation_id,
            rule_high_value_paise=cfg.rule_high_value_paise,
            rule_velocity_count=cfg.rule_velocity_count,
            rule_velocity_window_sec=cfg.rule_velocity_window_sec,
            rule_cumulative_amount_paise=cfg.rule_cumulative_amount_paise,
            rule_cumulative_window_sec=cfg.rule_cumulative_window_sec,
        )

    @app.get("/demo/v1/payments/{payment_id}")
    def get_payment_detail(
        payment_id: str,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_scoped_actor(
            request, cfg, session_store, requested_session_id=session_id
        )
        if actor.role == "customer":
            assert actor.session_id is not None
            return session_store.get_payment(actor.session_id, payment_id, role="customer")

        summary = session_store.get_session_summary(session_id)
        if summary is None:
            raise SessionStoreError("ERR_SESSION_NOT_FOUND", 404, "No active session found.")
        return session_store.get_payment(summary["session_id"], payment_id, role="operator")

    @app.post("/demo/v1/payments/{payment_id}/response")
    def post_customer_response(
        payment_id: str,
        body: CustomerResponseRequest,
        request: Request,
    ) -> dict[str, Any]:
        actor = authenticate_scoped_actor(request, cfg, session_store)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        if actor.role != "customer" or not actor.session_id:
            raise GatewaySecurityError(
                "ERR_CUSTOMER_SESSION_REQUIRED",
                403,
                "Customer responses must be submitted from the paired customer session.",
            )
        return submit_customer_payment_response(
            session_store,
            session_id=actor.session_id,
            payment_id=payment_id,
            response_value=body.response,
            operation_id=body.operation_id,
        )

    @app.post("/demo/v1/payments/{payment_id}/review")
    def post_operator_payment_review(
        payment_id: str,
        body: OperatorReviewRequest,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        return submit_operator_payment_review(
            session_store,
            session_id=session_id,
            payment_id=payment_id,
            disposition=body.disposition,
            note=body.note,
            operation_id=body.operation_id,
        )

    # ------------------------------------------------------------------
    # Operator-Only Gateway Endpoints (Loopback + Authorized)
    # ------------------------------------------------------------------

    @app.get("/demo/v1/bank-summary")
    def get_bank_summary(request: Request) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        core_ready = False
        core_error = None
        try:
            health = upstream.health()
            core_ready = bool(health.get("ready", False))
            core_error = health.get("error")
        except CoreApiError as exc:
            core_error = exc.message

        banks: dict[str, Any] = {}
        unavailable_banks: list[str] = []
        for bank_code in BANK_ORDER:
            try:
                status = upstream.bank_status(bank_code)
                banks[bank_code] = {
                    "bank_code": bank_code,
                    "available": True,
                    "accounts_count": int(status.get("accounts_count", 0)),
                    "transactions_count": int(status.get("transactions_count", 0)),
                    "status_counts": dict(status.get("status_counts") or {}),
                    "total_held_paise": int(status.get("total_held_paise", 0)),
                    "synthetic_prototype": bool(status.get("synthetic_prototype", True)),
                }
            except CoreApiError as exc:
                unavailable_banks.append(bank_code)
                banks[bank_code] = {
                    "bank_code": bank_code,
                    "available": False,
                    "error": {"code": exc.code, "message": exc.message},
                }

        return {
            "context": "PRIMARY_SYNTHETIC",
            "core_ready": core_ready,
            "core_error": core_error,
            "banks": banks,
            "unavailable_banks": unavailable_banks,
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    @app.get("/demo/v1/analytics")
    def get_analytics(request: Request) -> dict[str, Any]:
        authenticate_operator(request, cfg)

        try:
            overview_data = upstream.overview()
            historical_overview = {"available": True, "data": overview_data, "error": None}
        except CoreApiError as exc:
            historical_overview = {
                "available": False,
                "data": None,
                "error": {"code": exc.code, "message": exc.message, "retryable": exc.retryable},
            }

        try:
            bench_data = upstream.benchmarks()
            b4_benchmark = {"available": True, "data": bench_data, "error": None}
        except CoreApiError as exc:
            b4_benchmark = {
                "available": False,
                "data": None,
                "error": {"code": exc.code, "message": exc.message, "retryable": exc.retryable},
            }

        return {
            "historical_overview": historical_overview,
            "b4_benchmark": b4_benchmark,
            "note": (
                "Historical overview (15,000-account batch) and B4 chronological benchmark "
                "are separate offline synthetic experiments and are distinct from live session counts."
            ),
        }

    def _safe_ring_account_ref(raw_id: str, bank: str) -> tuple[str, str]:
        digest = hmac.new(
            cfg.operator_token.encode("utf-8"),
            f"{bank}:{raw_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:12]
        return f"ring_acct_{digest}", f"{bank or 'BANK'} · …{digest[-4:].upper()}"

    @app.get("/demo/v1/rings")
    def get_historical_rings(request: Request) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        raw_rings = upstream.rings()
        rings_list = raw_rings if isinstance(raw_rings, list) else []
        cleaned_rings: list[dict[str, Any]] = []
        for row in rings_list:
            if not isinstance(row, dict) or row.get("cluster") is None:
                continue
            raw_banks = row.get("banks")
            if isinstance(raw_banks, str):
                banks = [b.strip() for b in raw_banks.split(",") if b.strip()]
            elif isinstance(raw_banks, list):
                banks = [str(b).strip() for b in raw_banks if str(b).strip()]
            else:
                banks = []
            cleaned_rings.append(
                {
                    "cluster": int(row["cluster"]),
                    "size": int(row.get("size") or 0),
                    "banks": banks,
                    "n_banks": int(row.get("n_banks") or len(banks)),
                    "mean_risk": float(row["mean_risk"]) if row.get("mean_risk") is not None else None,
                    "max_risk": float(row["max_risk"]) if row.get("max_risk") is not None else None,
                    "internal_edges": int(row["internal_edges"]) if row.get("internal_edges") is not None else None,
                }
            )

        return {
            "available": True,
            "source": "HISTORICAL_SYNTHETIC_ANALYSIS",
            "algorithm": "NetworkX Louvain community detection (min_size=3)",
            "summary": {
                "total_rings": len(cleaned_rings),
                "multi_bank_rings": sum(1 for r in cleaned_rings if r["n_banks"] > 1),
                "participating_accounts": sum(r["size"] for r in cleaned_rings),
                "largest_ring_size": max((r["size"] for r in cleaned_rings), default=0),
            },
            "rings": cleaned_rings,
        }

    @app.get("/demo/v1/rings/{cluster_id}")
    def get_historical_ring_detail(
        request: Request,
        cluster_id: int = FastAPIPath(..., ge=0, le=10000),
    ) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        raw_detail = upstream.ring_detail(cluster_id)
        summary_raw = raw_detail.get("summary") if isinstance(raw_detail, dict) else None
        members_raw = raw_detail.get("members") if isinstance(raw_detail, dict) else None
        if not isinstance(summary_raw, dict):
            raise SessionStoreError(
                "ERR_RING_NOT_FOUND",
                404,
                f"Historical ring cluster {cluster_id} was not found.",
            )

        members_list = [m for m in (members_raw or []) if isinstance(m, dict) and m.get("account_id")]
        member_by_raw_id: dict[str, dict[str, Any]] = {str(m["account_id"]): m for m in members_list}

        raw_to_safe: dict[str, tuple[str, str]] = {}

        def _ref_for(raw_id: str, bank: str) -> tuple[str, str]:
            if raw_id not in raw_to_safe:
                raw_to_safe[raw_id] = _safe_ring_account_ref(raw_id, bank)
            return raw_to_safe[raw_id]

        safe_members: list[dict[str, Any]] = []
        nodes_by_raw: dict[str, dict[str, Any]] = {}
        for m in members_list:
            raw_id = str(m["account_id"])
            bank = str(m.get("bank") or "UNKNOWN")
            safe_id, safe_label = _ref_for(raw_id, bank)
            risk = float(m["risk"]) if m.get("risk") is not None else None
            safe_members.append(
                {
                    "account_ref": safe_id,
                    "label": safe_label,
                    "bank": bank,
                    "risk": risk,
                    "cluster": int(m.get("cluster") if m.get("cluster") is not None else cluster_id),
                }
            )
            nodes_by_raw[raw_id] = {
                "id": safe_id,
                "label": safe_label,
                "bank": bank,
                "risk": risk,
                "cluster": int(m.get("cluster") if m.get("cluster") is not None else cluster_id),
                "in_ring": True,
                "role": "RING_MEMBER",
            }

        # Sort anchors by highest risk to retrieve real transaction edges inside the community
        anchors = sorted(
            members_list,
            key=lambda m: float(m.get("risk") or 0.0),
            reverse=True,
        )[:3]

        edges_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
        network_available = False
        network_unavailable_reason: str | None = None

        if anchors:
            for anchor in anchors:
                try:
                    net = upstream.account_network(str(anchor["account_id"]), hops=2, cap=80)
                    network_available = True
                except CoreApiError as exc:
                    if not network_available:
                        network_unavailable_reason = exc.message
                    continue

                for n in net.get("nodes") or []:
                    raw_id = str(n.get("id") or "")
                    if not raw_id:
                        continue
                    bank = str(n.get("bank") or "UNKNOWN")
                    safe_id, safe_label = _ref_for(raw_id, bank)
                    in_ring = raw_id in member_by_raw_id
                    if raw_id not in nodes_by_raw:
                        raw_cluster = n.get("cluster")
                        nodes_by_raw[raw_id] = {
                            "id": safe_id,
                            "label": safe_label,
                            "bank": bank,
                            "risk": float(n["risk"]) if n.get("risk") is not None else None,
                            "cluster": int(raw_cluster) if raw_cluster is not None else None,
                            "in_ring": in_ring,
                            "role": "RING_MEMBER" if in_ring else "NEIGHBOR_CONTEXT",
                        }

                for e in net.get("edges") or []:
                    src_raw = str(e.get("source") or "")
                    dst_raw = str(e.get("target") or "")
                    if not src_raw or not dst_raw or src_raw not in nodes_by_raw or dst_raw not in nodes_by_raw:
                        continue
                    src_safe = nodes_by_raw[src_raw]["id"]
                    dst_safe = nodes_by_raw[dst_raw]["id"]
                    key = (src_safe, dst_safe)
                    if key not in edges_by_pair:
                        edges_by_pair[key] = {
                            "id": f"re_{src_safe[-6:]}_{dst_safe[-6:]}",
                            "source": src_safe,
                            "target": dst_safe,
                            "value_inr": float(e["value"]) if e.get("value") is not None else None,
                            "n_txn": int(e["n_txn"]) if e.get("n_txn") is not None else None,
                            "internal_to_ring": (src_raw in member_by_raw_id and dst_raw in member_by_raw_id),
                        }

                # Stop early once we have observed all expected internal edges for this ring
                expected_internal = int(summary_raw.get("internal_edges") or 0)
                observed_internal = sum(1 for edge in edges_by_pair.values() if edge["internal_to_ring"])
                if expected_internal > 0 and observed_internal >= expected_internal:
                    break
        else:
            network_unavailable_reason = "No member accounts available to build ring network."

        raw_banks = summary_raw.get("banks")
        banks = (
            [b.strip() for b in raw_banks.split(",") if b.strip()]
            if isinstance(raw_banks, str)
            else list(raw_banks or [])
        )
        return {
            "source": "HISTORICAL_SYNTHETIC_ANALYSIS",
            "cluster": int(summary_raw.get("cluster", cluster_id)),
            "summary": {
                "cluster": int(summary_raw.get("cluster", cluster_id)),
                "size": int(summary_raw.get("size") or len(safe_members)),
                "banks": banks,
                "n_banks": int(summary_raw.get("n_banks") or len(banks)),
                "mean_risk": float(summary_raw["mean_risk"]) if summary_raw.get("mean_risk") is not None else None,
                "max_risk": float(summary_raw["max_risk"]) if summary_raw.get("max_risk") is not None else None,
                "internal_edges": int(summary_raw["internal_edges"]) if summary_raw.get("internal_edges") is not None else None,
            },
            "members": safe_members,
            "network_available": network_available,
            "network_unavailable_reason": None if network_available else (network_unavailable_reason or "Account neighbourhood graph is unavailable."),
            "nodes": list(nodes_by_raw.values()),
            "edges": list(edges_by_pair.values()),
        }

    @app.get("/demo/v1/explain/{payment_id}")
    def explain_payment(
        payment_id: str,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        lookup = session_store.get_operator_payment_lookup(payment_id, session_id=session_id)
        src_token = lookup.get("src_account_token")
        if not src_token:
            raise SessionStoreError(
                "ERR_EXPLAIN_UNAVAILABLE",
                404,
                "Payment does not have a core sender token to explain.",
            )
        raw = upstream.explain_account(src_token, lookup["src_bank"])
        return {
            "session_id": lookup["session_id"],
            "payment_id": payment_id,
            "txn_id": lookup.get("txn_id"),
            "bank_id": raw.get("bank_id", lookup["src_bank"]),
            "available": bool(raw.get("available", False)),
            "assessment_incomplete": bool(raw.get("assessment_incomplete", True)),
            "risk_score": raw.get("risk_score"),
            "risk_score_type": raw.get("risk_score_type"),
            "history_count": raw.get("history_count"),
            "feature_coverage": raw.get("feature_coverage"),
            "approved_reason_codes": raw.get("approved_reason_codes") or [],
            "unavailable_reason": raw.get("unavailable_reason"),
            "shap_available": bool(raw.get("shap_available", False)),
            "shap_unavailable_reason": raw.get("shap_unavailable_reason"),
            "shap": raw.get("shap"),
            "model_provenance": raw.get("model_provenance"),
        }

    @app.post("/demo/v1/security-demo")
    def post_security_demo(body: SecurityDemoRequest, request: Request) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        return run_security_demonstration(
            session_store,
            upstream,
            kind=body.kind,
            operation_id=body.operation_id,
        )

    # ------------------------------------------------------------------
    # Investigation, Scenario, Case & Audit Routes (Issue #3, Operator-Only)
    # ------------------------------------------------------------------

    def _validate_optional_session(session_id: str | None) -> None:
        if session_id is not None:
            session_store.require_active_session(session_id)

    @app.get("/demo/v1/scenarios/{scenario_id}")
    def get_scenario(
        scenario_id: str,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        _validate_optional_session(session_id)
        return inv_get_scenario_status(upstream, scenario_id)

    @app.post("/demo/v1/scenarios/{scenario_id}/step")
    def post_scenario_step(
        scenario_id: str,
        body: ScenarioStepBody,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        _validate_optional_session(session_id)
        return inv_step_scenario(
            upstream,
            scenario_id,
            operation_id=body.operation_id,
            expected_generation=body.expected_generation,
            expected_step=body.expected_step,
        )

    @app.post("/demo/v1/scenarios/{scenario_id}/reset")
    def post_scenario_reset(
        scenario_id: str,
        body: ScenarioResetBody,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        _validate_optional_session(session_id)
        return inv_reset_scenario(
            upstream,
            scenario_id,
            operation_id=body.operation_id,
            expected_generation=body.expected_generation,
        )

    @app.get("/demo/v1/scenarios/{scenario_id}/trace")
    def get_scenario_trace(
        scenario_id: str,
        request: Request,
        generation: int | None = Query(default=None, ge=0),
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        _validate_optional_session(session_id)
        return inv_get_scenario_trace(upstream, scenario_id, generation=generation)

    @app.post("/demo/v1/scenarios/{scenario_id}/evaluate")
    def post_scenario_evaluate(
        scenario_id: str,
        body: ScenarioEvaluateBody,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        _validate_optional_session(session_id)
        return inv_evaluate_scenario(
            upstream,
            scenario_id,
            operation_id=body.operation_id,
            generation=body.generation,
            legitimate_activity_indicators=body.legitimate_activity_indicators,
        )

    @app.get("/demo/v1/cases/{case_id}")
    def get_case(
        case_id: str,
        request: Request,
        scenario_id: str | None = Query(default=None, min_length=1, max_length=32),
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        _validate_optional_session(session_id)
        return inv_get_case_detail(upstream, case_id, scenario_id=scenario_id)

    @app.post("/demo/v1/cases/{case_id}/decision")
    def post_case_decision(
        case_id: str,
        body: CaseDecisionBody,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        _validate_optional_session(session_id)
        return inv_decide_case(
            upstream,
            case_id,
            decision=body.decision,
            expected_version=body.expected_version,
            operation_id=body.operation_id,
            reason_code=body.reason_code,
            data_context=body.data_context,
            scenario_id=body.scenario_id,
        )

    @app.post("/demo/v1/cases/{case_id}/hold")
    def post_case_hold(
        case_id: str,
        body: CaseHoldBody,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        _validate_optional_session(session_id)
        return inv_hold_case_transaction(
            upstream,
            case_id,
            txn_id=body.txn_id,
            body_case_id=body.case_id,
            expected_version=body.expected_version,
            operation_id=body.operation_id,
            reason_code=body.reason_code,
            ttl_sec=body.ttl_sec,
            data_context=body.data_context,
            scenario_id=body.scenario_id,
            synthetic_confirmation=body.synthetic_confirmation,
        )

    @app.post("/demo/v1/cases/{case_id}/release")
    def post_case_release(
        case_id: str,
        body: CaseReleaseBody,
        request: Request,
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        actor = authenticate_operator(request, cfg)
        validate_mutation_origin_and_csrf(request, cfg, auth_via_cookie=actor.auth_via_cookie)
        _validate_optional_session(session_id)
        return inv_release_case_transaction(
            upstream,
            case_id,
            txn_id=body.txn_id,
            body_case_id=body.case_id,
            expected_version=body.expected_version,
            operation_id=body.operation_id,
            reason_code=body.reason_code,
            data_context=body.data_context,
            scenario_id=body.scenario_id,
            synthetic_confirmation=body.synthetic_confirmation,
        )

    @app.get("/demo/v1/audit")
    def get_audit(
        request: Request,
        verify_chain: bool = Query(default=True),
        data_context: str = Query(default="SCENARIO_REPLAY", min_length=1, max_length=64),
        scenario_id: str | None = Query(default=None, min_length=1, max_length=32),
        action: str | None = Query(default=None, min_length=1, max_length=128),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        authenticate_operator(request, cfg)
        _validate_optional_session(session_id)
        return inv_get_audit_records(
            upstream,
            verify_chain=verify_chain,
            data_context=data_context,
            scenario_id=scenario_id,
            action=action,
            limit=limit,
            offset=offset,
        )

    # ------------------------------------------------------------------
    # Temporary Stage 1 & Scoped React Mobile Entries
    # ------------------------------------------------------------------

    @app.get("/stage1-test", response_class=HTMLResponse, include_in_schema=False)
    def stage1_test_entry() -> HTMLResponse:
        test_html = Path(__file__).resolve().parent / "static" / "stage1_test.html"
        if not test_html.is_file():
            return HTMLResponse("<h1>Stage 1 test UI not found</h1>", status_code=404)
        return HTMLResponse(test_html.read_text(encoding="utf-8"))

    mobile_static_dir = Path(__file__).resolve().parent / "static" / "mobile"
    if mobile_static_dir.is_dir():
        app.mount(
            "/mobile",
            StaticFiles(directory=str(mobile_static_dir), html=True),
            name="mobile_entry",
        )

    investigation_static_dir = Path(__file__).resolve().parent / "static" / "investigation"
    if investigation_static_dir.is_dir():
        app.mount(
            "/investigation",
            StaticFiles(directory=str(investigation_static_dir), html=True),
            name="investigation_entry",
        )

    # Serve built dashboard static files for phone & laptop access on one port
    if serve_dist:
        dist_dir = Path(__file__).resolve().parents[1] / "dashboard" / "dist"
        if dist_dir.is_dir():
            app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="dashboard")

    return app


def get_app() -> FastAPI:
    return create_gateway_app()


app = create_gateway_app() if os.environ.get("MULETRACE_GATEWAY_SKIP_DEFAULT_APP") != "1" else None
