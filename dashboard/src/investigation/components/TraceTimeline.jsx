import React, { useMemo } from "react";
import StatusBadge from "./StatusBadge";
import { formatInrFromPaise } from "../utils/formatters";
import {
  formatTraceTimestamp,
  normalizeTraceData,
  shortenToken,
} from "../utils/traceHelpers";

const EVENT_TYPE_LABELS = Object.freeze({
  SETTLED: "Transfer Settled",
  ACCEPTED: "Pending Attempt Accepted",
  HELD: "Sender Reservation Hold",
  RELEASED: "Hold Released",
  SETTLED_AFTER_HOLD: "Settled After Hold",
  EXPLICIT_EXIT: "Analytical Trace Boundary Exit",
  CANCELLED: "Cancelled",
});

export default function TraceTimeline({
  hops = [],
  selectedTxnId = null,
  onSelectTxn = null,
}) {
  const { transactions, timelineEvents } = useMemo(
    () => normalizeTraceData(hops),
    [hops]
  );

  if (!timelineEvents.length) {
    return null;
  }

  return (
    <div className="inv-card">
      <div className="inv-section-header">
        <div>
          <h2 className="inv-section-title">Chronological Lifecycle Timeline</h2>
          <p className="inv-subtitle">
            {timelineEvents.length} lifecycle {timelineEvents.length === 1 ? "event" : "events"} across{" "}
            {transactions.length} distinct {transactions.length === 1 ? "transfer" : "transfers"} (never double-counting pending attempts)
          </p>
        </div>
      </div>

      <ol className="inv-timeline-list">
        {timelineEvents.map((ev) => {
          const selected = selectedTxnId === ev.txnId;
          const hasDistinctFlow =
            typeof ev.attributedFlowPaise === "number" &&
            ev.attributedFlowPaise !== ev.txnAmountPaise;
          return (
            <li key={ev.eventId}>
              <button
                type="button"
                className={`inv-timeline-btn ${selected ? "is-selected" : ""}`}
                onClick={() => onSelectTxn && onSelectTxn(ev.txnId)}
              >
                <div className="inv-timeline-main">
                  <div className="inv-timeline-route">
                    <span className="inv-badge inv-badge--neutral">#{ev.eventOrder}</span>
                    <strong>{ev.fromBankName}</strong>{" "}
                    <span className="inv-token-chip">({shortenToken(ev.fromToken)})</span>
                    <span aria-hidden="true"> → </span>
                    <strong>{ev.toBankName}</strong>
                    {!ev.isBoundaryExit && (
                      <span className="inv-token-chip"> ({shortenToken(ev.toToken)})</span>
                    )}
                  </div>
                  <div className="inv-timeline-meta">
                    <span>{EVENT_TYPE_LABELS[ev.eventType] || ev.eventType}</span>
                    <span>·</span>
                    <span>{formatTraceTimestamp(ev.ts)}</span>
                    <span>·</span>
                    <span className="inv-mono">{ev.txnId}</span>
                  </div>
                </div>

                <div className="inv-timeline-right">
                  <div className="inv-timeline-amount">
                    {formatInrFromPaise(ev.txnAmountPaise)}
                  </div>
                  {hasDistinctFlow && (
                    <div className="inv-subtitle" style={{ fontSize: "0.75rem", marginTop: 0 }}>
                      Attributed flow: {formatInrFromPaise(ev.attributedFlowPaise)}
                    </div>
                  )}
                  <StatusBadge status={ev.status} />
                </div>
              </button>

              <div className={`inv-timeline-detail ${selected ? "is-selected" : ""}`}>
                <p style={{ margin: 0 }}>{ev.explanation}</p>
                {selected && (
                  <details className="inv-details" style={{ marginTop: "0.45rem" }}>
                    <summary>Technical lifecycle evidence</summary>
                    <p>Transaction ID: {ev.txnId}</p>
                    <p>Event ID: {ev.eventId} (order #{ev.eventOrder}, channel {ev.channel})</p>
                    <p>From Token: {ev.fromToken || "—"}</p>
                    <p>To Token: {ev.toToken || "—"}</p>
                    <p>
                      Destination Credited: {formatInrFromPaise(ev.destinationCreditedPaise ?? 0)} · Sender Reserved:{" "}
                      {formatInrFromPaise(ev.senderReservedPaise ?? 0)}
                    </p>
                    {ev.attributionAction && <p>Attribution Action: {ev.attributionAction}</p>}
                    {ev.exitClassification && <p>Exit Classification: {ev.exitClassification}</p>}
                  </details>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
