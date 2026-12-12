"""CLI entry point: python -m demo_gateway"""

from __future__ import annotations

import os
import sys

import uvicorn

from demo_gateway.app import create_gateway_app
from demo_gateway.config import (
    GatewayConfigError,
    load_gateway_settings,
    resolve_effective_pairing_mode,
    resolve_lan_origin,
)


def main() -> int:
    try:
        settings = load_gateway_settings()
    except GatewayConfigError as exc:
        print(f"[demo_gateway] Configuration error: {exc}", file=sys.stderr)
        return 1

    # Ensure gateway and app share the resolved operator token in-process
    os.environ.setdefault("MULETRACE_DEMO_OPERATOR_TOKEN", settings.operator_token)
    app = create_gateway_app(settings=settings)

    effective_mode = resolve_effective_pairing_mode(settings)
    entry_path = "" if settings.pair_entry_path == "/" else settings.pair_entry_path
    print(f"[demo_gateway] Core API target : {settings.core_api_url} (loopback)")
    print(f"[demo_gateway] Listening on    : http://{settings.host}:{settings.port} (mode={effective_mode})")
    print(f"[demo_gateway] Bank Dashboard  : http://127.0.0.1:{settings.port}{entry_path}/#/bank")
    print(f"[demo_gateway] Laptop Sim URL  : http://127.0.0.1:{settings.port}{entry_path}/#/pair")
    if effective_mode == "local_only":
        print("[demo_gateway] Notice          : LocalOnly mode; physical phone pairing requires PrivateLan mode.")
    else:
        try:
            lan_origin, is_https = resolve_lan_origin(settings.port)
        except GatewayConfigError as exc:
            lan_origin = f"UNCONFIGURED ({exc})"
            is_https = False
        print(f"[demo_gateway] Phone Pair URL  : {lan_origin}{entry_path}/#/pair")
        if not is_https:
            print("[demo_gateway] Notice          : Private-network HTTP demo mode only (no real credentials).")
    if settings.operator_token_ephemeral:
        print(
            "[demo_gateway] Warning         : MULETRACE_DEMO_OPERATOR_TOKEN is unset; "
            "using an ephemeral random token (set MULETRACE_DEMO_OPERATOR_TOKEN before starting to log in as operator)."
        )

    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
