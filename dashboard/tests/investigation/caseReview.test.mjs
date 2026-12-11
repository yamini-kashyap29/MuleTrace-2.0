import test from "node:test";
import assert from "node:assert/strict";

import {
  mapCaseResponse,
  mapRecommendationLevel,
  mapWorkflowState,
  translateReasonCode,
} from "../../src/investigation/utils/caseHelpers.js";

test("mapWorkflowState maps backend states without treating APPROVED as enforced", () => {
  assert.equal(mapWorkflowState("PENDING_ANALYST_AUTH").label, "Awaiting analyst review");
  assert.equal(
    mapWorkflowState("APPROVED").label,
    "Recommendation approved (no ledger enforcement)"
  );
  assert.equal(mapWorkflowState("ENFORCEMENT_FAILED").tone, "danger");
  assert.equal(mapWorkflowState("UNRECOGNIZED_STATE").tone, "neutral");
});

test("mapRecommendationLevel clearly states RECOMMEND_LIEN applies no lien", () => {
  assert.equal(
    mapRecommendationLevel("RECOMMEND_LIEN"),
    "Recommendation for review — no lien has been applied."
  );
});

test("translateReasonCode translates known codes and preserves unknown safely", () => {
  assert.match(translateReasonCode("RAPID_FORWARDING"), /unusually quickly/);
  assert.match(translateReasonCode("MISSING_RISK_EVIDENCE"), /No risk evidence/);
  assert.equal(translateReasonCode("CUSTOM_UNKNOWN_CODE"), "CUSTOM_UNKNOWN_CODE");
});

test("mapCaseResponse exposes case fields and recommendation evidence after refresh", () => {
  const mapped = mapCaseResponse({
    data_context: "SCENARIO_REPLAY",
    combined_risk: 0.974,
    evidence_completeness: "COMPLETE",
    model_provenance: { evidence_source: "SCENARIO_FIXTURE" },
    approved_reason_codes: ["RAPID_FORWARDING"],
    case: {
      case_id: "case-1",
      workflow_state: "PENDING_ANALYST_AUTH",
      version: 2,
      reason_codes: ["RAPID_FORWARDING"],
      amount_paise: 250000,
    },
  }, { scenario_id: "SCN-05" });

  assert.equal(mapped.case_id, "case-1");
  assert.equal(mapped.workflow_state, "PENDING_ANALYST_AUTH");
  assert.equal(mapped.risk_score, 0.974);
  assert.equal(mapped.risk_provenance, "SCENARIO_FIXTURE");
  assert.equal(mapped.evidence_completeness, "COMPLETE");
  assert.equal(mapped.scenario_id, "SCN-05");
  assert.equal(mapped.attributed_amount_paise, 250000);
  assert.deepEqual(mapped.approved_reason_codes, ["RAPID_FORWARDING"]);

  const refreshed = mapCaseResponse({
    data_context: "SCENARIO_REPLAY",
    case: {
      case_id: "case-1",
      workflow_state: "ENFORCED",
      version: 4,
      score_provenance: { evidence_source: "scenario_fixture:SCN-05" },
      enforced_level: "TEMPORARY_HOLD",
    },
  }, mapped);
  assert.equal(refreshed.risk_score, 0.974);
  assert.equal(refreshed.risk_provenance, "SCENARIO_FIXTURE");
  assert.equal(refreshed.evidence_completeness, "COMPLETE");
  assert.equal(refreshed.scenario_id, "SCN-05");
  assert.equal(refreshed.enforcement_status, "TEMPORARY_HOLD");
});
