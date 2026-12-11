import React from "react";
import { formatInrFromPaise } from "../utils/formatters";
import { computeConservationSummary } from "../utils/traceHelpers";
import EmptyState from "./EmptyState";

export { computeConservationSummary };

export default function ConservationPanel({ traceData, unavailableReason }) {
  if (unavailableReason) {
    return <EmptyState title="Trace unavailable" description={unavailableReason} />;
  }
  const trace = traceData?.trace;
  const summary = computeConservationSummary(trace);
  if (!summary) {
    return (
      <EmptyState
        title="No conservation data"
        description="Run a scenario step after seed settlement to inspect fund location."
      />
    );
  }

  const totalForBar =
    typeof summary.seed === "number" && summary.seed > 0 ? summary.seed : 0;
  const pct = (val) =>
    totalForBar > 0 && typeof val === "number" ? Math.max(0, (val / totalForBar) * 100) : 0;

  return (
    <div className="inv-card" style={{ display: "flex", flexDirection: "column", gap: "0.875rem" }}>
      <div className="inv-section-header">
        <div>
          <h2 className="inv-section-title">Fund Location &amp; Conservation</h2>
          <p className="inv-subtitle">
            Every rupee from the seed transfer is accounted for without double-counting held funds.
          </p>
        </div>
        <span className="inv-badge inv-badge--neutral">
          History: {traceData?.history_status || "UNKNOWN"}
        </span>
      </div>

      <div className="inv-kpi-grid">
        <div className="inv-kpi-card">
          <span className="inv-kpi-label">Original Seed</span>
          <span className="inv-kpi-value">{formatInrFromPaise(summary.seed)}</span>
          <span className="inv-kpi-sub">Initial settled inflow</span>
        </div>
        <div className="inv-kpi-card inv-kpi-card--retained">
          <span className="inv-kpi-label">Retained in Accounts</span>
          <span className="inv-kpi-value">{formatInrFromPaise(summary.retained)}</span>
          <span className="inv-kpi-sub">Remaining inside traced banks</span>
        </div>
        <div className="inv-kpi-card inv-kpi-card--reserved">
          <span className="inv-kpi-label">Reserved at Sender</span>
          <span className="inv-kpi-value">{formatInrFromPaise(summary.reserved)}</span>
          <span className="inv-kpi-sub">Held (not recovered; ₹0 dest credit)</span>
        </div>
        <div className="inv-kpi-card inv-kpi-card--exited">
          <span className="inv-kpi-label">Exited Trace Boundary</span>
          <span className="inv-kpi-value">{formatInrFromPaise(summary.exited)}</span>
          <span className="inv-kpi-sub">Outside analytical boundary</span>
        </div>
      </div>

      {totalForBar > 0 ? (
        <div
          style={{
            display: "flex",
            height: "14px",
            borderRadius: "7px",
            overflow: "hidden",
            background: "#e2e8f0",
          }}
          aria-label="Fund distribution bar"
        >
          <div style={{ width: `${pct(summary.retained)}%`, background: "#2563eb" }} title="Retained in accounts" />
          <div style={{ width: `${pct(summary.reserved)}%`, background: "#d97706" }} title="Reserved at sender" />
          <div style={{ width: `${pct(summary.exited)}%`, background: "#475569" }} title="Exited trace boundary" />
          <div style={{ width: `${pct(summary.unknown)}%`, background: "#dc2626" }} title="Unknown location" />
        </div>
      ) : null}

      <div className="inv-conservation-footer">
        <span>
          <strong>Unknown location:</strong>{" "}
          <span style={{ color: summary.unknown > 0 ? "#b91c1c" : undefined }}>
            {formatInrFromPaise(summary.unknown)}
          </span>
        </span>
        <span>
          <strong>Conservation discrepancy:</strong>{" "}
          <span style={{ color: summary.discrepancy !== 0 ? "#b91c1c" : "#15803d", fontWeight: 700 }}>
            {formatInrFromPaise(summary.discrepancy)}
          </span>
        </span>
        <span>
          <strong>Accounted / Original:</strong>{" "}
          {formatInrFromPaise(summary.accounted)} / {formatInrFromPaise(summary.seed)}
        </span>
      </div>
    </div>
  );
}
