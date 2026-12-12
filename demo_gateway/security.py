"""Security enforcement for the MuleTrace demo gateway."""

from __future__ import annotations

import hmac
import ipaddress
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from urllib.parse import urlparse

from fastapi import Request

from demo_gateway.config import GatewaySettings, is_loopback_host
from demo_gateway.session_store import DemoSessionStore

OPERATOR_COOKIE_NAME = "mt_demo_operator"
CUSTOMER_COOKIE_NAME = "mt_demo_customer"
CSRF_HEADER_NAME = "x-requested-with"
CSRF_HEADER_VALUE = "muletracedemo"

_FORWARDING_HEADERS = ("x-forwarded-for", "x-real-ip", "forwarded", "x-forwarded-host")


class GatewaySecurityError(Exception):
    """Sanitized security/authorization rejection."""

    def __init__(
        self,
        code: str,
        status_code: int,
        message: str,
        *,
        retryable: bool = False,
        retry_after_sec: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message
        self.retryable = retryable
        self.retry_after_sec = retry_after_sec


@dataclass(frozen=True)
class ActorContext:
    role: str  # "operator" | "customer"
    session_id: str | None
    persona_id: str | None
    auth_via_cookie: bool


def _forwarding_headers_contain_non_loopback(request: Request) -> bool:
    """
    Never trust forwarding headers to grant loopback access; additionally reject
    forwarded requests that carry a non-loopback client address.
    """
    xff = request.headers.get("x-forwarded-for")
    if xff:
        for part in xff.split(","):
            hop = part.strip()
            if hop and not is_loopback_host(hop):
                return True

    x_real = request.headers.get("x-real-ip")
    if x_real and not is_loopback_host(x_real.strip()):
        return True

    forwarded = request.headers.get("forwarded")
    if forwarded:
        for segment in forwarded.split(","):
            for param in segment.split(";"):
                k, _, v = param.strip().partition("=")
                if k.lower() == "for" and v:
                    cleaned = v.strip().strip('"').strip("[]")
                    # Strip optional :port on IPv4
                    if cleaned.count(":") == 1 and "." in cleaned:
                        cleaned = cleaned.split(":", 1)[0]
                    if not is_loopback_host(cleaned):
                        return True
    return False


def is_loopback_request(request: Request) -> bool:
    """
    Determine whether the direct TCP peer is loopback.

    Explicitly ignores client-supplied forwarding headers when granting access,
    and rejects if forwarding headers report a non-loopback origin.
    """
    client = request.client
    if client is None or not client.host:
        return False
    if not is_loopback_host(client.host):
        return False
    if _forwarding_headers_contain_non_loopback(request):
        return False
    return True


def _extract_bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if not auth:
        return None
    scheme, _, token = auth.strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def validate_mutation_origin_and_csrf(
    request: Request,
    settings: GatewaySettings,
    *,
    auth_via_cookie: bool,
    require_csrf_for_cookie: bool = True,
) -> None:
    """Validate same-origin headers and CSRF token on state-changing requests."""
    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site == "cross-site":
        raise GatewaySecurityError(
            "ERR_ORIGIN_FORBIDDEN",
            403,
            "Cross-site mutation requests are forbidden.",
        )

    origin = (request.headers.get("origin") or "").strip()
    if origin:
        parsed = urlparse(origin)
        origin_norm = f"{parsed.scheme}://{parsed.netloc}".lower()
        host_header = (request.headers.get("host") or "").strip().lower()
        same_host_origins = {
            f"http://{host_header}",
            f"https://{host_header}",
        } if host_header else set()
        allowed = set(settings.allowed_dev_origins) | same_host_origins
        if origin_norm not in allowed:
            # Also permit configured LAN origin if it matches parsed origin
            # (computed dynamically when set so LAN phone requests work same-origin).
            raise GatewaySecurityError(
                "ERR_ORIGIN_FORBIDDEN",
                403,
                "Request origin is not permitted for gateway mutations.",
            )

    if auth_via_cookie and require_csrf_for_cookie:
        csrf_hdr = (request.headers.get(CSRF_HEADER_NAME) or "").strip().lower()
        if csrf_hdr != CSRF_HEADER_VALUE and not origin:
            raise GatewaySecurityError(
                "ERR_CSRF_REQUIRED",
                403,
                "Missing required anti-CSRF request header.",
            )


def verify_operator_token(presented: str | None, expected: str) -> bool:
    if not presented or not isinstance(presented, str):
        return False
    return hmac.compare_digest(presented.strip().encode("utf-8"), expected.encode("utf-8"))


def authenticate_operator(request: Request, settings: GatewaySettings) -> ActorContext:
    """Require both direct loopback peer and a valid server-side operator credential."""
    if not is_loopback_request(request):
        raise GatewaySecurityError(
            "ERR_LOOPBACK_REQUIRED",
            403,
            "Operator routes are restricted to the local loopback interface.",
        )

    header_token = request.headers.get("x-demo-operator-token") or _extract_bearer(request)
    cookie_token = request.cookies.get(OPERATOR_COOKIE_NAME)

    if header_token and verify_operator_token(header_token, settings.operator_token):
        return ActorContext(role="operator", session_id=None, persona_id=None, auth_via_cookie=False)
    if cookie_token and verify_operator_token(cookie_token, settings.operator_token):
        return ActorContext(role="operator", session_id=None, persona_id=None, auth_via_cookie=True)

    raise GatewaySecurityError(
        "ERR_OPERATOR_UNAUTHORIZED",
        401,
        "Valid demo operator authorization is required on loopback.",
    )


def authenticate_scoped_actor(
    request: Request,
    settings: GatewaySettings,
    store: DemoSessionStore,
    *,
    requested_session_id: str | None = None,
) -> ActorContext:
    """
    Authenticate either an authorized loopback operator or an active customer session.

    Non-loopback clients (such as a phone on LAN) can never assume the operator role.
    Customers are strictly isolated to their own session_id.
    """
    loopback = is_loopback_request(request)
    actor_hint = (request.headers.get("x-demo-actor") or "").strip().lower()

    cust_header = request.headers.get("x-demo-session-token")
    cust_cookie = request.cookies.get(CUSTOMER_COOKIE_NAME)
    bearer = _extract_bearer(request)

    op_header = request.headers.get("x-demo-operator-token")
    op_cookie = request.cookies.get(OPERATOR_COOKIE_NAME)

    # Disambiguate when loopback client tests both roles in the same browser
    try_operator_first = loopback and actor_hint != "customer" and (
        bool(op_header)
        or (bearer and verify_operator_token(bearer, settings.operator_token))
        or (bool(op_cookie) and not cust_header)
    )

    if try_operator_first:
        try:
            return authenticate_operator(request, settings)
        except GatewaySecurityError:
            if actor_hint == "operator":
                raise

    # Customer authentication (allowed on LAN or loopback)
    presented_customer = cust_header or (
        bearer if bearer and not (loopback and verify_operator_token(bearer, settings.operator_token)) else None
    ) or cust_cookie

    if not presented_customer:
        if not loopback and (op_header or op_cookie):
            raise GatewaySecurityError(
                "ERR_LOOPBACK_REQUIRED",
                403,
                "Operator credentials are not accepted from non-loopback clients.",
            )
        raise GatewaySecurityError(
            "ERR_UNAUTHENTICATED",
            401,
            "Active paired session or operator authorization required.",
        )

    grant = store.authenticate_customer_token(presented_customer)
    if requested_session_id and requested_session_id != grant.session_id:
        raise GatewaySecurityError(
            "ERR_CROSS_SESSION_FORBIDDEN",
            403,
            "Access to another session is forbidden.",
        )

    return ActorContext(
        role="customer",
        session_id=grant.session_id,
        persona_id=grant.persona_id,
        auth_via_cookie=(cust_header is None and bearer is None and cust_cookie is not None),
    )


class SlidingWindowRateLimiter:
    """Bounded in-memory per-client sliding-window rate limiter with Retry-After."""

    def __init__(self, max_requests_per_minute: int = 120) -> None:
        self._limit = max_requests_per_minute
        self._window_sec = 60.0
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, *, limit_override: int | None = None) -> None:
        limit = limit_override if limit_override is not None else self._limit
        now = time.monotonic()
        cutoff = now - self._window_sec
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, int((oldest + self._window_sec) - now) + 1)
                raise GatewaySecurityError(
                    "ERR_RATE_LIMITED",
                    429,
                    "Too many requests; please wait a moment and retry.",
                    retryable=True,
                    retry_after_sec=retry_after,
                )
            bucket.append(now)


def normalize_ip_for_bucket(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return host[:64]
