import React, { useState } from "react";
import "./investigation.css";
import StatusBadge from "./components/StatusBadge";
import EmptyState from "./components/EmptyState";
import ErrorBanner from "./components/ErrorBanner";
import { useInvestigationSession } from "./hooks/useInvestigationSession";
import { ALLOWED_SCENARIOS } from "./utils/formatters";

/**
 * Issue #3 InvestigationPage
 * Route: /#/bank/investigate
 * Shared props: { sessionId, selectedPaymentId }
 * Never accepts analyst credentials as props.
 */
export default function InvestigationPage({
  sessionId = null,
  selectedPaymentId = null,
  apiClient = null,
}) {
  const [selectedScenario, setSelectedScenario] = useState(ALLOWED_SCENARIOS[0]);
  const { gatewayAvailable, error, pollEvents } = useInvestigationSession({
    sessionId,
    apiClient,
  });

  return (
    <section className="inv-page" aria-labelledby="inv-page-title">
      <header className="inv-header">
        <div>
          <h1 id="inv-page-title" className="inv-title">
            Visual Investigation &amp; Fund Protection
          </h1>
          <p className="inv-subtitle">
            Live synthetic scenario workspace — separate from primary mobile payments.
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
          description="InvestigationPage requires Yamini's shared demoApi client (/demo/v1). No silent mock fallback is active."
        />
      ) : (
        <div className="inv-grid">
          <div className="inv-card">
            <h2>Scenario Selection</h2>
            <p>Active scenario: {selectedScenario}</p>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              {ALLOWED_SCENARIOS.map((scn) => (
                <button
                  key={scn}
                  type="button"
                  className="inv-btn"
                  aria-pressed={selectedScenario === scn}
                  onClick={() => setSelectedScenario(scn)}
                >
                  {scn}
                </button>
              ))}
            </div>
            <details className="inv-details">
              <summary>Technical session details</summary>
              <p>Session ID: {sessionId || "None"}</p>
              <p>Selected Payment ID: {selectedPaymentId || "None"}</p>
            </details>
          </div>

          <div className="inv-card">
            <h2>Fund Conservation &amp; Case Actions</h2>
            <EmptyState
              title="Ready for scenario step"
              description="Step through a live synthetic scenario to inspect fund location and case recommendations."
            />
          </div>
        </div>
      )}
    </section>
  );
}
