/**
 * Pure helpers for C3 Case & Intervention Recommendation display.
 */

export function mapCaseResponse(response, fallback = {}) {
  if (!response?.case || typeof response.case !== "object") return response;
  const record = response.case;
  const workflowState = response.workflow_state ?? record.workflow_state;
  const rawProvenance =
    response.risk_provenance ??
    response.model_provenance?.evidence_source ??
    record.risk_provenance ??
    record.score_provenance?.evidence_source ??
    fallback.risk_provenance;
  const riskProvenance =
    typeof rawProvenance === "string" && /^scenario_fixture(?::|$)/i.test(rawProvenance)
      ? "SCENARIO_FIXTURE"
      : rawProvenance;
  return {
    ...fallback,
    ...response,
    ...record,
    scenario_id: response.scenario_id ?? record.scenario_id ?? fallback.scenario_id,
    risk_score:
      response.risk_score ??
      response.combined_risk ??
      record.risk_score ??
      record.combined_risk ??
      fallback.risk_score,
    risk_provenance: riskProvenance,
    evidence_completeness:
      response.evidence_completeness ??
      record.evidence_completeness ??
      fallback.evidence_completeness,
    approved_reason_codes:
      response.approved_reason_codes ??
      response.reason_codes ??
      record.approved_reason_codes ??
      record.reason_codes ??
      fallback.approved_reason_codes ??
      [],
    attributed_amount_paise:
      response.attributed_amount_paise ??
      record.amount_paise ??
      fallback.attributed_amount_paise ??
      null,
    enforcement_status:
      response.enforcement_status ??
      record.enforcement_status ??
      (workflowState === "RELEASED"
        ? "RELEASED"
        : workflowState === "ENFORCED"
          ? record.enforced_level ?? "ENFORCED"
          : fallback.enforcement_status ?? record.enforced_level),
  };
}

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
