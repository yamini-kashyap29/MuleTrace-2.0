import React, { useEffect, useMemo, useState } from "react";
import {
  DemoApiError,
  createDemoApiClient,
  createEventPoller,
  formatPaiseToInr,
  generateOperationId,
  rupeesToPaise,
} from "../shared/demoApi.js";
import PairScreen from "./PairScreen.jsx";
import PassportPage from "./PassportPage.jsx";
import "./mobile.css";

const customerClient = createDemoApiClient({ actorHint: "customer" });
const QUICK_AMOUNTS_INR = [500, 1500, 5000, 15000];

function initials(name = "M") {
  const parts = String(name).trim().split(/\s+/);
  return ((parts[0]?.[0] || "") + (parts[1]?.[0] || "")).toUpperCase() || "M";
}

function statusPill(status) {
  if (status === "VALIDATED_PENDING_PROCESSING") {
    return { cls: "pending", label: "⏳ Pending review" };
  }
  if (status === "REJECTED") {
    return { cls: "err", label: "✕ Rejected" };
  }
  if (status === "RESERVED" || status === "HELD") {
    return { cls: "warn", label: "🛡 Reserved" };
  }
  return { cls: "ok", label: `✓ ${status}` };
}

/**
 * Complete MulePay mobile experience:
 * Pair -> Home -> Select Recipient -> Enter Amount -> Review -> Confirm -> Result -> Money Passport.
 */
export default function PaymentPage({
  sessionId: initialSessionId = null,
  initialView = "home",
  initialPassportId = null,
  onOpenPassport = null,
} = {}) {
  const [session, setSession] = useState(null);
  const [payments, setPayments] = useState([]);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [syncError, setSyncError] = useState(null);
  const [expiredMsg, setExpiredMsg] = useState(null);

  // Navigation within mobile flow: home | recipient | amount | review | processing | result | passport
  const [step, setStep] = useState(initialPassportId ? "passport" : initialView);
  const [passportId, setPassportId] = useState(initialPassportId);

  // Draft payment state
  const [selectedRecipient, setSelectedRecipient] = useState(null);
  const [amountInput, setAmountInput] = useState("1500");
  const [amountError, setAmountError] = useState(null);
  const [pendingOpId, setPendingOpId] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [noticeBusyId, setNoticeBusyId] = useState(null);

  async function loadInitialState() {
    setLoading(true);
    setSyncError(null);
    setExpiredMsg(null);
    try {
      const [sess, payData] = await Promise.all([
        customerClient.getSession(initialSessionId),
        customerClient.getPayments(initialSessionId),
      ]);
      setSession(sess);
      setPayments(Array.isArray(payData?.payments) ? payData.payments : []);
    } catch (err) {
      setSession(null);
      if (err instanceof DemoApiError && err.status !== 401) {
        setSyncError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadInitialState();
  }, [initialSessionId]);

  useEffect(() => {
    if (initialPassportId) {
      setPassportId(initialPassportId);
      setStep("passport");
    }
  }, [initialPassportId]);

  useEffect(() => {
    if (!session || !session.session_id) return undefined;
    const poller = createEventPoller({
      client: customerClient,
      intervalMs: 1800,
      sessionId: session.session_id,
      actor: "customer",
      onEvents: (allEvents) => setEvents(allEvents),
      onReconcile: ({ session: nextSess, payments: nextPays }) => {
        if (nextSess) setSession(nextSess);
        if (nextPays && Array.isArray(nextPays.payments)) setPayments(nextPays.payments);
        setSyncError(null);
      },
      onError: (err) => setSyncError(err.message),
      onExpired: (err) => {
        setSession(null);
        setExpiredMsg(err.message || "Your demo session expired or was reset.");
      },
    });
    poller.start();
    return () => poller.stop();
  }, [session?.session_id]);

  const activeNotifications = useMemo(
    () =>
      payments.filter(
        (p) => p && p.review_notice && !p.customer_response && p.status !== "REJECTED"
      ),
    [payments]
  );

  function openPassportView(paymentId) {
    if (typeof onOpenPassport === "function") {
      onOpenPassport(paymentId);
      return;
    }
    setPassportId(paymentId);
    setStep("passport");
  }

  function startNewPayment() {
    setSelectedRecipient(null);
    setAmountInput("1500");
    setAmountError(null);
    setPendingOpId(null);
    setSubmitError(null);
    setLastResult(null);
    setStep("recipient");
  }

  function proceedToReview() {
    const paise = rupeesToPaise(amountInput);
    if (paise === null) {
      setAmountError("Enter an amount between ₹1.00 and ₹5,00,000.00 (up to 2 decimals).");
      return;
    }
    setAmountError(null);
    setPendingOpId(generateOperationId());
    setSubmitError(null);
    setStep("review");
  }

  async function confirmPayment({ reuseOpId = false } = {}) {
    if (submitting || !selectedRecipient) return;
    const paise = rupeesToPaise(amountInput);
    if (paise === null) return;

    const opId = reuseOpId && pendingOpId ? pendingOpId : (pendingOpId || generateOperationId());
    setPendingOpId(opId);
    setSubmitting(true);
    setSubmitError(null);
    setStep("processing");

    try {
      const result = await customerClient.submitPayment({
        recipientId: selectedRecipient.id,
        amountPaise: paise,
        operationId: opId,
      });
      setLastResult(result);
      const payData = await customerClient.getPayments(session?.session_id);
      if (Array.isArray(payData?.payments)) setPayments(payData.payments);
      setStep("result");
    } catch (err) {
      const apiErr = err instanceof DemoApiError
        ? err
        : new DemoApiError({ message: String(err), retryable: true });
      setSubmitError(apiErr);
      if (apiErr.code === "ERR_CORE_TIMEOUT" || apiErr.retryable) {
        setStep("result");
      } else {
        const payData = await customerClient.getPayments(session?.session_id).catch(() => null);
        if (Array.isArray(payData?.payments)) setPayments(payData.payments);
        setStep("result");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function quickRespond(paymentId, choice) {
    if (noticeBusyId) return;
    setNoticeBusyId(paymentId);
    try {
      await customerClient.submitCustomerResponse(paymentId, {
        response: choice,
        operationId: generateOperationId(),
      });
      const payData = await customerClient.getPayments(session?.session_id);
      if (Array.isArray(payData?.payments)) setPayments(payData.payments);
    } catch (err) {
      setSyncError(err instanceof DemoApiError ? err.message : String(err));
    } finally {
      setNoticeBusyId(null);
    }
  }

  if (loading) {
    return (
      <div className="mp-root">
        <div className="mp-shell">
          <div className="mp-card">Checking paired demo session…</div>
        </div>
      </div>
    );
  }

  if (!session) {
    return (
      <>
        {expiredMsg && (
          <div className="mp-root" style={{ minHeight: "auto" }}>
            <div className="mp-shell" style={{ paddingBottom: 0 }}>
              <div className="mp-banner warn">{expiredMsg}</div>
            </div>
          </div>
        )}
        <PairScreen onPaired={() => loadInitialState()} />
      </>
    );
  }

  if (step === "passport") {
    return (
      <PassportPage
        sessionId={session.session_id}
        selectedPaymentId={passportId}
        onBack={() => setStep("home")}
        onSelectPayment={(pid) => setPassportId(pid)}
        onResponseSubmitted={() => loadInitialState()}
      />
    );
  }

  const persona = session.active_persona;
  const recipients = Array.isArray(session.recipients) ? session.recipients : [];
  const parsedPaise = rupeesToPaise(amountInput);

  return (
    <div className="mp-root">
      <div className="mp-shell">
        <div className="mp-topbar">
          <div className="mp-brand-row">
            <div className="mp-brand">
              <div className="mp-logo">M</div>
              <div>
                <h1 className="mp-h1">MulePay</h1>
              </div>
            </div>
            <span className="mp-demo-pill">SYNTHETIC DEMO</span>
          </div>
          <div className="mp-persona-meta">Signed in as</div>
          <div className="mp-persona-name">{persona ? persona.display_name : "Synthetic Payer"}</div>
          <div className="mp-persona-meta" style={{ marginTop: 4 }}>
            Session <span className="mp-mono">{session.session_id.slice(0, 14)}…</span> · {events.length} events synced
          </div>
        </div>

        <div className="mp-nav-bar">
          <button
            type="button"
            className={`mp-nav-tab ${step !== "passport" ? "active" : ""}`}
            onClick={() => setStep("home")}
          >
            Pay & Notices
          </button>
          <button
            type="button"
            className="mp-nav-tab"
            onClick={() => openPassportView(payments[0]?.payment_id || null)}
          >
            Money Passport ({payments.length})
          </button>
        </div>

        {syncError && <div className="mp-banner warn">{syncError}</div>}

        {step === "home" && (
          <>
            <div className="mp-card">
              <h2 className="mp-h2">Synthetic UPI-Style Transfer</h2>
              <p className="mp-subtext" style={{ marginBottom: 12 }}>
                Every payment is signed server-side and assessed by the bank-local XGBoost model.
                No real money, PIN, or live bank balance is used.
              </p>
              <button type="button" className="mp-btn mp-btn-primary" onClick={startNewPayment}>
                Send Synthetic Payment →
              </button>
            </div>

            {activeNotifications.length > 0 && (
              <div className="mp-card">
                <h2 className="mp-h2">Review Notifications ({activeNotifications.length})</h2>
                {activeNotifications.map((item) => (
                  <div
                    key={item.payment_id}
                    style={{ borderTop: "1px solid #f1f5f9", paddingTop: 10, marginTop: 10 }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong>{formatPaiseToInr(item.amount_paise)} · {item.recipient_name}</strong>
                      <span className="mp-bank-badge">{item.dst_bank}</span>
                    </div>
                    <div className="mp-subtext mp-mono">Ref: {item.txn_id}</div>
                    <div className={`mp-banner ${item.review_notice.severity === "REVIEW" ? "warn" : "info"}`} style={{ marginTop: 8 }}>
                      {item.review_notice.message}
                    </div>
                    <div className="mp-btn-row">
                      <button
                        type="button"
                        className="mp-btn mp-btn-primary"
                        disabled={noticeBusyId === item.payment_id}
                        onClick={() => quickRespond(item.payment_id, "RECOGNIZED")}
                      >
                        ✓ Recognize
                      </button>
                      <button
                        type="button"
                        className="mp-btn mp-btn-warn"
                        disabled={noticeBusyId === item.payment_id}
                        onClick={() => quickRespond(item.payment_id, "CONCERN")}
                      >
                        ⚠ Report Concern
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="mp-card">
              <h2 className="mp-h2">Recent Payments</h2>
              {payments.length === 0 ? (
                <p className="mp-subtext">
                  No payments submitted in this session yet. Tap “Send Synthetic Payment” above to start.
                </p>
              ) : (
                payments.map((p) => {
                  const pill = statusPill(p.status);
                  return (
                    <button
                      key={p.payment_id}
                      type="button"
                      className="mp-history-item"
                      onClick={() => openPassportView(p.payment_id)}
                    >
                      <div>
                        <div style={{ fontWeight: 700 }}>{p.recipient_name || p.dst_bank}</div>
                        <div className="mp-subtext">
                          {p.src_bank} → {p.dst_bank} · <span className="mp-mono">{p.txn_id}</span>
                        </div>
                        <div style={{ marginTop: 4, display: "flex", flexWrap: "wrap", gap: 6 }}>
                          <span className={`mp-status-pill ${pill.cls}`}>{pill.label}</span>
                          {p.gateway_review && (
                            <span className="mp-status-pill ok">✓ {p.gateway_review.status}</span>
                          )}
                          {!p.gateway_review && p.customer_response?.response === "CONCERN" && (
                            <span className="mp-status-pill warn">⚠ Concern Logged</span>
                          )}
                        </div>
                      </div>
                      <div style={{ textAlign: "right" }}>
                        <div style={{ fontWeight: 800, fontSize: 16 }}>
                          {formatPaiseToInr(p.amount_paise)}
                        </div>
                        <div className="mp-subtext">Passport →</div>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </>
        )}

        {step === "recipient" && (
          <div className="mp-card">
            <h2 className="mp-h2">1. Select Recipient</h2>
            <p className="mp-subtext" style={{ marginBottom: 12 }}>
              Choose an allowlisted synthetic recipient.
            </p>
            {recipients.map((rcpt) => (
              <button
                key={rcpt.id}
                type="button"
                className="mp-recipient-btn"
                onClick={() => {
                  setSelectedRecipient(rcpt);
                  setStep("amount");
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <div className="mp-avatar">{initials(rcpt.display_name)}</div>
                  <div>
                    <div style={{ fontWeight: 700 }}>{rcpt.display_name}</div>
                    <div className="mp-subtext" style={{ textTransform: "capitalize" }}>
                      {rcpt.kind} synthetic account
                    </div>
                  </div>
                </div>
                <span className="mp-bank-badge">{rcpt.bank}</span>
              </button>
            ))}
            <button
              type="button"
              className="mp-btn mp-btn-secondary"
              style={{ marginTop: 6 }}
              onClick={() => setStep("home")}
            >
              Cancel
            </button>
          </div>
        )}

        {step === "amount" && selectedRecipient && (
          <div className="mp-card">
            <h2 className="mp-h2">2. Enter Amount</h2>
            <p className="mp-subtext" style={{ marginBottom: 12 }}>
              Paying <strong>{selectedRecipient.display_name}</strong> ({selectedRecipient.bank})
            </p>

            <label htmlFor="mp-amount-input" className="mp-label">Amount in Rupees (INR)</label>
            <div className="mp-amount-input-wrap">
              <span className="mp-rupee-prefix">₹</span>
              <input
                id="mp-amount-input"
                className="mp-amount-input"
                type="text"
                inputMode="decimal"
                value={amountInput}
                onChange={(e) => {
                  setAmountInput(e.target.value);
                  setAmountError(null);
                }}
                placeholder="1500"
              />
            </div>

            <div className="mp-chips">
              {QUICK_AMOUNTS_INR.map((amt) => (
                <button
                  key={amt}
                  type="button"
                  className={`mp-chip ${amountInput === String(amt) ? "active" : ""}`}
                  onClick={() => {
                    setAmountInput(String(amt));
                    setAmountError(null);
                  }}
                >
                  ₹{amt.toLocaleString("en-IN")}
                </button>
              ))}
            </div>

            {amountError && <div className="mp-banner err">{amountError}</div>}

            <div className="mp-btn-row">
              <button type="button" className="mp-btn mp-btn-secondary" onClick={() => setStep("recipient")}>
                ← Recipient
              </button>
              <button type="button" className="mp-btn mp-btn-primary" onClick={proceedToReview}>
                Review →
              </button>
            </div>
          </div>
        )}

        {step === "review" && selectedRecipient && parsedPaise !== null && (
          <div className="mp-card">
            <h2 className="mp-h2">3. Review Synthetic Payment</h2>
            <div className="mp-amount-hero">{formatPaiseToInr(parsedPaise)}</div>
            <div className="mp-kv-row">
              <span className="mp-kv-key">From Payer</span>
              <span className="mp-kv-val">{persona?.display_name}</span>
            </div>
            <div className="mp-kv-row">
              <span className="mp-kv-key">To Recipient</span>
              <span className="mp-kv-val">{selectedRecipient.display_name}</span>
            </div>
            <div className="mp-kv-row">
              <span className="mp-kv-key">Bank Route</span>
              <span className="mp-kv-val">{persona?.bank} → {selectedRecipient.bank}</span>
            </div>
            <div className="mp-kv-row">
              <span className="mp-kv-key">Channel</span>
              <span className="mp-kv-val">Synthetic UPI (Server HMAC)</span>
            </div>

            <div className="mp-banner info" style={{ marginTop: 12 }}>
              No PIN required. Gateway will sign and forward this request to the bank core backend.
            </div>

            <div className="mp-btn-row">
              <button
                type="button"
                className="mp-btn mp-btn-secondary"
                disabled={submitting}
                onClick={() => setStep("amount")}
              >
                ← Edit Amount
              </button>
              <button
                type="button"
                className="mp-btn mp-btn-primary"
                disabled={submitting}
                onClick={() => confirmPayment({ reuseOpId: true })}
              >
                Confirm & Send
              </button>
            </div>
          </div>
        )}

        {step === "processing" && (
          <div className="mp-card">
            <h2 className="mp-h2">Submitting to Bank Core…</h2>
            <p className="mp-subtext">
              Signing synthetic transaction with bank HMAC and requesting local XGBoost assessment.
              Do not refresh; duplicate clicks are blocked.
            </p>
          </div>
        )}

        {step === "result" && (
          <div className="mp-card">
            {submitError && !lastResult && (
              <>
                <h2 className="mp-h2">
                  {submitError.code === "ERR_CORE_TIMEOUT"
                    ? "Connection Timed Out — Reconcile Safely"
                    : "Payment Not Accepted"}
                </h2>
                <div className={`mp-banner ${submitError.retryable ? "warn" : "err"}`}>
                  <strong>{submitError.code}:</strong> {submitError.message}
                </div>
                {submitError.retryable ? (
                  <div className="mp-btn-row">
                    <button
                      type="button"
                      className="mp-btn mp-btn-primary"
                      disabled={submitting}
                      onClick={() => confirmPayment({ reuseOpId: true })}
                    >
                      Retry Safely (Same ID)
                    </button>
                    <button
                      type="button"
                      className="mp-btn mp-btn-secondary"
                      onClick={() => setStep("home")}
                    >
                      Back Home
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="mp-btn mp-btn-secondary"
                    onClick={() => setStep("home")}
                  >
                    Back to MulePay
                  </button>
                )}
              </>
            )}

            {lastResult && (
              <>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <h2 className="mp-h2" style={{ margin: 0 }}>Backend Result</h2>
                  <span className={`mp-status-pill ${statusPill(lastResult.status).cls}`}>
                    {statusPill(lastResult.status).label}
                  </span>
                </div>
                <div className="mp-amount-hero">{formatPaiseToInr(lastResult.amount_paise)}</div>
                <div className="mp-banner info">
                  Status: <strong>{lastResult.status}</strong>. Accepted by core banking ingestion for
                  review — not settled or debited yet.
                </div>
                <div className="mp-kv-row">
                  <span className="mp-kv-key">Transaction Reference</span>
                  <span className="mp-kv-val mp-mono">{lastResult.txn_id}</span>
                </div>
                <div className="mp-kv-row">
                  <span className="mp-kv-key">Recipient</span>
                  <span className="mp-kv-val">{lastResult.recipient_name}</span>
                </div>
                {lastResult.assessment && (
                  <div className="mp-kv-row">
                    <span className="mp-kv-key">ML Assessment</span>
                    <span className="mp-kv-val">
                      {lastResult.assessment.available
                        ? `Score ${Number(lastResult.assessment.risk_score).toFixed(3)} (uncalibrated)`
                        : `Unavailable (${lastResult.assessment.unavailable_reason || "low history"})`}
                    </span>
                  </div>
                )}

                <div className="mp-btn-row">
                  <button
                    type="button"
                    className="mp-btn mp-btn-navy"
                    onClick={() => openPassportView(lastResult.payment_id)}
                  >
                    Money Passport →
                  </button>
                  <button
                    type="button"
                    className="mp-btn mp-btn-secondary"
                    onClick={() => setStep("home")}
                  >
                    Done
                  </button>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
