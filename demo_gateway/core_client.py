"""Allowlisted HTTP client for communicating with the local MuleTrace core API."""

from __future__ import annotations

import json
import os
from typing import Any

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
        retryable = status >= 500 or status == 429 or status in (408, 409)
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
        for marker in ("Bearer ", "analyst_", "auditor_", "MULETRACE_"):
            if marker in msg:
                msg = "Core banking authorization or configuration error."
                break
        return CoreApiError(code, status, msg, retryable=retryable)

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        timeout_msg: str = "Core banking request timed out.",
    ) -> dict[str, Any]:
        try:
            with self._client() as client:
                resp = client.request(method, path, json=json_body, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise CoreApiError("CORE_TIMEOUT", 504, timeout_msg, retryable=True) from exc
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

    def _get(
        self,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._request("GET", path, headers=headers, params=params)

    def _post(
        self,
        path: str,
        *,
        json_body: dict[str, Any],
        headers: dict[str, str] | None = None,
        timeout_msg: str = "Core banking request timed out.",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            path,
            json_body=json_body,
            headers=headers,
            timeout_msg=timeout_msg,
        )

    # ------------------------------------------------------------------
    # Primary Banking & Analytics Allowlisted Operations
    # ------------------------------------------------------------------

    def health(self) -> dict[str, Any]:
        """Query core /health endpoint."""
        return self._get("/health")

    def overview(self) -> dict[str, Any]:
        """Query core /overview endpoint."""
        return self._get("/overview")

    def benchmarks(self) -> dict[str, Any]:
        """Query core /benchmarks endpoint."""
        return self._get("/benchmarks")

    def rings(self) -> list[dict[str, Any]]:
        """Query core /rings endpoint for historical NetworkX Louvain ring summaries."""
        return self._get("/rings")

    def ring_detail(self, cluster_id: int) -> dict[str, Any]:
        """Query core /rings/{cluster} endpoint for one historical ring cluster."""
        return self._get(f"/rings/{int(cluster_id)}")

    def account_network(self, account_id: str, *, hops: int = 2, cap: int = 80) -> dict[str, Any]:
        """Query core /accounts/{account_id}/network ego subgraph."""
        return self._get(f"/accounts/{account_id}/network", params={"hops": hops, "cap": cap})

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

    def ingest_transaction(self, signed_payload: dict[str, Any]) -> dict[str, Any]:
        """Forward a server-signed transaction payload to core POST /transactions/ingest."""
        return self._post(
            "/transactions/ingest",
            json_body=signed_payload,
            timeout_msg="Core banking ingestion timed out; reconcile using same operation_id.",
        )

    # ------------------------------------------------------------------
    # Investigation Allowlisted Operations (Issue #3)
    # ------------------------------------------------------------------

    def get_scenario_status(self, scenario_id: str) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(f"/replay/scenarios/{scenario_id}", headers={"Authorization": bearer})

    def step_scenario(self, scenario_id: str, body: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/replay/scenarios/{scenario_id}/start",
            json_body=body,
            headers={"Authorization": bearer},
            timeout_msg="Scenario step timed out; status may have updated, refresh before retrying.",
        )

    def reset_scenario(self, scenario_id: str, body: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/replay/scenarios/{scenario_id}/reset",
            json_body=body,
            headers={"Authorization": bearer},
        )

    def get_trace(self, account_token: str, query: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            f"/trace/{account_token}",
            headers={"Authorization": bearer},
            params=query,
        )

    def evaluate_intervention(self, account_token: str, body: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/interventions/{account_token}/evaluate",
            json_body=body,
            headers={"Authorization": bearer},
        )

    def get_case(self, case_id: str, query: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            f"/interventions/cases/{case_id}",
            headers={"Authorization": bearer},
            params=query,
        )

    def decide_case(self, case_id: str, body: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/interventions/{case_id}/decision",
            json_body=body,
            headers={"Authorization": bearer},
        )

    def hold_transaction(self, txn_id: str, body: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/transactions/{txn_id}/hold",
            json_body=body,
            headers={"Authorization": bearer},
        )

    def release_transaction(self, txn_id: str, body: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=True)
        return self._post(
            f"/transactions/{txn_id}/release",
            json_body=body,
            headers={"Authorization": bearer},
        )

    def get_audit(self, query: dict[str, Any]) -> dict[str, Any]:
        bearer = _resolve_server_analyst_bearer(require_analyst_role=False)
        return self._get(
            "/audit",
            headers={"Authorization": bearer},
            params=query,
        )
