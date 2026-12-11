import test from "node:test";
import assert from "node:assert/strict";

import {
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
