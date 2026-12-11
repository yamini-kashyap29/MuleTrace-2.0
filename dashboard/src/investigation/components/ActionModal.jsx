import React from "react";
import { formatInrFromPaise } from "../utils/formatters";

export default function ActionModal({
  mode,
  caseId,
  targetTxn,
  reasonCode,
  ttlSec = 3600,
  mutating,
  onConfirm,
  onCancel,
}) {
  if (!mode) return null;
  const isHold = mode === "HOLD";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="action-modal-title"
      className="inv-card"
      style={{ border: "2px solid #2563eb", background: "#f8fafc" }}
    >
      <h3 id="action-modal-title" style={{ marginTop: 0 }}>
        {isHold ? "Confirm Synthetic Transaction Hold" : "Confirm Synthetic Release"}
      </h3>

      <dl style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: "0.3rem 1rem", fontSize: "0.875rem" }}>
        <dt>Case reference</dt>
        <dd style={{ margin: 0 }}>{caseId}</dd>
        <dt>Transaction reference</dt>
        <dd style={{ margin: 0 }}>{targetTxn?.txn_id || "—"}</dd>
        <dt>Sender → Destination</dt>
        <dd style={{ margin: 0 }}>
          {targetTxn?.src_bank || "—"} → {targetTxn?.dst_bank || "—"}
        </dd>
        <dt>Transfer amount</dt>
        <dd style={{ margin: 0 }}>{formatInrFromPaise(targetTxn?.amount_paise)}</dd>
        {isHold ? (
          <>
            <dt>Requested hold duration</dt>
            <dd style={{ margin: 0 }}>{ttlSec} seconds</dd>
          </>
        ) : null}
        <dt>Reason</dt>
        <dd style={{ margin: 0 }}>{reasonCode}</dd>
      </dl>

      <p className="inv-subtitle" style={{ marginBottom: "0.75rem" }}>
        {isHold
          ? "The funds remain reserved at the sending bank. The receiving bank does not receive this transfer while it is held. (Synthetic demo only)"
          : "Releasing this synthetic reservation does not settle or credit the destination bank."}
      </p>

      <div style={{ display: "flex", gap: "0.5rem" }}>
        <button type="button" className="inv-btn" disabled={mutating} onClick={onConfirm}>
          {isHold ? "Confirm hold" : "Confirm release"}
        </button>
        <button type="button" className="inv-btn" disabled={mutating} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
