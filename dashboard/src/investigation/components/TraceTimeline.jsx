import React from "react";
import StatusBadge from "./StatusBadge";
import { formatInrFromPaise } from "../utils/formatters";

export default function TraceTimeline({ hops = [], selectedHopIndex = null, onSelectHop }) {
  if (!hops.length) {
    return null;
  }

  return (
    <div className="inv-card">
      <strong>Chronological Timeline</strong>
      <ol style={{ listStyle: "none", padding: 0, margin: "0.75rem 0 0", display: "grid", gap: "0.5rem" }}>
        {hops.map((hop, idx) => {
          const selected = selectedHopIndex === idx;
          return (
            <li key={`${hop.txn_id || idx}`}>
              <button
                type="button"
                className="inv-btn"
                style={{
                  width: "100%",
                  justifyContent: "space-between",
                  borderColor: selected ? "#2563eb" : undefined,
                  background: selected ? "#eff6ff" : undefined,
                  textAlign: "left",
                }}
                onClick={() => onSelectHop && onSelectHop(idx)}
              >
                <span>
                  <strong>#{idx + 1}</strong> {hop.src_bank || "—"} → {hop.dst_bank || "—"} ·{" "}
                  {formatInrFromPaise(hop.amount_paise)}
                </span>
                <StatusBadge status={hop.status} />
              </button>
              {selected ? (
                <div className="inv-details" style={{ padding: "0.5rem", background: "#f9fafb", borderRadius: "0.375rem" }}>
                  <p style={{ margin: 0 }}>
                    {hop.explanation || "Confirmed backend transfer hop."}
                  </p>
                  <details style={{ marginTop: "0.25rem" }}>
                    <summary>Technical reference</summary>
                    <p>TXN: {hop.txn_id || "—"}</p>
                    <p>Timestamp: {hop.effective_ts ?? "—"}</p>
                  </details>
                </div>
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
