/**
 * Formatting and event-deduplication helpers for Issue #3 Investigation UI.
 */

export const ALLOWED_SCENARIOS = Object.freeze(["SCN-06", "SCN-05", "SCN-04"]);

export const INVESTIGATION_EVENT_TYPES = Object.freeze([
  "SCENARIO_STEP",
  "TRACE_READY",
  "CASE_UPDATED",
  "LEDGER_CONFIRMED",
  "AUDIT_VERIFIED",
]);

/**
 * Format integer paise as INR currency string.
 * @param {number|null|undefined} paise
 * @returns {string}
 */
export function formatInrFromPaise(paise) {
  if (typeof paise !== "number" || !Number.isFinite(paise)) {
    return "Unavailable";
  }
  const rupees = paise / 100;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(rupees);
}

/**
 * Deduplicate gateway events by (session_id, seq) while preserving order.
 * @param {Array<object>} existing
 * @param {Array<object>} incoming
 * @returns {Array<object>}
 */
export function mergeDeduplicatedEvents(existing = [], incoming = []) {
  const seen = new Set(
    existing.map((ev) => `${ev.session_id ?? ""}::${ev.seq ?? ""}`)
  );
  const merged = [...existing];
  for (const ev of incoming) {
    if (!ev || ev.seq == null) continue;
    const key = `${ev.session_id ?? ""}::${ev.seq}`;
    if (!seen.has(key)) {
      seen.add(key);
      merged.push(ev);
    }
  }
  return merged;
}

/**
 * Map backend status to plain-language label and tone.
 * @param {string|null|undefined} status
 * @returns {{ label: string, tone: "neutral"|"info"|"warning"|"danger"|"success" }}
 */
export function mapStatusDisplay(status) {
  switch (status) {
    case "VALIDATED_PENDING_PROCESSING":
    case "PENDING":
      return { label: "Payment pending", tone: "info" };
    case "SETTLED":
    case "COMPLETED":
      return { label: "Transfer completed", tone: "success" };
    case "HELD":
    case "HOLD_CONFIRMED":
      return { label: "Money reserved at sender", tone: "warning" };
    case "RELEASED":
      return { label: "Released", tone: "success" };
    case "BOUNDARY_EXIT":
    case "EXITED":
      return { label: "Outside trace boundary", tone: "neutral" };
    case "PENDING_ANALYST_AUTH":
      return { label: "Awaiting analyst", tone: "warning" };
    case "APPROVED":
      return { label: "Approved", tone: "info" };
    case "REJECTED":
      return { label: "Rejected", tone: "danger" };
    default:
      return { label: status || "Unknown", tone: "neutral" };
  }
}
