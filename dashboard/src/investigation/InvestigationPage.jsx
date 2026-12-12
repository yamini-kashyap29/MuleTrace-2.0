import React, { useEffect, useState } from "react";
import "./investigation.css";
import { InvestigationSummary } from "../shared/PresentationExtras.jsx";
import StatusBadge from "./components/StatusBadge";
import EmptyState from "./components/EmptyState";
import ErrorBanner from "./components/ErrorBanner";
import ScenarioCards from "./components/ScenarioCards";
import ScenarioControls from "./components/ScenarioControls";
import TraceGraph from "./components/TraceGraph";
import TraceTimeline from "./components/TraceTimeline";
import ConservationPanel from "./components/ConservationPanel";
import CaseReviewPanel from "./components/CaseReviewPanel";
import { useScenarioReplay } from "./hooks/useScenarioReplay";
import { useTraceData } from "./hooks/useTraceData";
import { useCaseReview } from "./hooks/useCaseReview";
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
  const [selectedTxnId, setSelectedTxnId] = useState(null);
  const gatewayAvailable = Boolean(apiClient);

  const replay = useScenarioReplay({
    scenarioId: selectedScenario,
    sessionId,
    apiClient,
  });

  const caseReview = useCaseReview({
    scenarioId: selectedScenario,
    sessionId,
    generation: replay.status?.generation ?? null,
    apiClient,
  });

  const trace = useTraceData({
    scenarioId: selectedScenario,
    sessionId,
    status: replay.status,
    apiClient,
    refreshKey: caseReview.ledgerResult?.status || caseReview.caseData?.version || null,
  });

  useEffect(() => {
    setSelectedTxnId(null);
  }, [selectedScenario, replay.status?.generation]);

  const hops = trace.traceData?.trace?.hops || [];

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
        error={replay.error || trace.error}
        onRetry={replay.pendingRetryOp ? replay.executeStep : replay.refreshStatus}
      />

      {selectedPaymentId ? (
        <div className="inv-empty" role="status">
          <strong>Primary payment selected ({selectedPaymentId}):</strong> Settled fund tracing is unavailable for pending primary mobile payments. The live synthetic scenarios below are separate demonstrations and are not attached to this payment.
        </div>
      ) : null}

      {!gatewayAvailable ? (
        <EmptyState
          title="Demo gateway client not connected"
          description="InvestigationPage requires Yamini's shared demoApi client (/demo/v1). No silent mock fallback is active."
        />
      ) : (
        <div className="inv-grid">
          <aside className="inv-col inv-sidebar">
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
          </aside>

          <div className="inv-col inv-workspace">
            <ConservationPanel
              traceData={trace.traceData}
              unavailableReason={trace.unavailableReason}
            />

            {trace.settled && hops.length > 0 ? (
              <>
                <TraceGraph
                  hops={hops}
                  selectedTxnId={selectedTxnId}
                  onSelectTxn={setSelectedTxnId}
                  scenarioId={selectedScenario}
                  generation={replay.status?.generation ?? null}
                />
                <TraceTimeline
                  hops={hops}
                  selectedTxnId={selectedTxnId}
                  onSelectTxn={setSelectedTxnId}
                />
              </>
            ) : null}

            <CaseReviewPanel
              caseData={caseReview.caseData}
              ledgerResult={caseReview.ledgerResult}
              targetTxn={
                (replay.status?.events_processed || []).find(
                  (ev) =>
                    ev.txn_id !== replay.status?.seed_txn_id &&
                    ["PENDING", "VALIDATED_PENDING_PROCESSING", "HELD"].includes(
                      String(ev.status || "").toUpperCase()
                    )
                ) || null
              }
              settled={trace.settled}
              loading={caseReview.loading}
              mutating={caseReview.mutating}
              error={caseReview.error}
              userRole={userRole}
              onEvaluate={caseReview.evaluateCase}
              onRefreshCase={caseReview.refreshCase}
              onApprove={caseReview.submitDecision}
              onHold={caseReview.holdTransaction}
              onRelease={caseReview.releaseTransaction}
            />

            <InvestigationSummary scenarioId={selectedScenario} status={replay.status} traceData={trace.traceData} caseData={caseReview.caseData} ledgerResult={caseReview.ledgerResult} busy={replay.loading || replay.mutating || trace.loading || trace.error || caseReview.loading || caseReview.mutating} />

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
