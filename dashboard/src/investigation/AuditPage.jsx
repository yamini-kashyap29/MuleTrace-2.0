import React from "react";
import "./investigation.css";
import StatusBadge from "./components/StatusBadge";
import EmptyState from "./components/EmptyState";
import ErrorBanner from "./components/ErrorBanner";
import { useInvestigationSession } from "./hooks/useInvestigationSession";

/**
 * Issue #3 AuditPage
 * Route: /#/bank/audit
 * Shared props: { sessionId, selectedPaymentId }
 * Never accepts analyst credentials as props.
 */
export default function AuditPage({
  sessionId = null,
  selectedPaymentId = null,
  apiClient = null,
}) {
  const { gatewayAvailable, error, pollEvents } = useInvestigationSession({
    sessionId,
    apiClient,
  });

  return (
    <section className="inv-page" aria-labelledby="audit-page-title">
      <header className="inv-header">
        <div>
          <h1 id="audit-page-title" className="inv-title">
            Audit History &amp; Integrity
          </h1>
          <p className="inv-subtitle">
            Unanchored tamper-evident audit chain scoped to active context.
          </p>
        </div>
        <StatusBadge
          status={gatewayAvailable ? "APPROVED" : "UNKNOWN"}
          labelOverride={gatewayAvailable ? "Gateway connected" : "Gateway unavailable"}
        />
      </header>

      <ErrorBanner error={error} onRetry={pollEvents} />

      {!gatewayAvailable ? (
        <EmptyState
          title="Demo gateway client not connected"
          description="AuditPage requires Yamini's shared demoApi client (/demo/v1/audit). No silent mock fallback is active."
        />
      ) : (
        <div className="inv-card">
          <EmptyState
            title="No audit records loaded"
            description="Select a context and verify the audit chain to inspect recorded events."
          />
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
