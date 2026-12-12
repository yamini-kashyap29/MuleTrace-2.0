import test from "node:test";
import assert from "node:assert/strict";
import {
  assessmentScore,
  assessmentState,
  evidenceLabel,
  formatNumber,
  formatRupees,
  paymentStatus,
  reasonDescription,
  reviewEvents,
  uniquePayments,
} from "../src/bank/bankModel.js";

test("formats integer paise and refuses unsafe monetary values", () => {
  assert.equal(formatRupees(123456), "₹1,234.56");
  assert.equal(formatRupees(0), "₹0.00");
  assert.equal(formatRupees(-1), "Unavailable");
  assert.equal(formatRupees(Number.MAX_SAFE_INTEGER + 1), "Unavailable");
});

test("keeps pending payment status distinct from settlement", () => {
  assert.equal(paymentStatus("VALIDATED_PENDING_PROCESSING"), "Accepted · processing pending");
  assert.equal(paymentStatus("SETTLED"), "Settled");
  assert.equal(paymentStatus(null), "Status unavailable");
});

test("assessment state distinguishes unavailable and incomplete model evidence", () => {
  assert.equal(assessmentState(null), "Evidence unavailable");
  assert.equal(assessmentState({ available: false, risk_score: null }), "Evidence unavailable");
  assert.equal(assessmentState({ available: true, assessment_incomplete: true }), "More evidence needed");
  assert.equal(assessmentState({ available: true, assessment_incomplete: false }), "Assessment available");
  assert.equal(assessmentState({ available: true }), "Completeness unavailable");
  assert.equal(assessmentScore({ risk_score: 0.73 }), 0.73);
  assert.equal(assessmentScore({ risk_score: null }), null);
});

test("explains only approved reason codes and labels provenance explicitly", () => {
  assert.equal(reasonDescription({ code: "RAPID_FORWARDING" }), "Money was transferred onward unusually quickly.");
  assert.equal(reasonDescription({ code: "UNRECOGNIZED_REASON" }), null);
  assert.equal(evidenceLabel("SCENARIO_FIXTURE"), "Scenario risk evidence");
  assert.equal(evidenceLabel("RULE_BASED"), "Behavioural rule monitoring");
  assert.equal(evidenceLabel("UNAVAILABLE"), "Evidence unavailable");
  assert.equal(evidenceLabel("OTHER"), "Evidence source unavailable");
});

test("deduplicates payment rows and groups only actionable session events", () => {
  const payment = { payment_id: "payment-1", txn_id: "txn-1" };
  assert.deepEqual(uniquePayments([payment, { ...payment, status: "updated" }]), [{ ...payment, status: "updated" }]);
  const grouped = reviewEvents([
    { event_type: "REVIEW_NOTICE", payment_id: "payment-1", seq: 1 },
    { event_type: "BEHAVIOURAL_RULE_ALERT", payment_id: "payment-1", seq: 2 },
    { event_type: "CUSTOMER_RESPONSE", payment_id: "payment-1", seq: 3 },
    { event_type: "BANK_REVIEW_UPDATED", payment_id: "payment-1", seq: 4 },
    { event_type: "SCENARIO_STEP", payment_id: "payment-2", seq: 5 },
  ]);
  assert.deepEqual(grouped.get("payment-1").map((event) => event.seq), [1, 2, 3, 4]);
  assert.equal(grouped.has("payment-2"), false);
});

test("shows missing numeric benchmark values as unavailable, not zero", () => {
  assert.equal(formatNumber(undefined), "Unavailable");
  assert.equal(formatNumber(0), "0");
});
