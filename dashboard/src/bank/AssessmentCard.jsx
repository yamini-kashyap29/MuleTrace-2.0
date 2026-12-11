import React, { useEffect, useState } from "react";
import {
  assessmentScore,
  assessmentState,
  evidenceLabel,
  reasonDescription,
} from "./bankModel.js";

function EvidenceAvailability({ label, item }) {
  const available = item?.available === true;
  return (
    <div className="mt-evidence-row">
      <span>{label}</span>
      <span className={`mt-evidence-state ${available ? "available" : "unavailable"}`}>
        <i />{available ? "Available" : "Unavailable"}
      </span>
    </div>
  );
}
export default function AssessmentCard({ payment, demoApi, sessionId }) {
  const [explanation, setExplanation] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const assessment = explanation?.assessment || explanation || payment?.assessment;
  const reasons = Array.isArray(assessment?.approved_reason_codes)
    ? assessment.approved_reason_codes
    : [];
  const score = assessmentScore(assessment);

  useEffect(() => {
    setExplanation(null);
    setError("");
  }, [payment?.payment_id]);

  async function loadExplanation() {
    if (!demoApi || typeof demoApi.explainPayment !== "function" || !payment?.payment_id) return;
    setLoading(true);
    setError("");
    try {
      setExplanation(await demoApi.explainPayment(payment.payment_id, { sessionId }));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Explanation is unavailable.");
    } finally {
      setLoading(false);
    }
  }

  if (!payment) {
    return (
      <div className="mt-card mt-empty-detail">
        <h2>Payment evidence</h2>
        <p>Select a transaction to review its available assessment and evidence.</p>
      </div>
    );
  }

  return (
    <section className="mt-card mt-assessment">
      <div className="mt-section-heading">
        <div><p className="mt-eyebrow">PAYMENT EVIDENCE</p><h2>Assessment & explanation</h2></div>
        {payment.evidence_source && <span className="mt-badge neutral">{evidenceLabel(payment.evidence_source)}</span>}
      </div>
      <div className={`mt-assessment-state ${assessment?.available === true ? "info" : "muted-state"}`}>
        <span className="mt-state-symbol" aria-hidden="true">{assessment?.available === true ? "i" : "?"}</span>
        <div>
          <strong>{assessmentState(assessment)}</strong>
          <p>
            {assessment?.available === true
              ? "The model score is an uncalibrated ranking signal, not a fraud probability."
              : assessment?.unavailable_reason
                ? `The backend reported: ${assessment.unavailable_reason.replaceAll("_", " ")}.`
                : "No usable assessment was returned for this payment."}
          </p>
        </div>
      </div>

      {assessment && (
        <div className="mt-score-row">
          <div><span className="mt-metric-label">XGBoost ranking score</span><strong>{score === null ? "Unavailable" : score.toFixed(3)}</strong></div>
          <div><span className="mt-metric-label">Completed history</span><strong>{Number.isSafeInteger(assessment.history_count) ? assessment.history_count : "Unavailable"}</strong></div>
          <div><span className="mt-metric-label">Feature coverage</span><strong>{typeof assessment.feature_coverage === "number" ? `${(assessment.feature_coverage * 100).toFixed(0)}%` : "Unavailable"}</strong></div>
        </div>
      )}

      {reasons.length > 0 ? (
        <div className="mt-reason-list">
          <h3>Why it may need attention</h3>
          {reasons.map((reason, index) => (
            <p key={`${reason?.code || "reason"}-${index}`}>
              <span className="mt-reason-marker" aria-hidden="true">•</span>
              {reasonDescription(reason) || "Reason code returned; plain-language explanation is not available."}
            </p>
          ))}
        </div>
      ) : (
        <p className="mt-muted-copy">No approved model reason codes were returned.</p>
      )}

      {demoApi && typeof demoApi.explainPayment === "function" && (
        <button className="mt-button secondary" type="button" onClick={loadExplanation} disabled={loading}>
          {loading ? "Loading evidence…" : "Refresh explanation"}
        </button>
      )}
      {error && <p className="mt-inline-error" role="alert">{error}</p>}

      <details className="mt-technical">
        <summary>Technical evidence</summary>
        <div className="mt-technical-content">
          {assessment ? (
            <>
              <div className="mt-evidence-grid">
                <EvidenceAvailability label="Local XGBoost" item={assessment.local_xgb} />
                <EvidenceAvailability label="Graph model" item={assessment.graph} />
                <EvidenceAvailability label="Propagated evidence" item={assessment.propagated} />
                <div className="mt-evidence-row">
                  <span>Assessment completeness</span>
                  <strong>{assessment.assessment_incomplete === true ? "Incomplete" : assessment.assessment_incomplete === false ? "Complete" : "Unavailable"}</strong>
                </div>
              </div>
              {Array.isArray(assessment.missing_features) && assessment.missing_features.length > 0
                && <p className="mt-muted-copy">Missing feature count: {assessment.missing_features.length}</p>}
              {assessment.shap?.contributions?.length > 0 && (
                <div className="mt-shap-list">
                  <h3>SHAP contributions · raw model-margin scale</h3>
                  {assessment.shap.contributions.slice(0, 5).map((item) => (
                    <div className="mt-shap-row" key={item.feature}>
                      <span>{item.feature}</span>
                      <span>{item.direction?.replaceAll("_", " ") || "Direction unavailable"}</span>
                      <strong>{Number.isFinite(item.contribution) ? item.contribution.toFixed(4) : "Unavailable"}</strong>
                    </div>
                  ))}
                </div>
              )}
              {assessment.shap_available === false && (
                <p className="mt-muted-copy">Detailed SHAP contribution values are unavailable.</p>
              )}
            </>
          ) : (
            <p className="mt-muted-copy">Technical evidence has not been supplied by the shared gateway.</p>
          )}
        </div>
      </details>
    </section>
  );
}
