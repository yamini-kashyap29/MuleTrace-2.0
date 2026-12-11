"""Bank-local XGBoost inference for transaction assessments."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from xgboost.core import XGBoostError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from api.db import (  # noqa: E402
    begin_immediate_with_retry,
    ensure_schema_migrations,
    get_bank_connection,
    get_hub_connection,
)
from mulenet import config, features  # noqa: E402
from mulenet.privacy import SUPPORTED_BANKS  # noqa: E402
from mulenet.xgb_model import BankXGBModel  # noqa: E402

MODEL_DIR_ENV = "MULETRACE_XGB_MODEL_DIR"
DEFAULT_MODEL_DIR = ROOT / "artifacts" / "xgb"
MIN_COMPLETED_HISTORY_TRANSACTIONS = 2
STATIC_FEATURES_REQUIRING_LOCAL_METADATA = frozenset(
    {"kyc_score", "account_age_days", "age_at_first_txn_days"}
)
COMPLETED_STATUS_SQL = """
    status IN ('HISTORICAL_SEED', 'SETTLED')
    AND (status = 'HISTORICAL_SEED' OR settled_ts IS NOT NULL)
    AND (settled_ts IS NULL OR settled_ts < ?)
"""


@dataclass(frozen=True)
class LocalFeatureSnapshot:
    feature_row: dict[str, float]
    missing_features: tuple[str, ...]
    feature_coverage: float
    history_count: int


def model_directory() -> Path:
    """Return the configured model directory without creating it."""
    return Path(os.environ.get(MODEL_DIR_ENV, DEFAULT_MODEL_DIR))


def _read_local_history(
    bank_id: str,
    account_token: str,
    prediction_cutoff: int,
    data_dir: str | Path | None,
) -> tuple[str | None, int | None, float | None, list[sqlite3.Row]]:
    if bank_id not in SUPPORTED_BANKS:
        raise ValueError(f"Unsupported bank_id '{bank_id}'.")
    if isinstance(prediction_cutoff, bool) or not isinstance(prediction_cutoff, int) or prediction_cutoff < 0:
        raise ValueError("prediction_cutoff must be a non-negative integer.")

    conn = get_bank_connection(bank_id, data_dir=data_dir)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(accounts)").fetchall()}
        select_cols = ["account_id"]
        if "opened_ts" in cols:
            select_cols.append("opened_ts")
        if "kyc_score" in cols:
            select_cols.append("kyc_score")
        account = conn.execute(
            f"SELECT {', '.join(select_cols)} FROM accounts WHERE account_token = ? AND bank_id = ?",
            (account_token, bank_id),
        ).fetchone()
        if account is None:
            return None, None, None, []

        account_id = str(account["account_id"])
        raw_opened = account["opened_ts"] if "opened_ts" in select_cols else None
        opened_ts = int(raw_opened) if raw_opened is not None else None
        raw_kyc = account["kyc_score"] if "kyc_score" in select_cols else None
        kyc_score = float(raw_kyc) if raw_kyc is not None else None
        rows = conn.execute(
            f"""
            SELECT txn_id, src_bank, dst_bank, src_account, dst_account,
                   amount_paise, channel, timestamp, status, settled_ts
            FROM transactions
            WHERE timestamp < ?
              AND {COMPLETED_STATUS_SQL}
              AND (src_account = ? OR dst_account = ?)
            ORDER BY timestamp, txn_id
            """,
            (prediction_cutoff, prediction_cutoff, account_id, account_id),
        ).fetchall()
        return account_id, opened_ts, kyc_score, rows
    finally:
        conn.close()


def build_local_feature_snapshot(
    bank_id: str,
    account_token: str,
    prediction_cutoff: int,
    feature_columns: list[str],
    *,
    data_dir: str | Path | None = None,
) -> LocalFeatureSnapshot | None:
    """Build the B1 feature row from completed, bank-local history only."""
    account_id, opened_ts, kyc_score, rows = _read_local_history(
        bank_id, account_token, prediction_cutoff, data_dir
    )
    if account_id is None:
        return None

    valid_opened = opened_ts if (opened_ts is not None and opened_ts <= prediction_cutoff) else None
    valid_kyc = kyc_score if (kyc_score is not None and np.isfinite(kyc_score)) else None
    missing_features: set[str] = set()
    if valid_kyc is None and "kyc_score" in feature_columns:
        missing_features.add("kyc_score")
    if valid_opened is None:
        missing_features |= set(feature_columns) & {"account_age_days", "age_at_first_txn_days"}
    if not rows:
        return LocalFeatureSnapshot(
            feature_row={},
            missing_features=tuple(sorted(missing_features | set(feature_columns))),
            feature_coverage=0.0,
            history_count=0,
        )

    transactions = pd.DataFrame(
        [
            {
                "src_account": str(row["src_account"]),
                "dst_account": str(row["dst_account"]),
                "ts": int(row["timestamp"]),
                "amount_inr": int(row["amount_paise"]) / 100.0,
                "channel": str(row["channel"]),
            }
            for row in rows
        ],
        columns=["src_account", "dst_account", "ts", "amount_inr", "channel"],
    )

    local_accounts: dict[str, dict[str, Any]] = {
        account_id: {
            "account_id": account_id,
            "bank": bank_id,
            "kind": None,
            "kyc_score": valid_kyc if valid_kyc is not None else np.nan,
            "opened_ts": valid_opened if valid_opened is not None else np.nan,
        }
    }
    for row in rows:
        for ref, peer_bank in (
            (str(row["src_account"]), str(row["src_bank"])),
            (str(row["dst_account"]), str(row["dst_bank"])),
        ):
            if ref not in local_accounts:
                local_accounts[ref] = {
                    "account_id": ref,
                    "bank": peer_bank,
                    "kind": None,
                    "kyc_score": np.nan,
                    "opened_ts": np.nan,
                }

    account_frame = pd.DataFrame(local_accounts.values())
    frame = features.build(transactions, account_frame, config.load())
    if account_id not in frame.index:
        return LocalFeatureSnapshot(
            feature_row={},
            missing_features=tuple(sorted(missing_features | set(feature_columns))),
            feature_coverage=0.0,
            history_count=len(rows),
        )

    row = frame.loc[account_id]
    missing = set(missing_features)
    feature_row: dict[str, float] = {}
    for column in feature_columns:
        if column not in row.index:
            if column.startswith("ch_"):
                feature_row[column] = 0.0
                continue
            missing.add(column)
            continue
        value = row[column]
        if pd.isna(value) or not np.isfinite(float(value)):
            missing.add(column)
            continue
        feature_row[column] = float(value)

    coverage = (
        (len(feature_columns) - len(missing)) / len(feature_columns)
        if feature_columns
        else 0.0
    )
    return LocalFeatureSnapshot(
        feature_row=feature_row,
        missing_features=tuple(sorted(missing)),
        feature_coverage=float(np.clip(coverage, 0.0, 1.0)),
        history_count=len(rows),
    )


def _unavailable_assessment(
    bank_id: str,
    account_token: str,
    reason: str,
    *,
    missing_features: list[str] | None = None,
    feature_coverage: float | None = None,
    history_count: int | None = None,
    propagated_score: float | None = None,
) -> dict[str, Any]:
    propagated_available = propagated_score is not None
    return {
        "available": False,
        "bank_id": bank_id,
        "account_token": account_token,
        "risk_score": None,
        "local_xgb": {"available": False, "score": None, "reason": reason},
        "graph": {"available": False, "score": None, "reason": "model_not_configured"},
        "propagated": {
            "available": propagated_available,
            "score": propagated_score,
            "reason": None if propagated_available else "not_supplied_by_trusted_context",
        },
        "evidence_sources": ["propagated"] if propagated_available else [],
        "missing_features": missing_features,
        "feature_coverage": feature_coverage,
        "assessment_incomplete": True,
        "approved_reason_codes": [],
        "history_count": history_count,
        "unavailable_reason": reason,
    }


def assess_account(
    bank_id: str,
    account_token: str,
    prediction_cutoff: int,
    *,
    data_dir: str | Path | None = None,
    propagated_score: float | None = None,
    include_shap: bool = False,
) -> dict[str, Any]:
    """Return explicit local, graph, and propagated evidence without side effects."""
    if propagated_score is not None and (
        isinstance(propagated_score, bool)
        or not isinstance(propagated_score, (int, float))
        or not np.isfinite(float(propagated_score))
        or not 0.0 <= float(propagated_score) <= 1.0
    ):
        return _unavailable_assessment(
            bank_id, account_token, "invalid_trusted_propagated_score"
        )
    propagated = float(propagated_score) if propagated_score is not None else None

    try:
        model = BankXGBModel.load(model_directory(), bank_id)
        if model.bank_id != bank_id:
            return _unavailable_assessment(
                bank_id, account_token, "model_bank_mismatch"
            )
    except FileNotFoundError:
        return _unavailable_assessment(
            bank_id, account_token, "model_unavailable", propagated_score=propagated
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        json.JSONDecodeError,
        XGBoostError,
    ):
        return _unavailable_assessment(
            bank_id, account_token, "model_load_failed", propagated_score=propagated
        )

    try:
        snapshot = build_local_feature_snapshot(
            bank_id,
            account_token,
            prediction_cutoff,
            model.feature_columns,
            data_dir=data_dir,
        )
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return _unavailable_assessment(
            bank_id, account_token, "feature_extraction_failed",
            propagated_score=propagated,
        )
    if snapshot is None:
        return _unavailable_assessment(
            bank_id, account_token, "account_not_found", propagated_score=propagated
        )

    if snapshot.history_count < MIN_COMPLETED_HISTORY_TRANSACTIONS:
        return _unavailable_assessment(
            bank_id,
            account_token,
            "insufficient_completed_history",
            missing_features=list(snapshot.missing_features),
            feature_coverage=snapshot.feature_coverage,
            history_count=snapshot.history_count,
            propagated_score=propagated,
        )

    try:
        local_score = float(model.predict_account(snapshot.feature_row)["score"])
    except (ValueError, TypeError, RuntimeError, XGBoostError):
        return _unavailable_assessment(
            bank_id,
            account_token,
            "inference_failed",
            missing_features=list(snapshot.missing_features),
            feature_coverage=snapshot.feature_coverage,
            history_count=snapshot.history_count,
            propagated_score=propagated,
        )

    reasons: list[dict[str, str]] = []
    explanation: dict[str, Any] | None = None
    shap_error: str | None = None
    try:
        explanation = model.explain_account_shap(snapshot.feature_row)
        reasons = model.approved_reason_codes(explanation)
    except (
        ImportError,
        KeyError,
        RuntimeError,
        TypeError,
        ValueError,
        AttributeError,
        XGBoostError,
    ):
        shap_error = "explanation_unavailable"

    evidence_sources = ["local_xgb"]
    if propagated is not None:
        evidence_sources.append("propagated")
    graph_available = False
    assessment_incomplete = bool(
        not graph_available or snapshot.missing_features or propagated is None or shap_error
    )
    result: dict[str, Any] = {
        "available": True,
        "bank_id": bank_id,
        "account_token": account_token,
        "risk_score": local_score,
        "risk_score_type": "uncalibrated_xgboost_predict_proba",
        "local_xgb": {
            "available": True,
            "score": local_score,
            "score_type": "uncalibrated_xgboost_predict_proba",
            "reason": None,
        },
        "graph": {
            "available": graph_available,
            "score": None,
            "reason": None if graph_available else "model_not_configured",
        },
        "propagated": {
            "available": propagated is not None,
            "score": propagated,
            "reason": None if propagated is not None else "not_supplied_by_trusted_context",
        },
        "evidence_sources": evidence_sources,
        "missing_features": list(snapshot.missing_features),
        "feature_coverage": snapshot.feature_coverage,
        "assessment_incomplete": assessment_incomplete,
        "approved_reason_codes": reasons,
        "history_count": snapshot.history_count,
        "prediction_cutoff": prediction_cutoff,
        "model_provenance": {
            "model_name": "per-bank-xgboost",
            "model_version": f"bank-{bank_id}-v1",
            "evidence_source": "local_xgb",
        },
    }
    result["shap_available"] = explanation is not None
    if shap_error:
        result["shap_unavailable_reason"] = shap_error
    if include_shap:
        result["shap"] = explanation
    return result


class ModelRiskAdapter:
    """RiskPredictorPort implementation backed by per-bank XGBoost models."""

    def predict_risk(
        self, bank_id: str, account_token: str, context: dict[str, Any]
    ) -> dict[str, Any]:
        cutoff = context.get("prediction_cutoff")
        if isinstance(cutoff, bool) or not isinstance(cutoff, int):
            return _unavailable_assessment(
                bank_id, account_token, "prediction_cutoff_unavailable"
            )
        return assess_account(
            bank_id,
            account_token,
            cutoff,
            data_dir=context.get("data_dir"),
            propagated_score=context.get("propagated_risk_score"),
        )


def _amount_band(amount_paise: int) -> str:
    if amount_paise >= 10_000_000:
        return ">=100k_inr"
    if amount_paise >= 1_000_000:
        return "10k_to_100k_inr"
    return "<10k_inr"


def _velocity_band(score: float) -> str:
    if score >= 0.75:
        return "HIGH"
    if score >= 0.40:
        return "MEDIUM"
    return "LOW"


def persist_risk_signal(
    assessment: dict[str, Any],
    *,
    bank_id: str,
    account_token: str,
    token_version: str = "v1",
    prediction_cutoff: int,
    txn_id: str,
    amount_paise: int,
    data_context: str = "PRIMARY_SYNTHETIC",
    data_dir: str | Path | None = None,
) -> str | None:
    """Persist one privacy-reduced Track B risk signal idempotently into hub.db."""
    if not assessment.get("available") or assessment.get("risk_score") is None:
        return None
    if bank_id not in SUPPORTED_BANKS or not str(account_token).startswith("tok_"):
        return None

    score = float(assessment["risk_score"])
    if not np.isfinite(score) or not 0.0 <= score <= 1.0:
        return None

    safe_txn = "".join(c if c.isalnum() or c in "_.:-" else "_" for c in str(txn_id))[:150]
    signal_id = f"sig_{safe_txn}"
    provenance = assessment.get("model_provenance") or {}
    model_name = str(provenance.get("model_name") or "per-bank-xgboost")
    model_version = str(provenance.get("model_version") or f"bank-{bank_id}-v1")
    incomplete = bool(assessment.get("assessment_incomplete", True))
    evidence_source = "local_xgb_partial" if incomplete else str(provenance.get("evidence_source") or "local_xgb")
    evidence_completeness = "PARTIAL" if incomplete else "COMPLETE"
    history_count = assessment.get("history_count")
    history_completeness = (
        "COMPLETE"
        if isinstance(history_count, int) and history_count >= MIN_COMPLETED_HISTORY_TRANSACTIONS
        else "PARTIAL"
    )
    reason_codes = [
        item["code"]
        for item in assessment.get("approved_reason_codes", [])
        if isinstance(item, dict) and isinstance(item.get("code"), str)
    ]

    conn = get_hub_connection(data_dir=data_dir)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(risk_signals)").fetchall()}
        if "data_context" not in cols:
            ensure_schema_migrations(conn, "hub")
        begin_immediate_with_retry(conn)
        conn.execute(
            """
            INSERT INTO risk_signals (
                signal_id, account_token, token_version, bank_id, ts_bucket,
                risk_score, velocity_band, typology_flags_json, amount_band_paise,
                txn_id, model_name, model_version, evidence_source,
                evidence_completeness, history_completeness, prediction_cutoff, data_context
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(signal_id) DO NOTHING
            """,
            (
                signal_id,
                account_token,
                token_version,
                bank_id,
                int(prediction_cutoff),
                score,
                _velocity_band(score),
                json.dumps(reason_codes, separators=(",", ":")),
                _amount_band(int(amount_paise)),
                safe_txn,
                model_name,
                model_version,
                evidence_source,
                evidence_completeness,
                history_completeness,
                int(prediction_cutoff),
                str(data_context),
            ),
        )
        conn.execute("COMMIT")
        return signal_id
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


class ModelAndHubRiskProvider:
    """Trusted server-side provider connecting Track B XGBoost & hub signals to Track C."""

    def predict_risk(
        self, bank_id: str, account_token: str, context: dict[str, Any]
    ) -> dict[str, Any]:
        data_context = str(context.get("data_context") or "PRIMARY_SYNTHETIC")
        if data_context == "SCENARIO_REPLAY":
            return {}

        as_of_ts = context.get("as_of_ts")
        if isinstance(as_of_ts, bool) or not isinstance(as_of_ts, int) or as_of_ts < 0:
            return {}

        data_dir = context.get("data_dir")
        # 1. Check persisted privacy-reduced risk signal at or before investigation cutoff
        conn = get_hub_connection(data_dir=data_dir)
        try:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(risk_signals)").fetchall()}
            has_ext = "model_name" in cols
            select_ext = (
                ", model_name, model_version, evidence_source, evidence_completeness"
                if has_ext
                else ""
            )
            row = conn.execute(
                f"""
                SELECT signal_id, account_token, bank_id, ts_bucket, risk_score,
                       typology_flags_json{select_ext}
                FROM risk_signals
                WHERE account_token = ? AND bank_id = ? AND ts_bucket <= ?
                ORDER BY ts_bucket DESC, signal_id DESC
                LIMIT 1
                """,
                (account_token, bank_id, as_of_ts),
            ).fetchone()
        finally:
            conn.close()

        if row is not None:
            raw_flags = row["typology_flags_json"]
            try:
                parsed_flags = json.loads(raw_flags) if raw_flags else []
            except json.JSONDecodeError:
                parsed_flags = []
            completeness = (
                row["evidence_completeness"]
                if has_ext and row["evidence_completeness"] in ("COMPLETE", "PARTIAL", "UNKNOWN")
                else "PARTIAL"
            )
            model_name = row["model_name"] if has_ext and row["model_name"] else "per-bank-xgboost"
            model_version = row["model_version"] if has_ext and row["model_version"] else f"bank-{bank_id}-v1"
            return {
                "account_token": account_token,
                "bank_id": bank_id,
                "combined_risk": float(row["risk_score"]),
                "local_model_risk": float(row["risk_score"]),
                "propagated_risk": None,
                "approved_reason_codes": [str(c) for c in parsed_flags if isinstance(c, str)],
                "evidence_completeness": completeness,
                "local_only_incomplete": completeness != "COMPLETE",
                "model_provenance": {
                    "model_name": str(model_name),
                    "model_version": str(model_version),
                },
                "observation_ts": int(row["ts_bucket"]),
                "propagation_included": False,
            }

        # 2. Fall back to live cutoff-bounded local XGBoost inference (strictly ts < as_of_ts)
        live = assess_account(bank_id, account_token, as_of_ts, data_dir=data_dir)
        if not live.get("available") or live.get("risk_score") is None:
            return {}
        incomplete = bool(live.get("assessment_incomplete", True))
        return {
            "account_token": account_token,
            "bank_id": bank_id,
            "combined_risk": float(live["risk_score"]),
            "local_model_risk": float(live["risk_score"]),
            "propagated_risk": None,
            "approved_reason_codes": [
                item["code"]
                for item in live.get("approved_reason_codes", [])
                if isinstance(item, dict) and isinstance(item.get("code"), str)
            ],
            "evidence_completeness": "PARTIAL" if incomplete else "COMPLETE",
            "local_only_incomplete": incomplete,
            "model_provenance": {
                "model_name": "per-bank-xgboost",
                "model_version": f"bank-{bank_id}-v1",
            },
            "observation_ts": as_of_ts,
            "propagation_included": False,
        }
