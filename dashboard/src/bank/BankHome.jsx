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

const BANKS = ["HDFC", "ICIC", "PYTM", "SBIN"];

function statusesFrom(summary) {
  if (Array.isArray(summary?.banks)) return summary.banks;
  if (summary?.banks && typeof summary.banks === "object") {
    return Object.entries(summary.banks).map(([bank_code, status]) => ({ bank_code, ...status }));
  }
  return [];
}

function Metric({ label, value, note, icon }) {
  return (
    <article className="mt-metric-card">
      <span className={`mt-metric-icon ${icon}`} aria-hidden="true">{icon === "review" ? "!" : icon === "bank" ? "⌂" : icon === "investigate" ? "⌕" : "₹"}</span>
      <div><span className="mt-metric-label">{label}</span><strong>{value}</strong><small>{note}</small></div>
    </article>
  );
}

export default function BankHome({
  connection,
  operatorStatus,
  events,
  payments,
  selectedPayment,
  selectedPaymentId,
  onSelectPayment,
  onNavigate,
  session,
  bankSummary,
  demoApi,
}) {
  const sessionPayments = uniquePayments(payments).filter((payment) => payment.context === "PRIMARY_SYNTHETIC");
  const paymentIds = new Set(sessionPayments.map((payment) => payment.payment_id));
  const reviews = reviewEvents(events);
  const reviewCount = sessionPayments.filter(
    (p) => reviews.has(p.payment_id) || (Array.isArray(p.behavioural_rules) && p.behavioural_rules.length > 0) || p.customer_response?.response === "CONCERN"
  ).length;
  const openConcernCount = sessionPayments.filter((p) => p.concern_review_required).length;
  const bankRows = statusesFrom(bankSummary);
  const knownBanks = new Set(bankRows.map((row) => row.bank_code));
  const unmatchedBanks = BANKS.filter((bank) => !knownBanks.has(bank));
  const recent = [...sessionPayments].sort((a, b) => {
    const timeA = Date.parse(a.occurred_at || a.created_at || "") || Number(a.timestamp || a.ts) || 0;
    const timeB = Date.parse(b.occurred_at || b.created_at || "") || Number(b.timestamp || b.ts) || 0;
    return timeB - timeA;
  }).slice(0, 6);
  const cases = new Set(events
    .filter((event) => event.event_type === "CASE_UPDATED" && event.context === "SCENARIO_REPLAY")
    .map((event) => `${event.scenario_id}:${event.payment_id || event.event_id}`));

  return (
    <section className="mt-page">
      <div className="mt-page-heading">
        <div>
          <p className="mt-eyebrow">BANK OPERATIONS</p>
          <h1>Good day. Here’s your demo activity.</h1>
          <p className="mt-page-subtitle">
            Live payments and review notices from this synthetic session.
            {session?.session_id && <span className="mt-session-label">Session active</span>}
          </p>
        </div>
        <span className={`mt-badge ${connection === "connected" ? "success" : "neutral"}`}>
          <i />{connection === "connected"
            ? session?.session_id ? "Demo session active" : "Gateway connected · no session"
            : operatorStatus === "required" || operatorStatus === "signing-in" ? "Sign-in required" : "Gateway unavailable"}
        </span>
      </div>

      <div className="mt-metric-grid">
        <Metric label="Payments this session" value={session?.session_id ? sessionPayments.length : "—"} note={session?.session_id ? "Primary synthetic payments" : "Pair a phone to start a session"} icon="payments" />
        <Metric label="Needs review" value={session?.session_id ? reviewCount : "—"} note={session?.session_id ? (openConcernCount ? `${openConcernCount} customer concern(s) open` : "Model notices & behavioural rules") : "No active demo session"} icon="review" />
        <Metric label="Active investigations" value={connection === "connected" ? (cases.size || "0") : "—"} note={connection !== "connected" ? "Session data unavailable" : cases.size ? "Scenario case updates received" : "No case updates received"} icon="investigate" />
        <Metric label="Bank aggregates" value={bankRows.length ? `${bankRows.length} / ${BANKS.length}` : "Unavailable"} note="Aggregate backend status only" icon="bank" />
      </div>

      <div className="mt-content-grid">
        <section className="mt-card mt-recent-card">
          <div className="mt-section-heading">
            <div><p className="mt-eyebrow">SESSION ACTIVITY</p><h2>Recent transactions</h2></div>
            <button type="button" className="mt-text-button" onClick={() => onNavigate("/bank/payments")}>View all <span aria-hidden="true">→</span></button>
          </div>
          {connection !== "connected" && <div className="mt-empty-state">{operatorStatus === "required" || operatorStatus === "signing-in" ? "Sign in to load this session’s transaction feed." : "Connect the shared gateway to load this session’s transaction feed."}</div>}
          {connection === "connected" && !session?.session_id && <div className="mt-empty-state">No active demo session. Pair a synthetic customer phone to begin receiving payments.</div>}
          {connection === "connected" && session?.session_id && recent.length === 0 && <div className="mt-empty-state">No payments have been received in this demo session yet.</div>}
          {recent.length > 0 && (
            <div className="mt-transaction-list">
              {recent.map((payment) => (
                <button type="button" className={`mt-transaction-row ${selectedPaymentId === payment.payment_id ? "is-selected" : ""}`}
                  key={payment.payment_id} onClick={() => onSelectPayment(payment.payment_id)}>
                  <span className="mt-bank-avatar">{(payment.src_bank || "?").slice(0, 1)}</span>
                  <span className="mt-transaction-main">
                    <strong>{payment.src_bank || "Bank unavailable"} <span>to</span> {payment.dst_bank || "Bank unavailable"}</strong>
                    <small>{paymentReference(payment)} · {formatTimestamp(payment.occurred_at || payment.created_at || payment.timestamp || payment.ts)}</small>
                  </span>
                  <span className="mt-transaction-right">
                    <strong>{formatRupees(payment.amount_paise)}</strong>
                    <small>
                      {payment.concern_review_required
                        ? "Concern · review required"
                        : payment.gateway_review
                          ? `${paymentStatus(payment.status)} · Reviewed`
                          : Array.isArray(payment.behavioural_rules) && payment.behavioural_rules.length > 0
                            ? `${paymentStatus(payment.status)} · ${payment.behavioural_rules.length} rule(s)`
                            : paymentStatus(payment.status)}
                    </small>
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="mt-card mt-review-card">
          <div className="mt-section-heading">
            <div><p className="mt-eyebrow">BANK HEALTH</p><h2>Four-bank overview</h2></div>
          </div>
          {bankRows.map((bank) => (
            <div className="mt-bank-status-row" key={bank.bank_code}>
              <span className="mt-bank-avatar">{(bank.bank_code || "?").slice(0, 1)}</span>
              <div><strong>{bank.bank_code || "Bank unavailable"}</strong><small>Synthetic aggregate</small></div>
              <span className="mt-bank-tx-count">{Number.isSafeInteger(bank.transactions_count) ? bank.transactions_count.toLocaleString("en-IN") : "—"} txns</span>
            </div>
          ))}
          {unmatchedBanks.map((bank) => (
            <div className="mt-bank-status-row unavailable" key={bank}>
              <span className="mt-bank-avatar">{bank.slice(0, 1)}</span>
              <div><strong>{bank}</strong><small>Aggregate unavailable</small></div>
              <span className="mt-bank-tx-count">—</span>
            </div>
          ))}
          <p className="mt-card-footnote">These are bank-local synthetic aggregates, not online connectivity or customer balances.</p>
          <button type="button" className="mt-text-button" onClick={() => onNavigate("/bank/investigate")}>
            Open investigation workspace <span aria-hidden="true">→</span>
          </button>
        </section>
      </div>

      {selectedPayment && (
        <AssessmentCard payment={selectedPayment} demoApi={demoApi} sessionId={session?.session_id} />
      )}

      {events.some((event) => event.context === "SCENARIO_REPLAY") && (
        <section className="mt-scenario-notice">
          <strong>Separate synthetic investigation activity</strong>
          <span>Scenario events are kept separate from live mobile-origin payments.</span>
          <button type="button" className="mt-text-button" onClick={() => onNavigate("/bank/investigate")}>View scenarios →</button>
        </section>
      )}
      {!session && connection === "connected" && (
        <p className="mt-card-footnote">Session identity is not available from the gateway response.</p>
      )}
      {sessionPayments.some((payment) => payment.evidence_source) && (
        <p className="mt-card-footnote">Evidence labels are returned by the shared gateway, for example {evidenceLabel(sessionPayments.find((payment) => payment.evidence_source)?.evidence_source)}.</p>
      )}
    </section>
  );
}
