"""Allowlisted HTTP client for communicating with the local MuleTrace core API."""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import quote

import httpx

CORE_ANALYST_KEYS_ENV = "MULETRACE_ANALYST_KEYS"


class CoreApiError(RuntimeError):
    """Sanitized upstream error when contacting the local core banking API."""

    def __init__(self, code: str, status_code: int, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message
        self.retryable = retryable


def _resolve_server_analyst_bearer(*, require_analyst_role: bool = False) -> str:
    """
    Resolve a server-side Bearer token from MULETRACE_ANALYST_KEYS without
    importing ledger/DB modules or exposing secrets.
    """
    raw = os.environ.get(CORE_ANALYST_KEYS_ENV, "").strip()
    if not raw:
        raise CoreApiError(
            "ERR_CORE_AUTH_UNCONFIGURED",
            503,
            "Server analyst credentials are not configured.",
            retryable=False,
        )
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CoreApiError(
            "ERR_CORE_AUTH_UNCONFIGURED",
            503,
            "Server analyst credential configuration is invalid.",
            retryable=False,
        ) from exc

    if not isinstance(parsed, dict) or not parsed:
        raise CoreApiError(
            "ERR_CORE_AUTH_UNCONFIGURED",
            503,
            "Server analyst credentials are empty.",
            retryable=False,
        )

    preferred_id = os.environ.get("MULETRACE_DEMO_ANALYST_ID", "").strip()
    allowed_roles = ("ANALYST", "ADMIN") if require_analyst_role else ("ANALYST", "ADMIN", "AUDITOR")

    candidates: list[tuple[str, str, str]] = []
    for aid, info in parsed.items():
        if not isinstance(info, dict):
            continue
        role = str(info.get("role") or "")
        secret = str(info.get("secret") or "")
        if role in allowed_roles and secret:
            candidates.append((aid, role, secret))

    if not candidates:
        raise CoreApiError(
            "ERR_CORE_AUTH_UNCONFIGURED",
            503,
            "No authorized analyst credential is configured on the gateway.",
            retryable=False,
        )

    if preferred_id:
        for aid, _, secret in candidates:
            if aid == preferred_id:
                return f"Bearer {aid}:{secret}"

    aid, _, secret = candidates[0]
    return f"Bearer {aid}:{secret}"


class CoreApiClient:
    """
    Reusable HTTP client locked to loopback core API URL.

    Exposes only explicit allowlisted operations; never forwards arbitrary paths
    or arbitrary client-supplied headers.
    """

    def __init__(self, base_url: str, *, timeout_sec: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = timeout_sec

    def _client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, timeout=self.timeout_sec)

    @staticmethod
    def _sanitize_error(response: httpx.Response) -> CoreApiError:
        status = response.status_code
        retryable = status >= 500 or status == 429
        try:
            payload = response.json()
        except ValueError:
            return CoreApiError(
                f"CORE_HTTP_{status}",
                status,
                "Core banking service returned an error.",
                retryable=retryable,
            )

        detail = payload.get("detail") if isinstance(payload, dict) else None
        if isinstance(detail, dict):
            code = str(detail.get("error") or f"CORE_HTTP_{status}")
            msg = str(detail.get("detail") or "Core banking request rejected.")
        elif isinstance(detail, str):
            code = f"CORE_HTTP_{status}"
            msg = detail
        else:
            code = f"CORE_HTTP_{status}"
            msg = "Core banking request rejected."
        return CoreApiError(code, status, msg, retryable=retryable)

    def _get(self, path: str, *, headers: dict[str, str] | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            with self._client() as client:
                resp = client.get(path, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise CoreApiError(
                "CORE_TIMEOUT",
                504,
                "Core banking request timed out.",
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise CoreApiError(
                "CORE_UNAVAILABLE",
                503,
                "Core banking backend is unreachable on loopback.",
                retryable=True,
            ) from exc

        if resp.status_code >= 400:
            raise self._sanitize_error(resp)
        return resp.json()

    def _post(
        self,
        path: str,
        *,
        body: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            with self._client() as client:
                resp = client.post(path, headers=headers, json=body)
        except httpx.TimeoutException as exc:
            raise CoreApiError(
                "CORE_TIMEOUT",
                504,
                "Core banking request timed out.",
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise CoreApiError(
                "CORE_UNAVAILABLE",
                503,
                "Core banking backend is unreachable on loopback.",
                retryable=True,
            ) from exc

        if resp.status_code >= 400:
            raise self._sanitize_error(resp)
        return resp.json()

    def health(self) -> dict[str, Any]:
        """Query core /health endpoint."""
        return self._get("/health")

    def overview(self) -> dict[str, Any]:
        """Query core /overview endpoint."""
        return self._get("/overview")

    def benchmarks(self) -> dict[str, Any]:
        """Query core /benchmarks endpoint."""
        return self._get("/benchmarks")

    def bank_status(self, bank_code: str) -> dict[str, Any]:
        """Query protected core /banks/{bank_code}/status using server-side analyst credentials."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(f"/banks/{bank_code}/status", headers={"Authorization": bearer})

    def explain_account(self, account_token: str, bank_id: str) -> dict[str, Any]:
        """Query protected core /accounts/{account_token}/explain using server-side analyst credentials."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            f"/accounts/{account_token}/explain",
            headers={"Authorization": bearer},
            params={"bank_id": bank_id},
        )

    def scenario_status(self, scenario_id: str) -> dict[str, Any]:
        """Read an allowlisted scenario replay status using server-side analyst credentials."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            f"/replay/scenarios/{quote(scenario_id, safe='')}",
            headers={"Authorization": bearer},
        )

    def step_scenario(self, scenario_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Advance one allowlisted scenario step as an analyst."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/replay/scenarios/{quote(scenario_id, safe='')}/start",
            body=body,
            headers={"Authorization": bearer},
        )

    def reset_scenario(self, scenario_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Reset one allowlisted scenario generation as an analyst."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/replay/scenarios/{quote(scenario_id, safe='')}/reset",
            body=body,
            headers={"Authorization": bearer},
        )

    def trace_account(self, account_token: str, params: dict[str, Any]) -> dict[str, Any]:
        """Read a scenario-scoped account trace using server-side analyst credentials."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            f"/trace/{quote(account_token, safe='')}",
            headers={"Authorization": bearer},
            params=params,
        )

    def evaluate_intervention(self, account_token: str, body: dict[str, Any]) -> dict[str, Any]:
        """Evaluate a scenario-scoped intervention recommendation as an analyst."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/interventions/{quote(account_token, safe='')}/evaluate",
            body=body,
            headers={"Authorization": bearer},
        )

    def get_intervention_case(self, case_id: str, params: dict[str, Any]) -> dict[str, Any]:
        """Read an allowlisted intervention case using server-side analyst credentials."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            f"/interventions/cases/{quote(case_id, safe='')}",
            headers={"Authorization": bearer},
            params=params,
        )

    def decide_intervention(self, case_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Record a case decision as an analyst."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/interventions/{quote(case_id, safe='')}/decision",
            body=body,
            headers={"Authorization": bearer},
        )

    def hold_transaction(self, txn_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Place an authorized, case-bound synthetic hold as an analyst."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/transactions/{quote(txn_id, safe='')}/hold",
            body=body,
            headers={"Authorization": bearer},
        )

    def release_transaction(self, txn_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Release an authorized, case-bound synthetic hold as an analyst."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/transactions/{quote(txn_id, safe='')}/release",
            body=body,
            headers={"Authorization": bearer},
        )

    def audit_logs(self, params: dict[str, Any]) -> dict[str, Any]:
        """Read filtered tamper-evident audit logs with server-side analyst credentials."""
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            "/audit",
            headers={"Authorization": bearer},
            params=params,
        )

    def ingest_transaction(self, signed_payload: dict[str, Any]) -> dict[str, Any]:
        """Forward a server-signed transaction payload to core POST /transactions/ingest."""
        try:
            with self._client() as client:
                resp = client.post("/transactions/ingest", json=signed_payload)
        except httpx.TimeoutException as exc:
            raise CoreApiError(
                "CORE_TIMEOUT",
                504,
                "Core banking ingestion timed out; reconcile using same operation_id.",
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise CoreApiError(
                "CORE_UNAVAILABLE",
                503,
                "Core banking backend is unreachable on loopback.",
                retryable=True,
            ) from exc

        if resp.status_code >= 400:
            raise self._sanitize_error(resp)
        return resp.json()
