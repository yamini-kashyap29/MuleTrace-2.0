import React from "react";
import { formatInrFromPaise } from "../utils/formatters";
import EmptyState from "./EmptyState";

export function computeConservationSummary(trace) {
  if (!trace) return null;
  const seed = trace.seed_amount_paise;
  const retained = trace.retained_total_paise;
  const reserved = trace.reserved_total_paise;
  const exited = trace.exited_total_paise;
  const unknown = trace.unknown_total_paise;
  const discrepancy = trace.discrepancy_paise;

  const hasAll =
    typeof retained === "number" &&
    typeof reserved === "number" &&
    typeof exited === "number" &&
    typeof unknown === "number";

  const accounted = hasAll ? retained + reserved + exited + unknown : null;
  return {
    seed,
    retained,
    reserved,
    exited,
    unknown,
    discrepancy,
    accounted,
    conservationCheck: trace.conservation_check ?? null,
    locations: trace.estimated_fund_locations || {},
  };
}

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
    <div className="inv-card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <strong>Fund Location &amp; Conservation</strong>
        <span className="inv-badge inv-badge--neutral">
          History: {traceData?.history_status || "UNKNOWN"}
        </span>
      </div>

      {totalForBar > 0 ? (
        <div
          style={{
            display: "flex",
            height: "12px",
            borderRadius: "6px",
            overflow: "hidden",
            background: "#e5e7eb",
          }}
          aria-label="Fund distribution bar"
        >
          <div style={{ width: `${pct(summary.retained)}%`, background: "#2563eb" }} title="Still in accounts" />
          <div style={{ width: `${pct(summary.reserved)}%`, background: "#d97706" }} title="Reserved at sender" />
          <div style={{ width: `${pct(summary.exited)}%`, background: "#4b5563" }} title="Outside trace boundary" />
          <div style={{ width: `${pct(summary.unknown)}%`, background: "#dc2626" }} title="Unknown location" />
        </div>
      ) : null}

      <dl style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: "0.35rem 1rem", margin: 0, fontSize: "0.875rem" }}>
        <dt>Original amount</dt>
        <dd style={{ margin: 0, fontWeight: 600 }}>{formatInrFromPaise(summary.seed)}</dd>

        <dt>Still in accounts</dt>
        <dd style={{ margin: 0 }}>{formatInrFromPaise(summary.retained)}</dd>

        <dt>Reserved at sender (not recovered)</dt>
        <dd style={{ margin: 0 }}>{formatInrFromPaise(summary.reserved)}</dd>

        <dt>Outside trace boundary (analytical)</dt>
        <dd style={{ margin: 0 }}>{formatInrFromPaise(summary.exited)}</dd>

        <dt>Unknown location</dt>
        <dd style={{ margin: 0, color: summary.unknown > 0 ? "#b91c1c" : undefined }}>
          {formatInrFromPaise(summary.unknown)}
        </dd>

        <dt>Conservation discrepancy</dt>
        <dd style={{ margin: 0, color: summary.discrepancy !== 0 ? "#b91c1c" : undefined }}>
          {formatInrFromPaise(summary.discrepancy)}
        </dd>

        <dt>Accounted vs Original</dt>
        <dd style={{ margin: 0 }}>
          {formatInrFromPaise(summary.accounted)} / {formatInrFromPaise(summary.seed)}
        </dd>
      </dl>
    </div>
  );
}
