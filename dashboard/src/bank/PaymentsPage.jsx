import React, { useMemo, useState } from "react";
import AssessmentCard from "./AssessmentCard.jsx";
import {
  evidenceLabel,
  assessmentState,
  formatRupees,
  formatTimestamp,
  paymentReference,
  paymentStatus,
  uniquePayments,
} from "./bankModel.js";

const BANKS = ["All banks", "HDFC", "ICIC", "PYTM", "SBIN"];

function isScenario(payment) {
  return payment.context === "SCENARIO_REPLAY";
}

export default function PaymentsPage({
  connection,
  events,
  payments,
  selectedPayment,
  selectedPaymentId,
  onSelectPayment,
  onNavigate,
  session,
  demoApi,
}) {
  const [bankFilter, setBankFilter] = useState("All banks");
  const allPayments = uniquePayments(payments);
  const primaryPayments = allPayments.filter((payment) => payment.context === "PRIMARY_SYNTHETIC");
  const scenarioPayments = allPayments.filter(isScenario);
  const unclassifiedPayments = allPayments.filter((payment) => !payment.context);
  const filtered = useMemo(() => primaryPayments.filter((payment) => (
    bankFilter === "All banks" || payment.src_bank === bankFilter || payment.dst_bank === bankFilter
  )), [primaryPayments, bankFilter]);
  const scenarioEvents = events.filter((event) => event.context === "SCENARIO_REPLAY");

  function renderTable(items, scenario = false) {
    if (!items.length) return <div className="mt-empty-state">{scenario ? "No scenario payment records are available." : !session?.session_id ? "Pair a synthetic customer phone to create a demo session." : "No live payments match this filter."}</div>;
    return (
      <div className="mt-table-wrap">
        <table className="mt-table">
          <thead><tr><th>Transaction</th><th>From / to</th><th>Amount</th><th>Received</th><th>Status</th><th>Assessment</th><th>Evidence</th></tr></thead>
          <tbody>
            {items.map((payment) => (
              <tr key={payment.payment_id} className={selectedPaymentId === payment.payment_id ? "is-selected" : ""}>
                <td>
                  <button className="mt-reference-button" type="button" onClick={() => onSelectPayment(payment.payment_id)}>
                    {paymentReference(payment)}
                  </button>
                </td>
                <td><strong>{payment.src_bank || "Unavailable"}</strong><span className="mt-arrow" aria-hidden="true"> → </span><strong>{payment.dst_bank || "Unavailable"}</strong></td>
                <td className="mt-amount">{formatRupees(payment.amount_paise)}</td>
                <td>{formatTimestamp(payment.occurred_at || payment.created_at || payment.timestamp || payment.ts)}</td>
                <td><span className="mt-status-pill">{paymentStatus(payment.status)}</span></td>
                <td>{assessmentState(payment.assessment)}</td>
                <td>{evidenceLabel(payment.evidence_source)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <section className="mt-page">
      <div className="mt-page-heading">
        <div><p className="mt-eyebrow">SESSION ACTIVITY</p><h1>Live transactions</h1>
          <p className="mt-page-subtitle">One current row per payment from this demo session; refreshes reconcile rather than duplicate payments.</p></div>
        <span className={`mt-badge ${connection === "connected" ? "success" : "neutral"}`}><i />{connection === "connected" ? `${primaryPayments.length} payments` : "Feed unavailable"}</span>
      </div>

      <section className="mt-card">
        <div className="mt-section-heading">
          <div><p className="mt-eyebrow">PRIMARY SYNTHETIC SESSION</p><h2>Payments received</h2></div>
          <label className="mt-filter">Bank
            <select value={bankFilter} onChange={(event) => setBankFilter(event.target.value)}>
              {BANKS.map((bank) => <option key={bank}>{bank}</option>)}
            </select>
          </label>
        </div>
        {connection !== "connected"
          ? <div className="mt-empty-state">The shared gateway is disconnected. No historical alert queue is substituted for live payments.</div>
          : renderTable(filtered)}
        {connection === "connected" && unclassifiedPayments.length > 0 && (
          <details className="mt-context-details">
            <summary>{unclassifiedPayments.length} payment record(s) with unavailable context</summary>
            {renderTable(unclassifiedPayments)}
          </details>
        )}
      </section>

      {selectedPayment && (
        <div className="mt-selected-payment">
          <AssessmentCard payment={selectedPayment} demoApi={demoApi} sessionId={session?.session_id} />
          {selectedPayment.context === "PRIMARY_SYNTHETIC" && selectedPayment.status !== "SETTLED" && (
            <div className="mt-callout">
              <strong>Trace not available for this payment</strong>
              <span>This payment has not been confirmed as settled. Use the separate synthetic investigation scenarios for a fund trace.</span>
            </div>
          )}
          {selectedPayment.context === "PRIMARY_SYNTHETIC" && selectedPayment.status === "SETTLED" && (
            <div className="mt-callout">
              <strong>Trace not linked</strong>
              <span>No matching investigation context was returned for this payment, so no scenario trace is attached.</span>
            </div>
          )}
          {selectedPayment.context === "SCENARIO_REPLAY" && (
            <div className="mt-callout">
              <strong>Scenario payment · {selectedPayment.scenario_id || "Scenario unavailable"}</strong>
              <span>This synthetic ledger event is separate from mobile-origin payments.</span>
              <button type="button" className="mt-text-button" onClick={() => onNavigate("/bank/investigate")}>Open investigation →</button>
            </div>
          )}
        </div>
      )}

      {(scenarioPayments.length > 0 || scenarioEvents.length > 0) && (
        <section className="mt-card">
          <div className="mt-section-heading"><div><p className="mt-eyebrow">SEPARATE CONTEXT</p><h2>Synthetic investigation scenarios</h2></div></div>
          <p className="mt-muted-copy">These scenario ledger events are not combined with live payment activity.</p>
          {scenarioPayments.length > 0 && renderTable(scenarioPayments, true)}
          {scenarioEvents.length > 0 && (
            <ul className="mt-event-list">
              {scenarioEvents.map((event) => (
                <li key={`${event.session_id}:${event.seq}`}>
                  <span><strong>{event.scenario_id || "Scenario"}</strong> · {event.event_type.replaceAll("_", " ")}</span>
                  <small>{event.message || evidenceLabel(event.evidence_source)}</small>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="mt-button secondary" onClick={() => onNavigate("/bank/investigate")}>Open investigation</button>
        </section>
      )}
    </section>
  );
}
