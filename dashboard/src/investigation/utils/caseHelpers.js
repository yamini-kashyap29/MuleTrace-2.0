/**
 * Pure helpers for C3 Case & Intervention Recommendation display.
 */

export function mapWorkflowState(state) {
  switch (state) {
    case "PENDING_ANALYST_AUTH":
      return { label: "Awaiting analyst review", tone: "warning" };
    case "APPROVED":
      return { label: "Recommendation approved (no ledger enforcement)", tone: "info" };
    case "ENFORCEMENT_PENDING":
      return { label: "Enforcement awaiting confirmation", tone: "warning" };
    case "ENFORCEMENT_FAILED":
      return { label: "Requested action failed", tone: "danger" };
    case "ENFORCED":
      return { label: "Confirmed supported ledger action", tone: "success" };
    case "RELEASED":
      return { label: "Released", tone: "success" };
    case "OVERRIDDEN":
      return { label: "Recommendation overridden", tone: "neutral" };
    default:
      return { label: state || "Unknown state", tone: "neutral" };
  }
}

export function mapRecommendationLevel(level) {
  switch (level) {
    case "RECOMMEND_LIEN":
      return "Recommendation for review — no lien has been applied.";
    case "RESTRICT":
      return "Review for temporary transaction restriction";
    case "VERIFY":
      return "Verify customer or merchant activity";
    case "MONITOR":
      return "Continue monitoring";
    default:
      return level || "No recommendation";
  }
}

const REASON_TRANSLATIONS = {
  RAPID_FORWARDING: "Funds moved onward unusually quickly across accounts.",
  MISSING_RISK_EVIDENCE: "No risk evidence is available for this scenario.",
  BUSINESS_PEAK: "Consistent with legitimate high-volume business peak activity.",
  VERIFIED_LEGITIMATE_ACTIVITY: "Analyst verified legitimate merchant or customer activity.",
};

export function translateReasonCode(code) {
  if (!code) return "Unknown reason";
  return REASON_TRANSLATIONS[code] || String(code);
}
