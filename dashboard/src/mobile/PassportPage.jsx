import React, { useEffect, useMemo, useState } from "react";
import {
  DemoApiError,
  createDemoApiClient,
  formatPaiseToInr,
  generateOperationId,
} from "../shared/demoApi.js";
import "./mobile.css";

const customerClient = createDemoApiClient({ actorHint: "customer" });

function statusBadgeInfo(status) {
  switch (status) {
    case "VALIDATED_PENDING_PROCESSING":
      return { cls: "pending", icon: "⏳", text: "Accepted — Pending Review" };
    case "SETTLED":
      return { cls: "ok", icon: "✓", text: "Settled" };
    case "RESERVED":
    case "HELD":
      return { cls: "warn", icon: "🛡", text: "Money Reserved at Sender" };
    case "RELEASED":
      return { cls: "ok", icon: "✓", text: "Released" };
    case "REJECTED":
      return { cls: "err", icon: "✕", text: "Rejected by Core Bank" };
    default:
      return { cls: "pending", icon: "•", text: status || "Checking Payment" };
  }
}

const EVENT_LABELS = {
  PAYMENT_REQUESTED: "Payment Requested",
  PAYMENT_ACCEPTED: "Accepted by Bank Core",
  PAYMENT_REJECTED: "Rejected by Bank Core",
  ASSESSMENT_AVAILABLE: "Bank-Local ML Assessment Recorded",
  ASSESSMENT_UNAVAILABLE: "Assessment Evidence Unavailable",
  REVIEW_NOTICE: "Review Notice Issued",
  BEHAVIOURAL_RULE_ALERT: "Behavioural Monitoring Rule Triggered",
  CUSTOMER_RESPONSE: "Customer Response Logged",
  BANK_REVIEW_UPDATED: "Bank Review Disposition Recorded",
  LEDGER_CONFIRMED: "Ledger Update Confirmed",
};

/**
 * Money Passport: customer-facing payment lifecycle, assessment summary, and synthetic receipt.
 */
export default function PassportPage({
  sessionId = null,
  selectedPaymentId = null,
  paymentDetail: preloadedDetail = null,
  onBack = null,
  onSelectPayment = null,
  onResponseSubmitted = null,
} = {}) {
  const [detail, setDetail] = useState(preloadedDetail);
  const [payments, setPayments] = useState([]);
  const [loading, setLoading] = useState(!preloadedDetail);
  const [error, setError] = useState(null);
  const [respBusy, setRespBusy] = useState(false);
  const [respMessage, setRespMessage] = useState(null);

  const activePaymentId = selectedPaymentId || (detail && detail.payment_id) || null;

  async function refreshPassport() {
    setError(null);
    if (!activePaymentId) {
      setLoading(true);
      try {
        const payList = await customerClient.getPayments(sessionId);
        const list = Array.isArray(payList?.payments) ? payList.payments : [];
        setPayments(list);
        if (list.length > 0 && !activePaymentId) {
          const first = await customerClient.getPayment(list[0].payment_id, { sessionId });
          setDetail(first);
        } else {
          setDetail(null);
        }
      } catch (err) {
        setError(err instanceof DemoApiError ? err.message : String(err));
      } finally {
        setLoading(false);
      }
      return;
    }

    setLoading(true);
    try {
      const next = await customerClient.getPayment(activePaymentId, { sessionId });
      setDetail(next);
    } catch (err) {
      setError(err instanceof DemoApiError ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (preloadedDetail && preloadedDetail.payment_id === selectedPaymentId) {
      setDetail(preloadedDetail);
      setLoading(false);
      return;
    }
    refreshPassport();
  }, [selectedPaymentId, sessionId]);

  const paymentEvents = useMemo(() => {
    if (!detail || !Array.isArray(detail.events)) return [];
    const targetId = detail.payment_id;
    return detail.events
      .filter((ev) => ev && ev.payment_id === targetId && EVENT_LABELS[ev.event_type])
      .sort((a, b) => a.seq - b.seq);
  }, [detail]);

  async function handleCustomerResponse(choice) {
    if (!detail || respBusy) return;
    setRespBusy(true);
    setRespMessage(null);
    setError(null);
    try {
      const opId = generateOperationId();
      const res = await customerClient.submitCustomerResponse(detail.payment_id, {
        response: choice,
        operationId: opId,
      });
      setRespMessage(
        choice === "RECOGNIZED"
          ? "Recorded: You recognized this payment (gateway report only; does not settle or modify ledger)."
          : "Recorded: Concern reported to bank operator (gateway report only; no automatic freeze)."
      );
      await refreshPassport();
      if (typeof onResponseSubmitted === "function") {
        onResponseSubmitted(res);
      }
    } catch (err) {
      setError(err instanceof DemoApiError ? err.message : String(err));
    } finally {
      setRespBusy(false);
    }
  }

  return (
    <div className="mp-root">
      <div className="mp-shell">
        <div className="mp-topbar">
          <div className="mp-brand-row">
            <div className="mp-brand">
              <div className="mp-logo">M</div>
              <div>
                <h1 className="mp-h1">Money Passport</h1>
              </div>
            </div>
            <span className="mp-demo-pill">SYNTHETIC RECEIPT</span>
          </div>
          <div className="mp-persona-meta">
            Verified payment lifecycle from gateway & core responses only.
          </div>
        </div>

        {onBack && (
          <button
            type="button"
            className="mp-btn mp-btn-secondary"
            style={{ marginBottom: 12 }}
            onClick={onBack}
          >
            ← Back to MulePay
          </button>
        )}

        {error && <div className="mp-banner err">{error}</div>}
        {respMessage && <div className="mp-banner ok">{respMessage}</div>}

        {loading && (
          <div className="mp-card">
            <p className="mp-subtext">Loading Money Passport…</p>
          </div>
        )}

        {!loading && !detail && (
          <div className="mp-card">
            <h2 className="mp-h2">No Payment Yet</h2>
            <p className="mp-subtext">
              Submit a synthetic payment in MulePay to view its confirmed status, reference,
              ML assessment state, and chronological lifecycle events here.
            </p>
            {payments.length > 0 && onSelectPayment && (
              <div style={{ marginTop: 12 }}>
                {payments.map((p) => (
                  <button
                    key={p.payment_id}
                    type="button"
                    className="mp-history-item"
                    onClick={() => onSelectPayment(p.payment_id)}
                  >
                    <div>
                      <strong>{p.recipient_name || p.dst_bank}</strong>
                      <div className="mp-subtext">{p.txn_id || p.payment_id}</div>
                    </div>
                    <strong>{formatPaiseToInr(p.amount_paise)}</strong>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {!loading && detail && (
          <>
            <div className="mp-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span className="mp-label" style={{ margin: 0 }}>Synthetic Receipt</span>
                <span className={`mp-status-pill ${statusBadgeInfo(detail.status).cls}`}>
                  <span>{statusBadgeInfo(detail.status).icon}</span>
                  <span>{statusBadgeInfo(detail.status).text}</span>
                </span>
              </div>

              <div className="mp-amount-hero">{formatPaiseToInr(detail.amount_paise)}</div>
              <p className="mp-subtext" style={{ marginBottom: 10 }}>
                {detail.status === "VALIDATED_PENDING_PROCESSING"
                  ? "Accepted by bank core for review. Balances are not settled in this step."
                  : detail.status_label}
              </p>

              <div className="mp-kv-row">
                <span className="mp-kv-key">Core Reference</span>
                <span className="mp-kv-val mp-mono">{detail.txn_id || "—"}</span>
              </div>
              <div className="mp-kv-row">
                <span className="mp-kv-key">Passport ID</span>
                <span className="mp-kv-val mp-mono">{detail.payment_id}</span>
              </div>
              <div className="mp-kv-row">
                <span className="mp-kv-key">From</span>
                <span className="mp-kv-val">{detail.sender_name || detail.src_bank} ({detail.src_bank})</span>
              </div>
              <div className="mp-kv-row">
                <span className="mp-kv-key">To</span>
                <span className="mp-kv-val">{detail.recipient_name || detail.dst_bank} ({detail.dst_bank})</span>
              </div>
              <div className="mp-kv-row">
                <span className="mp-kv-key">Recorded At</span>
                <span className="mp-kv-val">{detail.created_at}</span>
              </div>
              <div className="mp-kv-row">
                <span className="mp-kv-key">Context</span>
                <span className="mp-kv-val">{detail.context || "PRIMARY_SYNTHETIC"}</span>
              </div>
            </div>

            {detail.assessment && (
              <div className="mp-card">
                <h2 className="mp-h2">Bank-Local ML Assessment</h2>
                {detail.assessment.available ? (
                  <>
                    <div className={`mp-banner ${detail.assessment.risk_score >= 0.4 ? "warn" : "info"}`}>
                      {detail.assessment.risk_score >= 0.4
                        ? "Elevated review priority — uncalibrated model score, not confirmed fraud."
                        : detail.assessment.assessment_incomplete
                          ? "Partial local bank assessment only (graph/cross-bank evidence incomplete)."
                          : "Local model assessment recorded."}
                    </div>
                    <div className="mp-kv-row">
                      <span className="mp-kv-key">Uncalibrated Score</span>
                      <span className="mp-kv-val">
                        {typeof detail.assessment.risk_score === "number"
                          ? detail.assessment.risk_score.toFixed(4)
                          : "Unavailable"}
                      </span>
                    </div>
                    <div className="mp-kv-row">
                      <span className="mp-kv-key">History Count</span>
                      <span className="mp-kv-val">{detail.assessment.history_count ?? "—"} completed txns</span>
                    </div>
                    <div className="mp-kv-row">
                      <span className="mp-kv-key">Feature Coverage</span>
                      <span className="mp-kv-val">
                        {typeof detail.assessment.feature_coverage === "number"
                          ? `${Math.round(detail.assessment.feature_coverage * 100)}%`
                          : "—"}
                      </span>
                    </div>
                    {Array.isArray(detail.assessment.approved_reason_codes) &&
                      detail.assessment.approved_reason_codes.length > 0 && (
                        <div style={{ marginTop: 10 }}>
                          <span className="mp-label">Key Factors</span>
                          {detail.assessment.approved_reason_codes.map((rc, idx) => (
                            <div key={rc.code || idx} className="mp-subtext">
                              • <strong>{rc.label || rc.code}</strong>
                            </div>
                          ))}
                        </div>
                      )}
                  </>
                ) : (
                  <div className="mp-banner warn">
                    <strong>Not enough information yet</strong> ({detail.assessment.unavailable_reason || "unavailable"}).
                    Missing evidence is not treated as zero risk.
                  </div>
                )}
              </div>
            )}

            {detail.review_notice && (
              <div className="mp-card">
                <h2 className="mp-h2">Review Notice & Customer Response</h2>
                <div className={`mp-banner ${detail.review_notice.severity === "REVIEW" ? "warn" : "info"}`}>
                  {detail.review_notice.message}
                </div>

                {detail.customer_response ? (
                  <div className="mp-banner ok" style={{ marginBottom: 0 }}>
                    <strong>Your Response:</strong>{" "}
                    {detail.customer_response.response === "RECOGNIZED"
                      ? "I recognize this payment"
                      : "I reported a concern"}
                    <div className="mp-subtext">
                      Gateway report only ({detail.customer_response.responded_at}) — does not release or freeze funds.
                    </div>
                  </div>
                ) : (
                  <div className="mp-btn-row">
                    <button
                      type="button"
                      className="mp-btn mp-btn-primary"
                      disabled={respBusy}
                      onClick={() => handleCustomerResponse("RECOGNIZED")}
                    >
                      ✓ I recognize this
                    </button>
                    <button
                      type="button"
                      className="mp-btn mp-btn-warn"
                      disabled={respBusy}
                      onClick={() => handleCustomerResponse("CONCERN")}
                    >
                      ⚠ I have a concern
                    </button>
                  </div>
                )}

                {detail.gateway_review && (
                  <div className="mp-banner info" style={{ marginTop: 10, marginBottom: 0 }} role="status">
                    <strong>Bank Review Status:</strong> {detail.gateway_review.status_label || detail.gateway_review.status}
                    <div className="mp-subtext">
                      Reviewed at {detail.gateway_review.reviewed_at}
                      {detail.gateway_review.note ? ` · "${detail.gateway_review.note}"` : ""}
                      {" · "}Gateway review record only (payment remains pending; no core hold, reversal, or settlement applied).
                    </div>
                  </div>
                )}
              </div>
            )}

            {Array.isArray(detail.behavioural_rules) && detail.behavioural_rules.length > 0 && (
              <div className="mp-card">
                <h2 className="mp-h2">Behavioural Monitoring (Rule-Based)</h2>
                <div className="mp-banner warn">
                  Gateway review recommendation(s) separate from ML model evidence — not proof of fraud or freeze authorization.
                </div>
                {detail.behavioural_rules.map((r, idx) => (
                  <div key={`${r.rule_id}-${idx}`} className="mp-subtext" style={{ marginBottom: 6 }}>
                    • <strong>{r.rule_name}:</strong> {r.message}
                  </div>
                ))}
              </div>
            )}

            <div className="mp-card">
              <h2 className="mp-h2">Lifecycle Timeline</h2>
              {paymentEvents.length === 0 ? (
                <p className="mp-subtext">No lifecycle events recorded yet for this payment.</p>
              ) : (
                <ul className="mp-timeline">
                  {paymentEvents.map((ev) => (
                    <li key={`${ev.session_id}:${ev.seq}`} className="mp-timeline-item">
                      <div style={{ fontWeight: 700, fontSize: 14 }}>
                        {EVENT_LABELS[ev.event_type] || ev.event_type}
                      </div>
                      <div className="mp-subtext">{ev.message}</div>
                      <div className="mp-subtext mp-mono">
                        #{ev.seq} · {ev.evidence_source} · {ev.occurred_at}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
