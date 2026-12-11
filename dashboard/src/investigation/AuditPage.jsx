import React from "react";
import "./investigation.css";
import StatusBadge from "./components/StatusBadge";
import EmptyState from "./components/EmptyState";
import ErrorBanner from "./components/ErrorBanner";
import { useAuditLog } from "./hooks/useAuditLog";

export function getChainVerificationState(auditData) {
  if (!auditData || auditData.chain_valid === null || auditData.chain_valid === undefined) {
    return {
      status: "UNAVAILABLE",
      label: "Unavailable / not verified",
      tone: "neutral",
    };
  }
  if (auditData.chain_valid === true) {
    return {
      status: "VERIFIED",
      label: `Verified (${auditData.checked_count ?? 0} records)`,
      tone: "success",
    };
  }
  return {
    status: "FAILED",
    label: `Verification failed${
      auditData.first_invalid_seq != null
        ? ` at sequence #${auditData.first_invalid_seq}`
        : ""
    }`,
    tone: "danger",
  };
}

/**
 * Issue #3 AuditPage
 * Route: /#/bank/audit
 * Shared props: { sessionId, selectedPaymentId }
 * Never accepts analyst credentials as props.
 */
export default function AuditPage({
  sessionId = null,
  selectedPaymentId = null,
  dataContext = "SCENARIO_REPLAY",
  scenarioId = null,
  generation = null,
  apiClient = null,
}) {
  const gatewayAvailable = Boolean(apiClient);
  const audit = useAuditLog({
    sessionId,
    dataContext,
    scenarioId,
    generation,
    apiClient,
  });

  const chain = getChainVerificationState(audit.auditData);
  const items = Array.isArray(audit.auditData?.items) ? audit.auditData.items : [];
  const total = audit.auditData?.total ?? 0;

  return (
    <section className="inv-page" aria-labelledby="audit-page-title">
      <header className="inv-header">
        <div>
          <h1 id="audit-page-title" className="inv-title">
            Audit History &amp; Integrity
          </h1>
          <p className="inv-subtitle">
            This is a tamper-evident, unanchored audit hash chain.
          </p>
        </div>
        <StatusBadge
          status={gatewayAvailable ? "APPROVED" : "UNKNOWN"}
          labelOverride={gatewayAvailable ? "Gateway connected" : "Gateway unavailable"}
        />
      </header>

      <ErrorBanner error={audit.error} onRetry={audit.refreshAudit} />

      {!gatewayAvailable ? (
        <EmptyState
          title="Demo gateway client not connected"
          description="AuditPage requires Yamini's shared demoApi client (/demo/v1/audit). No silent mock fallback is active."
        />
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <div className="inv-card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
            <div>
              <StatusBadge status={chain.status} labelOverride={chain.label} />
              <p className="inv-subtitle" style={{ marginTop: "0.35rem" }}>
                Context: {audit.auditData?.data_context || dataContext}
                {audit.auditData?.scenario_id ? ` · ${audit.auditData.scenario_id}` : ""}
                {audit.auditData?.chain_reason ? ` · ${audit.auditData.chain_reason}` : ""}
              </p>
            </div>
            <button
              type="button"
              className="inv-btn"
              disabled={audit.loading}
              onClick={audit.refreshAudit}
            >
              Refresh verification
            </button>
          </div>

          <div className="inv-card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
            <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
              <label htmlFor="audit-action-filter" style={{ fontSize: "0.875rem" }}>
                Action:
              </label>
              <input
                id="audit-action-filter"
                type="text"
                value={audit.actionFilter}
                onChange={(e) => audit.setActionFilter(e.target.value)}
                placeholder="Filter by action"
                className="inv-btn"
              />
            </div>

            <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.875rem" }}>
              <span>
                Showing {items.length} of {total}
              </span>
              <button
                type="button"
                className="inv-btn"
                disabled={audit.loading || audit.offset <= 0}
                onClick={() => audit.setOffset(Math.max(0, audit.offset - audit.limit))}
              >
                Previous
              </button>
              <button
                type="button"
                className="inv-btn"
                disabled={audit.loading || audit.offset + audit.limit >= total}
                onClick={() => audit.setOffset(audit.offset + audit.limit)}
              >
                Next
              </button>
            </div>
          </div>

          {items.length === 0 ? (
            <EmptyState
              title="No audit records found"
              description="No audit entries match the current context and filter."
            />
          ) : (
            <div className="inv-card" style={{ display: "grid", gap: "0.5rem" }}>
              {items.map((item, idx) => (
                <div key={item.seq ?? idx} style={{ borderBottom: "1px solid #e5e7eb", paddingBottom: "0.5rem" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                    <strong>{item.action || "UNKNOWN_ACTION"}</strong>
                    <span className="inv-subtitle">{item.occurred_at || item.ts || "—"}</span>
                  </div>
                  <p className="inv-subtitle" style={{ margin: "0.2rem 0" }}>
                    Actor role: {item.actor_role || "Unavailable"} · Outcome: {item.outcome || "—"}
                  </p>
                  <details className="inv-details">
                    <summary>Technical audit fields</summary>
                    <p>Target: {item.target_token || "—"}</p>
                    <p>Reference: {item.txn_id || item.case_id || "—"}</p>
                    <p>Context: {item.data_context || "—"} ({item.scenario_id || "—"})</p>
                  </details>
                </div>
              ))}
            </div>
          )}

          <details className="inv-details">
            <summary>Technical session details</summary>
            <p>Session ID: {sessionId || "None"}</p>
            <p>Selected Payment ID: {selectedPaymentId || "None"}</p>
          </details>
        </div>
      )}
    </section>
  );
}
