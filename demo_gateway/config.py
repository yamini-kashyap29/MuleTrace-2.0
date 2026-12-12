"""Gateway configuration, allowlisted synthetic personas, and LAN URL resolution."""

from __future__ import annotations

import ipaddress
import os
import secrets
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

from api.env_loader import load_local_env

DEFAULT_CORE_API_URL = "http://127.0.0.1:8000"
DEFAULT_GATEWAY_HOST = "0.0.0.0"
DEFAULT_GATEWAY_PORT = 8001
DEFAULT_SESSION_TTL_SEC = 1800
DEFAULT_PAIR_CODE_TTL_SEC = 180
DEFAULT_MAX_BODY_BYTES = 16 * 1024
DEFAULT_RATE_LIMIT_RPM = 120
MIN_SESSION_TTL_SEC = 60
MAX_SESSION_TTL_SEC = 7200
MIN_PAIR_TTL_SEC = 30
MAX_PAIR_TTL_SEC = 600
DEFAULT_RULE_HIGH_VALUE_PAISE = 10_000_000      # ₹1,00,000.00
DEFAULT_RULE_VELOCITY_COUNT = 3                 # >= 3 distinct accepted payments
DEFAULT_RULE_VELOCITY_WINDOW_SEC = 60           # within 60 seconds
DEFAULT_RULE_CUMULATIVE_PAISE = 30_000_000      # ₹3,00,000.00
DEFAULT_RULE_CUMULATIVE_WINDOW_SEC = 300        # within 5 minutes

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1", "localhost"})

# Allowlisted synthetic personas & recipients.
# Includes both scripts/init_banks.py deterministic fixture accounts and
# dataset-backed accounts (with >=2 completed historical transactions for ML).
# Account IDs stay server-side; only safe public summaries are exposed to clients.
SYNTHETIC_PERSONAS: dict[str, dict[str, str]] = {
    "payer_hdfc_01": {
        "id": "payer_hdfc_01",
        "display_name": "Aarav Mehta · HDFC (Starter)",
        "bank": "HDFC",
        "account_id": "HDFC0000001",
        "kind": "personal",
    },
    "payer_pytm_01": {
        "id": "payer_pytm_01",
        "display_name": "Priya Nair · PYTM (Starter)",
        "bank": "PYTM",
        "account_id": "PYTM0000001",
        "kind": "personal",
    },
    "payer_hdfc_scored": {
        "id": "payer_hdfc_scored",
        "display_name": "Meera Kapoor · HDFC (Scored History)",
        "bank": "HDFC",
        "account_id": "HDFC0007545",
        "kind": "personal",
    },
    "payer_pytm_scored": {
        "id": "payer_pytm_scored",
        "display_name": "Kabir Joshi · PYTM (Scored History)",
        "bank": "PYTM",
        "account_id": "PYTM0001132",
        "kind": "personal",
    },
    "payer_sbin_review": {
        "id": "payer_sbin_review",
        "display_name": "Vikram Rao · SBIN (Scored Profile)",
        "bank": "SBIN",
        "account_id": "SBIN0001349",
        "kind": "personal",
    },
}

SYNTHETIC_RECIPIENTS: dict[str, dict[str, str]] = {
    "rcpt_pytm_01": {
        "id": "rcpt_pytm_01",
        "display_name": "Priya Nair · PYTM",
        "bank": "PYTM",
        "account_id": "PYTM0000001",
        "kind": "personal",
    },
    "rcpt_pytm_merchant": {
        "id": "rcpt_pytm_merchant",
        "display_name": "Kiran Fresh Mart · PYTM",
        "bank": "PYTM",
        "account_id": "PYTM0000002",
        "kind": "merchant",
    },
    "rcpt_icic_01": {
        "id": "rcpt_icic_01",
        "display_name": "Rohan Verma · ICIC",
        "bank": "ICIC",
        "account_id": "ICIC0000001",
        "kind": "personal",
    },
    "rcpt_sbin_01": {
        "id": "rcpt_sbin_01",
        "display_name": "Ananya Rao · SBIN",
        "bank": "SBIN",
        "account_id": "SBIN0000001",
        "kind": "personal",
    },
    "rcpt_icic_merchant": {
        "id": "rcpt_icic_merchant",
        "display_name": "Metro Electronics · ICIC",
        "bank": "ICIC",
        "account_id": "ICIC0000107",
        "kind": "merchant",
    },
}


class GatewayConfigError(RuntimeError):
    """Raised when gateway security or network configuration is invalid."""


def is_loopback_host(host: str | None) -> bool:
    """Return True if host is an explicit loopback address or hostname."""
    if not host:
        return False
    cleaned = host.strip().lower().strip("[]")
    if cleaned in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(cleaned).is_loopback
    except ValueError:
        return False


def detect_private_lan_ip() -> str | None:
    """Best-effort detection of the laptop's active private IPv4 address."""
    candidates: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            sock.connect(("10.255.255.255", 1))
            ip = sock.getsockname()[0]
            if ip:
                candidates.append(ip)
    except OSError:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and ip not in candidates:
                candidates.append(ip)
    except OSError:
        pass

    for ip in candidates:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if addr.version == 4 and addr.is_private and not addr.is_loopback and not addr.is_link_local:
            return ip
    return None


def resolve_lan_origin(port: int) -> tuple[str, bool]:
    """
    Resolve the non-loopback LAN/hotspot base URL encoded into pairing QR codes.

    Returns ``(origin_url, is_https)``. Raises ``GatewayConfigError`` if the
    configured URL targets loopback or if no private LAN IP can be determined.
    """
    configured = (
        os.environ.get("MULETRACE_LAN_ORIGIN")
        or os.environ.get("MULETRACE_DEMO_LAN_URL")
        or ""
    ).strip().rstrip("/")
    if configured:
        parsed = urlparse(configured)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
            raise GatewayConfigError(
                "MULETRACE_LAN_ORIGIN must be an explicit http:// or https:// URL."
            )
        if is_loopback_host(parsed.hostname):
            raise GatewayConfigError(
                "MULETRACE_LAN_ORIGIN must use the laptop's private LAN IP, not localhost/127.0.0.1."
            )
        origin = f"{parsed.scheme}://{parsed.netloc}"
        return origin, parsed.scheme == "https"

    lan_ip = detect_private_lan_ip()
    if not lan_ip:
        raise GatewayConfigError(
            "Unable to detect a private LAN IPv4 address. Set MULETRACE_LAN_ORIGIN (e.g. http://192.168.1.42:8001)."
        )
    return f"http://{lan_ip}:{port}", False


def validate_core_api_url(url: str) -> str:
    """Ensure the gateway only communicates with the local loopback core API."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname or not is_loopback_host(parsed.hostname):
        raise GatewayConfigError(
            "MULETRACE_CORE_API_URL must point to loopback (e.g. http://127.0.0.1:8000)."
        )
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def _bounded_int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    if not raw or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise GatewayConfigError(f"{name} must be an integer.") from exc
    if value < minimum or value > maximum:
        raise GatewayConfigError(f"{name} must be between {minimum} and {maximum}.")
    return value


def public_personas() -> list[dict[str, str]]:
    """Return customer/operator-safe persona summaries without raw account IDs."""
    return [
        {
            "id": p["id"],
            "display_name": p["display_name"],
            "bank": p["bank"],
            "kind": p["kind"],
        }
        for p in SYNTHETIC_PERSONAS.values()
    ]


def public_recipients() -> list[dict[str, str]]:
    """Return safe allowlisted recipient summaries without raw account IDs."""
    return [
        {
            "id": r["id"],
            "display_name": r["display_name"],
            "bank": r["bank"],
            "kind": r["kind"],
        }
        for r in SYNTHETIC_RECIPIENTS.values()
    ]


@dataclass(frozen=True)
class GatewaySettings:
    core_api_url: str
    host: str
    port: int
    operator_token: str
    operator_token_ephemeral: bool
    session_ttl_sec: int
    pair_code_ttl_sec: int
    max_body_bytes: int
    rate_limit_rpm: int
    pair_entry_path: str
    allowed_dev_origins: frozenset[str]
    pairing_mode: str = "auto"
    rule_high_value_paise: int = DEFAULT_RULE_HIGH_VALUE_PAISE
    rule_velocity_count: int = DEFAULT_RULE_VELOCITY_COUNT
    rule_velocity_window_sec: int = DEFAULT_RULE_VELOCITY_WINDOW_SEC
    rule_cumulative_amount_paise: int = DEFAULT_RULE_CUMULATIVE_PAISE
    rule_cumulative_window_sec: int = DEFAULT_RULE_CUMULATIVE_WINDOW_SEC


ALLOWED_PAIRING_MODES: frozenset[str] = frozenset({"auto", "local_only", "private_lan"})


def resolve_effective_pairing_mode(cfg: GatewaySettings) -> str:
    """Resolve effective pairing mode ('local_only' or 'private_lan')."""
    raw = (cfg.pairing_mode or "auto").strip().lower()
    if raw == "local_only":
        return "local_only"
    if raw == "private_lan":
        return "private_lan"
    has_explicit_lan = bool(
        (os.environ.get("MULETRACE_LAN_ORIGIN") or os.environ.get("MULETRACE_DEMO_LAN_URL") or "").strip()
    )
    if has_explicit_lan or not is_loopback_host(cfg.host):
        return "private_lan"
    return "local_only"


def resolve_session_pairing_urls(cfg: GatewaySettings, pairing_code: str) -> dict[str, Any]:
    """
    Build mode-accurate pairing URLs for the laptop simulator and physical phone QR.

    - In `local_only` mode (bound to 127.0.0.1): returns a reachable loopback simulator URL
      and leaves `lan_origin` / `lan_pairing_url` as None.
    - In `private_lan` mode (bound to 0.0.0.0 or explicit LAN origin): returns the LAN URL
      for phone QR scanning AND a loopback `local_pairing_url` for laptop simulator use.
    """
    entry_path = "" if cfg.pair_entry_path == "/" else cfg.pair_entry_path
    local_origin = f"http://127.0.0.1:{cfg.port}"
    local_pairing_url = f"{local_origin}{entry_path}/#/pair?code={pairing_code}"
    mode = resolve_effective_pairing_mode(cfg)

    if mode == "local_only":
        return {
            "gateway_mode": "local_only",
            "physical_phone_supported": False,
            "lan_origin": None,
            "lan_pairing_url": None,
            "local_pairing_url": local_pairing_url,
            "pairing_url": local_pairing_url,
            "qr_target_url": None,
            "is_https": False,
        }

    lan_origin, is_https = resolve_lan_origin(cfg.port)
    lan_pairing_url = f"{lan_origin}{entry_path}/#/pair?code={pairing_code}"
    return {
        "gateway_mode": "private_lan",
        "physical_phone_supported": True,
        "lan_origin": lan_origin,
        "lan_pairing_url": lan_pairing_url,
        "local_pairing_url": local_pairing_url,
        "pairing_url": lan_pairing_url,
        "qr_target_url": lan_pairing_url,
        "is_https": is_https,
    }


def load_gateway_settings() -> GatewaySettings:
    """Load gateway settings from environment (and local .env outside pytest)."""
    load_local_env()
    core_api_url = validate_core_api_url(
        os.environ.get("MULETRACE_CORE_API_URL", DEFAULT_CORE_API_URL)
    )
    host = os.environ.get("MULETRACE_GATEWAY_HOST", DEFAULT_GATEWAY_HOST).strip() or DEFAULT_GATEWAY_HOST
    port = _bounded_int_env("MULETRACE_GATEWAY_PORT", DEFAULT_GATEWAY_PORT, 1024, 65535)

    configured_op = os.environ.get("MULETRACE_DEMO_OPERATOR_TOKEN", "").strip()
    if configured_op:
        if len(configured_op) < 12:
            raise GatewayConfigError(
                "MULETRACE_DEMO_OPERATOR_TOKEN must be at least 12 characters."
            )
        operator_token = configured_op
        ephemeral = False
    else:
        operator_token = secrets.token_urlsafe(24)
        ephemeral = True

    session_ttl_sec = _bounded_int_env(
        "MULETRACE_DEMO_SESSION_TTL_SEC",
        DEFAULT_SESSION_TTL_SEC,
        MIN_SESSION_TTL_SEC,
        MAX_SESSION_TTL_SEC,
    )
    pair_code_ttl_sec = _bounded_int_env(
        "MULETRACE_DEMO_PAIR_CODE_TTL_SEC",
        DEFAULT_PAIR_CODE_TTL_SEC,
        MIN_PAIR_TTL_SEC,
        MAX_PAIR_TTL_SEC,
    )
    max_body_bytes = _bounded_int_env(
        "MULETRACE_DEMO_MAX_BODY_BYTES",
        DEFAULT_MAX_BODY_BYTES,
        1024,
        131072,
    )
    rate_limit_rpm = _bounded_int_env(
        "MULETRACE_DEMO_RATE_LIMIT_RPM",
        DEFAULT_RATE_LIMIT_RPM,
        10,
        2000,
    )

    pair_entry_path = os.environ.get("MULETRACE_PAIR_ENTRY_PATH", "/").strip() or "/"
    if not pair_entry_path.startswith("/"):
        pair_entry_path = f"/{pair_entry_path}"

    pairing_mode = os.environ.get("MULETRACE_PAIRING_MODE", "auto").strip().lower() or "auto"
    if pairing_mode not in ALLOWED_PAIRING_MODES:
        raise GatewayConfigError(
            "MULETRACE_PAIRING_MODE must be one of: auto, local_only, private_lan."
        )

    allowed_dev_origins = frozenset(
        {
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
        }
    )

    rule_high_value_paise = _bounded_int_env(
        "MULETRACE_RULE_HIGH_VALUE_PAISE",
        DEFAULT_RULE_HIGH_VALUE_PAISE,
        100,
        100_000_000,
    )
    rule_velocity_count = _bounded_int_env(
        "MULETRACE_RULE_VELOCITY_COUNT",
        DEFAULT_RULE_VELOCITY_COUNT,
        2,
        50,
    )
    rule_velocity_window_sec = _bounded_int_env(
        "MULETRACE_RULE_VELOCITY_WINDOW_SEC",
        DEFAULT_RULE_VELOCITY_WINDOW_SEC,
        5,
        3600,
    )
    rule_cumulative_amount_paise = _bounded_int_env(
        "MULETRACE_RULE_CUMULATIVE_PAISE",
        DEFAULT_RULE_CUMULATIVE_PAISE,
        100,
        500_000_000,
    )
    rule_cumulative_window_sec = _bounded_int_env(
        "MULETRACE_RULE_CUMULATIVE_WINDOW_SEC",
        DEFAULT_RULE_CUMULATIVE_WINDOW_SEC,
        10,
        3600,
    )

    return GatewaySettings(
        core_api_url=core_api_url,
        host=host,
        port=port,
        operator_token=operator_token,
        operator_token_ephemeral=ephemeral,
        session_ttl_sec=session_ttl_sec,
        pair_code_ttl_sec=pair_code_ttl_sec,
        max_body_bytes=max_body_bytes,
        rate_limit_rpm=rate_limit_rpm,
        pair_entry_path=pair_entry_path,
        allowed_dev_origins=allowed_dev_origins,
        pairing_mode=pairing_mode,
        rule_high_value_paise=rule_high_value_paise,
        rule_velocity_count=rule_velocity_count,
        rule_velocity_window_sec=rule_velocity_window_sec,
        rule_cumulative_amount_paise=rule_cumulative_amount_paise,
        rule_cumulative_window_sec=rule_cumulative_window_sec,
    )
