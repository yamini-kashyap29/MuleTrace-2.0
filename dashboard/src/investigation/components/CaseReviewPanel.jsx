import React, { useState } from "react";
import StatusBadge from "./StatusBadge";
import EmptyState from "./EmptyState";
import ErrorBanner from "./ErrorBanner";
import ActionModal from "./ActionModal";
import {
  mapRecommendationLevel,
  mapWorkflowState,
  translateReasonCode,
} from "../utils/caseHelpers";
import { formatInrFromPaise } from "../utils/formatters";

export default function CaseReviewPanel({
  caseData,
  ledgerResult,
  targetTxn,
  settled,
  loading,
  mutating,
  error,
  userRole = "OPERATOR",
  onEvaluate,
  onRefreshCase,
  onApprove,
  onHold,
  onRelease,
}) {
  const [confirmApprove, setConfirmApprove] = useState(false);
  const [modalMode, setModalMode] = useState(null);
  const [legitReason, setLegitReason] = useState("BUSINESS_PEAK");
  const isAuditor = String(userRole).toUpperCase() === "AUDITOR";

  if (!settled) {
    return (
      <EmptyState
        title="Case evaluation unavailable"
        description="Complete at least one settled transfer step before evaluating a case."
      />
    );
  }

  const wf = mapWorkflowState(caseData?.workflow_state);
  const reasons = Array.isArray(caseData?.approved_reason_codes)
    ? caseData.approved_reason_codes
    : [];
  const missingEvidence = reasons.includes("MISSING_RISK_EVIDENCE");

  return (
    <div className="inv-card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
        <strong>Case &amp; Intervention Review</strong>
        {!isAuditor ? (
          <button
            type="button"
            className="inv-btn"
            disabled={loading || mutating}
            onClick={onEvaluate}
          >
            {caseData ? "Re-evaluate case" : "Evaluate case"}
          </button>
        ) : null}
      </div>

      <ErrorBanner error={error} onRetry={onEvaluate} />

      {!caseData ? (
        <EmptyState
          title="No case evaluated yet"
          description="Run evaluation to inspect risk evidence and recommendations. Evaluation does not enforce a financial action."
        />
      ) : (
        <>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
            <StatusBadge status={caseData.workflow_state} labelOverride={wf.label} />
            <span className="inv-badge inv-badge--neutral">
              {caseData.risk_provenance === "SCENARIO_FIXTURE"
                ? "Scenario fixture — not trained ML inference"
                : caseData.risk_provenance || "Provenance unavailable"}
            </span>
          </div>

          {missingEvidence ? (
            <div className="inv-empty" role="status">
              <strong>MISSING_RISK_EVIDENCE:</strong> No risk evidence is available for this scenario. No recommendation can be manufactured.
            </div>
          ) : (
            <dl style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: "0.35rem 1rem", margin: 0, fontSize: "0.875rem" }}>
              <dt>Recommendation</dt>
              <dd style={{ margin: 0, fontWeight: 600 }}>
                {mapRecommendationLevel(caseData.recommended_level)}
              </dd>

              <dt>Risk score (fixture-backed)</dt>
              <dd style={{ margin: 0 }}>{caseData.risk_score ?? "Unavailable"}</dd>

              <dt>Evidence completeness</dt>
              <dd style={{ margin: 0 }}>{caseData.evidence_completeness || "UNKNOWN"}</dd>

              <dt>Attributed amount</dt>
              <dd style={{ margin: 0 }}>{formatInrFromPaise(caseData.attributed_amount_paise)}</dd>

              <dt>Enforcement status</dt>
              <dd style={{ margin: 0 }}>{caseData.enforcement_status || "NONE"}</dd>

              <dt>Case version</dt>
              <dd style={{ margin: 0 }}>v{caseData.version ?? 1}</dd>
            </dl>
          )}

          {reasons.length > 0 ? (
            <div>
              <strong style={{ fontSize: "0.8125rem" }}>Reason codes</strong>
              <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.25rem", fontSize: "0.8125rem" }}>
                {reasons.map((code) => (
                  <li key={code}>{translateReasonCode(code)}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {!isAuditor && caseData.workflow_state === "PENDING_ANALYST_AUTH" ? (
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
              {!confirmApprove ? (
                <button
                  type="button"
                  className="inv-btn"
                  disabled={mutating}
                  onClick={() => setConfirmApprove(true)}
                >
                  Approve recommendation
                </button>
              ) : (
                <>
                  <span>Confirm recommendation approval (does not apply a lien)?</span>
                  <button
                    type="button"
                    className="inv-btn"
                    disabled={mutating}
                    onClick={async () => {
                      setConfirmApprove(false);
                      await onApprove({
                        caseId: caseData.case_id,
                        decision: "APPROVE",
                        reasonCode: reasons[0] || "RAPID_FORWARDING",
                        expectedVersion: caseData.version,
                      });
                    }}
                  >
                    Confirm approval
                  </button>
                  <button
                    type="button"
                    className="inv-btn"
                    onClick={() => setConfirmApprove(false)}
                  >
                    Cancel
                  </button>
                </>
              )}
              <button
                type="button"
                className="inv-btn"
                disabled={loading || mutating}
                onClick={() => onRefreshCase(caseData.case_id)}
              >
                Refresh case
              </button>
            </div>
          ) : null}

          <details className="inv-details">
            <summary>Technical case details</summary>
            <p>Case ID: {caseData.case_id || "—"}</p>
            <p>Account Token: {caseData.account_token || "—"}</p>
            <p>Context: {caseData.data_context || "SCENARIO_REPLAY"} ({caseData.scenario_id || "—"})</p>
          </details>

          {ledgerResult ? (
            <div className="inv-card" style={{ background: "#f0fdf4", borderColor: "#bbf7d0" }}>
              <strong>Confirmed Ledger Result</strong>
              <dl style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: "0.25rem 1rem", margin: "0.5rem 0 0", fontSize: "0.875rem" }}>
                <dt>Status</dt>
                <dd style={{ margin: 0 }}>{ledgerResult.status}</dd>
                <dt>Reservation bank</dt>
                <dd style={{ margin: 0 }}>{ledgerResult.reservation_bank || "—"}</dd>
                <dt>Sender reserved (not recovered)</dt>
                <dd style={{ margin: 0 }}>{formatInrFromPaise(ledgerResult.sender_reserved_paise)}</dd>
                <dt>Destination credited</dt>
                <dd style={{ margin: 0 }}>{formatInrFromPaise(ledgerResult.destination_credited_paise)}</dd>
              </dl>
            </div>
          ) : null}

          {!isAuditor && caseData.recommended_level === "RESTRICT" && caseData.workflow_state === "PENDING_ANALYST_AUTH" ? (
            <div className="inv-card" style={{ background: "#fffbeb" }}>
              <strong>Legitimate Business Review</strong>
              <p className="inv-subtitle">
                Unusual activity requires review, but does not prove fraudulent activity. The recommendation did not automatically restrict the account.
              </p>
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center", marginTop: "0.5rem" }}>
                <select
                  aria-label="Legitimate activity reason"
                  value={legitReason}
                  onChange={(e) => setLegitReason(e.target.value)}
                  className="inv-btn"
                >
                  <option value="BUSINESS_PEAK">BUSINESS_PEAK</option>
                  <option value="VERIFIED_LEGITIMATE_ACTIVITY">VERIFIED_LEGITIMATE_ACTIVITY</option>
                </select>
                <button
                  type="button"
                  className="inv-btn"
                  disabled={mutating}
                  onClick={() =>
                    onApprove({
                      caseId: caseData.case_id,
                      decision: "RELEASE",
                      reasonCode: legitReason,
                      expectedVersion: caseData.version,
                    })
                  }
                >
                  Verify legitimate &amp; release
                </button>
              </div>
            </div>
          ) : null}

          {!isAuditor && targetTxn && caseData.workflow_state === "APPROVED" ? (
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button type="button" className="inv-btn" disabled={mutating} onClick={() => setModalMode("HOLD")}>
                Place transaction hold
              </button>
            </div>
          ) : null}

          {!isAuditor && ledgerResult?.status === "HELD" ? (
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button type="button" className="inv-btn" disabled={mutating} onClick={() => setModalMode("RELEASE")}>
                Release held transaction
              </button>
            </div>
          ) : null}

          <ActionModal
            mode={modalMode}
            caseId={caseData.case_id}
            targetTxn={targetTxn}
            reasonCode={modalMode === "HOLD" ? "RAPID_FORWARDING" : "VERIFIED_LEGITIMATE_ACTIVITY"}
            mutating={mutating}
            onCancel={() => setModalMode(null)}
            onConfirm={async () => {
              const mode = modalMode;
              setModalMode(null);
              if (mode === "HOLD") {
                await onHold({
                  txnId: targetTxn.txn_id,
                  caseId: caseData.case_id,
                  expectedVersion: caseData.version,
                  reasonCode: "RAPID_FORWARDING",
                });
              } else if (mode === "RELEASE") {
                await onRelease({
                  txnId: ledgerResult?.txn_id || targetTxn?.txn_id,
                  caseId: caseData.case_id,
                  expectedVersion: caseData.version,
                  reasonCode: "VERIFIED_LEGITIMATE_ACTIVITY",
                });
              }
            }}
          />
        </>
      )}
    </div>
  );
}
