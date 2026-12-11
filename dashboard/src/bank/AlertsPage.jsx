import React from "react";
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

export default function AlertsPage({ connection, events, payments, onSelectPayment, onNavigate, demoApi }) {
  const paymentById = new Map(uniquePayments(payments).map((payment) => [payment.payment_id, payment]));
  const notices = [...reviewEvents(events).entries()]
    .map(([paymentId, items]) => ({ paymentId, items: items.sort((a, b) => a.seq - b.seq), payment: paymentById.get(paymentId) }))
    .sort((a, b) => (b.items[b.items.length - 1]?.seq || 0) - (a.items[a.items.length - 1]?.seq || 0));

  return (
    <section className="mt-page">
      <div className="mt-page-heading">
        <div><p className="mt-eyebrow">PAYMENT OVERSIGHT</p><h1>Fraud & review alerts</h1>
          <p className="mt-page-subtitle">Backend notices and customer responses for this session; an alert is evidence for review, not proof of fraud.</p></div>
        <span className="mt-badge neutral">{connection === "connected" ? `${notices.length} payment references` : "Unavailable"}</span>
      </div>
      {connection !== "connected" && <div className="mt-card mt-empty-state">Connect the shared gateway to receive synchronized notices. Historical batch alerts are intentionally not shown as new payments.</div>}
      {connection === "connected" && notices.length === 0 && (
        <div className="mt-card mt-empty-state">No review notices or customer responses have arrived in this session.</div>
      )}
      {notices.map(({ paymentId, items, payment }) => (
        <article className="mt-card mt-alert-card" key={paymentId}>
          <div className="mt-alert-header">
            <span className="mt-alert-icon" aria-hidden="true">!</span>
            <div className="mt-alert-title">
              <p className="mt-eyebrow">{payment ? payment.src_bank || "Bank unavailable" : "Payment reference"}</p>
              <h2>{payment ? paymentReference(payment) : "Payment reference unavailable"}</h2>
            </div>
            {payment && <strong className="mt-alert-amount">{formatRupees(payment.amount_paise)}</strong>}
          </div>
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
              <button type="button" className="mt-button secondary" onClick={() => onSelectPayment(payment.payment_id)}>
                Review payment evidence
              </button>
              {payment.context === "SCENARIO_REPLAY" ? (
                <button type="button" className="mt-text-button" onClick={() => onNavigate("/bank/investigate")}>Open matching scenario →</button>
              ) : (
                <span className="mt-muted-copy">No investigation link unless matching settled trace context is available.</span>
              )}
            </div>
          )}
          {payment?.payment_id && (
            <details className="mt-alert-assessment">
              <summary>Assessment details</summary>
              <AssessmentCard payment={payment} demoApi={demoApi} />
            </details>
          )}
        </article>
      ))}
    </section>
  );
}
