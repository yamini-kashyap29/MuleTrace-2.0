import React, { useState } from "react";
import StatusBadge from "./StatusBadge";
import { formatInrFromPaise } from "../utils/formatters";

export default function ScenarioControls({
  status,
  loading,
  mutating,
  runningToEnd,
  userRole = "OPERATOR",
  onNextStep,
  onRunToEnd,
  onPause,
  onReset,
  onRefresh,
}) {
  const [confirmingReset, setConfirmingReset] = useState(false);
  const isAuditor = String(userRole).toUpperCase() === "AUDITOR";
  const remaining = status?.remaining_events ?? 0;
  const total = status?.total_events ?? 0;
  const current = status?.current_step ?? 0;
  const processed = Array.isArray(status?.events_processed) ? status.events_processed : [];
  const latest = processed.length > 0 ? processed[processed.length - 1] : null;

  const progressPct = total > 0 ? Math.round((current / total) * 100) : 0;

  return (
    <div className="inv-card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
        <div>
          <strong>
            {status?.scenario_id || "Scenario"} — Step {current} of {total}
          </strong>
          <p className="inv-subtitle">
            {remaining} remaining {remaining === 1 ? "event" : "events"} ({progressPct}%)
          </p>
        </div>
        <button type="button" className="inv-btn" disabled={loading || mutating} onClick={onRefresh}>
          Refresh status
        </button>
      </div>

      <progress value={current} max={Math.max(total, 1)} style={{ width: "100%" }} aria-label="Scenario progress" />

      {latest ? (
        <div className="inv-card" style={{ background: "#f9fafb" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
            <span>
              <strong>{latest.src_bank || "—"}</strong> → <strong>{latest.dst_bank || "—"}</strong> ·{" "}
              {formatInrFromPaise(latest.amount_paise)}
            </span>
            <StatusBadge status={latest.status} />
          </div>
        </div>
      ) : (
        <p className="inv-subtitle">No processed events yet.</p>
      )}

      {isAuditor ? (
        <div className="inv-empty" role="status">
          Read-only auditor view: replay and reset controls are hidden.
        </div>
      ) : (
        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
          <button
            type="button"
            className="inv-btn"
            disabled={loading || mutating || runningToEnd || remaining <= 0}
            onClick={onNextStep}
          >
            Next step
          </button>

          {!runningToEnd ? (
            <button
              type="button"
              className="inv-btn"
              disabled={loading || mutating || remaining <= 0}
              onClick={onRunToEnd}
            >
              Run to end
            </button>
          ) : (
            <button type="button" className="inv-btn" onClick={onPause}>
              Pause
            </button>
          )}

          {!confirmingReset ? (
            <button
              type="button"
              className="inv-btn"
              disabled={loading || mutating || runningToEnd}
              onClick={() => setConfirmingReset(true)}
            >
              Reset scenario
            </button>
          ) : (
            <div style={{ display: "flex", gap: "0.375rem", alignItems: "center" }}>
              <span>Confirm reset?</span>
              <button
                type="button"
                className="inv-btn"
                disabled={mutating}
                onClick={async () => {
                  setConfirmingReset(false);
                  await onReset();
                }}
              >
                Confirm
              </button>
              <button type="button" className="inv-btn" onClick={() => setConfirmingReset(false)}>
                Cancel
              </button>
            </div>
          )}
        </div>
      )}

      <details className="inv-details">
        <summary>Technical scenario metadata</summary>
        <p>Generation: {status?.generation ?? "—"}</p>
        <p>Seed TXN ID: {status?.seed_txn_id || "—"}</p>
        <p>Risk Provenance: {status?.risk_provenance || "NONE"}</p>
        <p>Data Context: {status?.data_context || "SCENARIO_REPLAY"}</p>
      </details>
    </div>
  );
}
