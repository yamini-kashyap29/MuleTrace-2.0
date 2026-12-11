import React, { useState } from "react";
import "./investigation.css";
import StatusBadge from "./components/StatusBadge";
import EmptyState from "./components/EmptyState";
import ErrorBanner from "./components/ErrorBanner";
import ScenarioCards from "./components/ScenarioCards";
import ScenarioControls from "./components/ScenarioControls";
import { useScenarioReplay } from "./hooks/useScenarioReplay";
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
  userRole = "OPERATOR",
  apiClient = null,
}) {
  const [selectedScenario, setSelectedScenario] = useState(ALLOWED_SCENARIOS[0]);
  const gatewayAvailable = Boolean(apiClient);

  const replay = useScenarioReplay({
    scenarioId: selectedScenario,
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

      <ErrorBanner
        error={replay.error}
        onRetry={replay.pendingRetryOp ? replay.executeStep : replay.refreshStatus}
      />

      {!gatewayAvailable ? (
        <EmptyState
          title="Demo gateway client not connected"
          description="InvestigationPage requires Yamini's shared demoApi client (/demo/v1). No silent mock fallback is active."
        />
      ) : (
        <div className="inv-grid">
          <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            <ScenarioCards
              selectedScenario={selectedScenario}
              onSelect={setSelectedScenario}
            />
            <ScenarioControls
              status={replay.status}
              loading={replay.loading}
              mutating={replay.mutating}
              runningToEnd={replay.runningToEnd}
              userRole={userRole}
              onNextStep={replay.executeStep}
              onRunToEnd={replay.runToEnd}
              onPause={replay.pauseRun}
              onReset={replay.resetScenario}
              onRefresh={replay.refreshStatus}
            />
          </div>

          <div className="inv-card">
            <h2>Fund Conservation &amp; Case Actions</h2>
            <EmptyState
              title="Ready for trace & case review"
              description="C1 Part B (trace graph) and C2–C5 (conservation & case actions) will connect here."
            />
            <details className="inv-details">
              <summary>Technical session details</summary>
              <p>Session ID: {sessionId || "None"}</p>
              <p>Selected Payment ID: {selectedPaymentId || "None"}</p>
            </details>
          </div>
        </div>
      )}
    </section>
  );
}
