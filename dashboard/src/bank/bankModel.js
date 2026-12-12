const REASON_TEXT = {
  CLOSE_IN_OUT_MATCH: "Incoming and outgoing amounts closely matched.",
  CROSS_BANK_ACTIVITY: "Activity involved transfers across banks.",
  HIGH_TRANSACTION_VELOCITY: "Transactions occurred at a high pace.",
  HIGH_WINDOWED_FLOW_THROUGH: "A high volume of money flowed through the account.",
  LARGE_WINDOWED_FLOW: "A large amount moved through the account during the observed window.",
  RAPID_FORWARDING: "Money was transferred onward unusually quickly.",
  RECENT_ACCOUNT_ACTIVITY: "The account has a short activity history.",
  REPEATED_FLOW_THROUGH: "Repeated money flows were observed.",
  SHORT_HOLDING_TIME: "Money was held for a short time before moving.",
  UNUSUAL_HOUR_ACTIVITY: "Activity occurred at unusual hours.",
  VERY_RAPID_FORWARDING: "Money was transferred onward within a very short time.",
};

const STATUS_TEXT = {
  BLOCKED: "Blocked",
  CANCELLED: "Cancelled",
  HELD: "Held",
  PENDING_REVIEW_HOLD: "Pending review",
  RELEASED: "Released",
  SETTLED: "Settled",
  VALIDATED_PENDING_PROCESSING: "Accepted · processing pending",
};

const EVIDENCE_TEXT = {
  CORE_RESPONSE: "Core backend response",
  GATEWAY_REPORT: "Customer report",
  RULE_BASED: "Behavioural rule monitoring",
  SCENARIO_FIXTURE: "Scenario risk evidence",
  TRAINED_MODEL: "Trained model evidence",
  UNAVAILABLE: "Evidence unavailable",
};

export function formatRupees(paise) {
  if (!Number.isSafeInteger(paise) || paise < 0) return "Unavailable";
  const amount = BigInt(paise);
  const whole = (amount / 100n).toLocaleString("en-IN");
  const fraction = (amount % 100n).toString().padStart(2, "0");
  return `₹${whole}.${fraction}`;
}

export function formatNumber(value) {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString("en-IN")
    : "Unavailable";
}

export function formatTimestamp(value) {
  if (typeof value !== "string" && typeof value !== "number") return "Time unavailable";
  if (typeof value === "number" && (!Number.isFinite(value) || value < 0)) return "Time unavailable";
  const date = typeof value === "number"
    ? new Date(value < 100000000000 ? value * 1000 : value)
    : new Date(value);
  if (Number.isNaN(date.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function paymentStatus(status) {
  if (typeof status !== "string" || !status.trim()) return "Status unavailable";
  return STATUS_TEXT[status] || status.replaceAll("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export function evidenceLabel(source) {
  return EVIDENCE_TEXT[source] || "Evidence source unavailable";
}

export function reasonDescription(reason) {
  const code = typeof reason === "string" ? reason : reason?.code;
  return typeof code === "string" ? REASON_TEXT[code] || null : null;
}

export function assessmentState(assessment) {
  if (!assessment || assessment.available !== true) return "Evidence unavailable";
  if (assessment.assessment_incomplete === true) return "More evidence needed";
  if (assessment.assessment_incomplete === false) return "Assessment available";
  return "Completeness unavailable";
}

export function assessmentScore(assessment) {
  const score = assessment?.risk_score;
  return typeof score === "number" && Number.isFinite(score) ? score : null;
}

export function paymentReference(payment) {
  return payment?.txn_id || payment?.payment_id || "Reference unavailable";
}

export function uniquePayments(payments) {
  const byId = new Map();
  for (const payment of payments || []) {
    const key = payment?.payment_id || payment?.txn_id;
    if (typeof key === "string" && key) byId.set(key, payment);
  }
  return [...byId.values()];
}

export function reviewEvents(events) {
  const relevant = new Set([
    "REVIEW_NOTICE",
    "BEHAVIOURAL_RULE_ALERT",
    "ASSESSMENT_UNAVAILABLE",
    "CUSTOMER_RESPONSE",
    "BANK_REVIEW_UPDATED",
  ]);
  const byPayment = new Map();
  for (const event of events || []) {
    if (!relevant.has(event?.event_type) || typeof event?.payment_id !== "string") continue;
    const current = byPayment.get(event.payment_id) || [];
    current.push(event);
    byPayment.set(event.payment_id, current);
  }
  return byPayment;
}
