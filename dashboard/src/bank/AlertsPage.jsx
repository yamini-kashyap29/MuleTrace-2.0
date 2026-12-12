import React, { useState } from "react";
import AssessmentCard from "./AssessmentCard.jsx";
import {
  evidenceLabel,
  formatRupees,
  formatTimestamp,
  paymentReference,
  paymentStatus,
  reviewEvents,
  uniquePayments,
} from "./bankModel.js";

const EVENT_LABEL = {
  ASSESSMENT_UNAVAILABLE: "More evidence needed",
  BANK_REVIEW_UPDATED: "Bank review recorded",
  BEHAVIOURAL_RULE_ALERT: "Behavioural rule triggered",
  CUSTOMER_RESPONSE: "Customer response",
  REVIEW_NOTICE: "Review requested",
};

function messageFor(event) {
  if (typeof event.message === "string" && event.message.trim()) return event.message;
  if (event.event_type === "CUSTOMER_RESPONSE") {
    if (event.customer_response === "RECOGNIZED") return "The customer recognized this payment. This is not a bank authorization.";
    if (event.customer_response === "CONCERN") return "The customer reported a concern. This does not trigger an automatic hold or release.";
    return "A customer response was received. It does not authorize an intervention.";
  }
  if (event.event_type === "ASSESSMENT_UNAVAILABLE") return "The backend did not return sufficient assessment evidence.";
  return "The backend sent a review notice. See the returned assessment for its evidence.";
}

function ReviewWorkflow({ payment, demoApi, sessionId, onRefresh }) {
  const [note, setNote] = useState("");
  const [busyDisposition, setBusyDisposition] = useState("");
  const [error, setError] = useState("");
  const [savedReview, setSavedReview] = useState(null);

  const reviewRecord = savedReview?.gateway_review || payment?.gateway_review || null;
  const rules = Array.isArray(payment?.behavioural_rules) ? payment.behavioural_rules : [];
  const custResp = payment?.customer_response || null;

  async function submitDisposition(disposition) {
    if (!demoApi || typeof demoApi.reviewPayment !== "function" || !payment?.payment_id || busyDisposition) return;
    setBusyDisposition(disposition);
    setError("");
    try {
      const res = await demoApi.reviewPayment(payment.payment_id, {
        disposition,
        note: note.trim(),
        sessionId,
      });
      setSavedReview(res);
      setNote("");
      if (typeof onRefresh === "function") onRefresh();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not record operator review.");
    } finally {
      setBusyDisposition("");
    }
  }

  return (
    <div className="mt-review-panel">
      <div className="mt-section-heading">
        <div>
          <p className="mt-eyebrow">GATEWAY REVIEW WORKFLOW</p>
          <h3>Review Payment · {paymentReference(payment)}</h3>
        </div>
        {custResp?.response === "CONCERN" && !reviewRecord && (
          <span className="mt-status-pill concern">CUSTOMER CONCERN · REVIEW REQUIRED</span>
        )}
        {reviewRecord && (
          <span className="mt-badge success">{reviewRecord.status_label || reviewRecord.status}</span>
        )}
      </div>

      <div className="mt-review-summary">
        <div>
          <span className="mt-metric-label">Customer response</span>
          <strong>
            {custResp
              ? `${custResp.response} (${formatTimestamp(custResp.responded_at)})`
              : "No customer response submitted yet"}
          </strong>
        </div>
        <div>
          <span className="mt-metric-label">Core settlement / ledger status</span>
          <strong>{paymentStatus(payment.status)}</strong>
        </div>
      </div>

      {rules.length > 0 && (
        <div className="mt-rule-box">
          <p className="mt-eyebrow">BEHAVIOURAL MONITORING (RULE_BASED · SEPARATE FROM ML MODEL)</p>
          {rules.map((rule, idx) => (
            <div key={`${rule.rule_id}-${idx}`} className="mt-rule-item">
              <strong>{rule.rule_name}</strong>
              <p>{rule.message}</p>
            </div>
          ))}
          <small className="mt-muted-copy">
            Triggered rules are gateway review recommendations, not proof of fraud or automatic freeze authorization.
          </small>
        </div>
      )}

      {reviewRecord ? (
        <div className="mt-review-record" role="status">
          <strong>Gateway Review Record · {reviewRecord.review_id}</strong>
          <p>
            Disposition: <strong>{reviewRecord.status_label || reviewRecord.status}</strong> · Recorded{" "}
            {formatTimestamp(reviewRecord.reviewed_at)}
          </p>
          {reviewRecord.note && <p>Operator note: {reviewRecord.note}</p>}
          <small className="mt-muted-copy">
            Ledger effect: {reviewRecord.ledger_effect || "NONE"}.{" "}
            {reviewRecord.core_limitation || "Core hold/release applies only to eligible investigation scenarios."}
          </small>
        </div>
      ) : (
        <p className="mt-muted-copy">
          Primary mobile payments remain validated pending processing; core ledger holds/releases are unsupported for
          unsettled primary payments (use Investigation scenarios SCN-05/SCN-04 for case-bound ledger holds/releases).
        </p>
      )}

      {demoApi && typeof demoApi.reviewPayment === "function" && (
        <div className="mt-review-actions">
          <label className="mt-review-note-label">
            Operator review note (optional)
            <input
              type="text"
              maxLength={280}
              value={note}
              disabled={Boolean(busyDisposition)}
              onChange={(event) => setNote(event.target.value)}
              placeholder="e.g. Verified concern with synthetic monitoring team"
            />
          </label>
          <div className="mt-review-btn-row">
            <button
              type="button"
              className="mt-button"
              disabled={Boolean(busyDisposition)}
              onClick={() => submitDisposition("ACKNOWLEDGED")}
            >
              {busyDisposition === "ACKNOWLEDGED" ? "Recording…" : "Acknowledge Concern"}
            </button>
            <button
              type="button"
              className="mt-button secondary"
              disabled={Boolean(busyDisposition)}
              onClick={() => submitDisposition("ESCALATED_FOR_REVIEW")}
            >
              {busyDisposition === "ESCALATED_FOR_REVIEW" ? "Escalating…" : "Escalate for Review"}
            </button>
            <button
              type="button"
              className="mt-button secondary"
              disabled={Boolean(busyDisposition)}
              onClick={() => submitDisposition("CLEARED_NO_ACTION")}
            >
              {busyDisposition === "CLEARED_NO_ACTION" ? "Updating…" : "Mark Reviewed (No Action)"}
            </button>
          </div>
        </div>
      )}

      {error && <p className="mt-inline-error" role="alert">{error}</p>}
    </div>
  );
}

export default function AlertsPage({
  connection,
  events,
  payments,
  session,
  onSelectPayment,
  onNavigate,
  onRefresh,
  demoApi,
}) {
  const [openReviewId, setOpenReviewId] = useState("");
  const paymentById = new Map(uniquePayments(payments).map((payment) => [payment.payment_id, payment]));
  const notices = [...reviewEvents(events).entries()]
    .map(([paymentId, items]) => ({ paymentId, items: items.sort((a, b) => a.seq - b.seq), payment: paymentById.get(paymentId) }))
    .sort((a, b) => {
      const aConcern = a.payment?.concern_review_required ? 1 : 0;
      const bConcern = b.payment?.concern_review_required ? 1 : 0;
      if (aConcern !== bConcern) return bConcern - aConcern;
      return (b.items[b.items.length - 1]?.seq || 0) - (a.items[a.items.length - 1]?.seq || 0);
    });

  return (
    <section className="mt-page">
      <div className="mt-page-heading">
        <div><p className="mt-eyebrow">PAYMENT OVERSIGHT</p><h1>Fraud & review alerts</h1>
          <p className="mt-page-subtitle">Model notices, gateway behavioural rule alerts, and customer responses for this session; alerts guide review, not proof of fraud.</p></div>
        <span className="mt-badge neutral">{connection === "connected" ? `${notices.length} payment references` : "Unavailable"}</span>
      </div>
      {connection !== "connected" && <div className="mt-card mt-empty-state">Connect the shared gateway to receive synchronized notices. Historical batch alerts are intentionally not shown as new payments.</div>}
      {connection === "connected" && notices.length === 0 && (
        <div className="mt-card mt-empty-state">No review notices, behavioural rule alerts, or customer responses have arrived in this session.</div>
      )}
      {notices.map(({ paymentId, items, payment }) => {
        const hasConcern = payment?.customer_response?.response === "CONCERN";
        const hasRules = Array.isArray(payment?.behavioural_rules) && payment.behavioural_rules.length > 0;
        const reviewOpen = openReviewId === paymentId || payment?.concern_review_required;
        return (
          <article className={`mt-card mt-alert-card ${hasConcern && !payment?.gateway_review ? "has-concern" : ""}`} key={paymentId}>
            <div className="mt-alert-header">
              <span className="mt-alert-icon" aria-hidden="true">!</span>
              <div className="mt-alert-title">
                <p className="mt-eyebrow">
                  {payment ? payment.src_bank || "Bank unavailable" : "Payment reference"}
                  {hasRules && " · BEHAVIOURAL RULE ALERT"}
                  {hasConcern && !payment?.gateway_review && " · CUSTOMER CONCERN / REVIEW REQUIRED"}
                  {payment?.gateway_review && ` · ${payment.gateway_review.status}`}
                </p>
                <h2>{payment ? paymentReference(payment) : "Payment reference unavailable"}</h2>
              </div>
              {payment && <strong className="mt-alert-amount">{formatRupees(payment.amount_paise)}</strong>}
            </div>
            {hasConcern && !payment?.gateway_review && (
              <div className="mt-concern-banner" role="alert">
                <strong>CUSTOMER CONCERN / REVIEW REQUIRED</strong> — Customer reported a concern for this payment. Gateway review needed (no core freeze applied automatically).
              </div>
            )}
            {!payment && <p className="mt-inline-warning">The matching payment is not available in the current session feed.</p>}
            {payment && <p className="mt-muted-copy">{payment.src_bank || "Unavailable"} → {payment.dst_bank || "Unavailable"} · {paymentStatus(payment.status)}</p>}
            <div className="mt-alert-events">
              {items.map((event) => (
                <div className="mt-alert-event" key={`${event.session_id}:${event.seq}`}>
                  <span className="mt-alert-event-dot" aria-hidden="true" />
                  <div>
                    <strong>{EVENT_LABEL[event.event_type] || event.event_type?.replaceAll("_", " ") || "Event unavailable"}</strong>
                    <p>{messageFor(event)}</p>
                    <small>{formatTimestamp(event.occurred_at)} · {evidenceLabel(event.evidence_source)}</small>
                  </div>
                </div>
              ))}
            </div>
            {payment && (
              <div className="mt-alert-actions">
                <button
                  type="button"
                  className="mt-button"
                  onClick={() => {
                    onSelectPayment(payment.payment_id);
                    setOpenReviewId((cur) => (cur === paymentId ? "" : paymentId));
                  }}
                >
                  {reviewOpen ? "Hide Review Payment" : "Review Payment"}
                </button>
                <button type="button" className="mt-button secondary" onClick={() => onSelectPayment(payment.payment_id)}>
                  Select Transaction
                </button>
                {payment.context === "SCENARIO_REPLAY" ? (
                  <button type="button" className="mt-text-button" onClick={() => onNavigate("/bank/investigate")}>Open matching scenario →</button>
                ) : (
                  <span className="mt-muted-copy">Primary pending payment (core hold/release only in Investigation scenarios).</span>
                )}
              </div>
            )}
            {payment && reviewOpen && (
              <ReviewWorkflow
                payment={payment}
                demoApi={demoApi}
                sessionId={session?.session_id}
                onRefresh={onRefresh}
              />
            )}
            {payment?.payment_id && (
              <details className="mt-alert-assessment">
                <summary>Model Assessment & Technical Details</summary>
                <AssessmentCard payment={payment} demoApi={demoApi} sessionId={session?.session_id} />
              </details>
            )}
          </article>
        );
      })}
    </section>
  );
}
