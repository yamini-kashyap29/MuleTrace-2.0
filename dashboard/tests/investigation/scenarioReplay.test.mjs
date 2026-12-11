import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { generateOperationId } from "../../src/investigation/hooks/useScenarioReplay.js";
import { mapStatusDisplay } from "../../src/investigation/utils/formatters.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const INVESTIGATION_DIR = path.resolve(__dirname, "../../src/investigation");

test("generateOperationId returns valid UUID v4", () => {
  const id = generateOperationId();
  assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i);
});

test("friendly status labels cover C1 Part A states", () => {
  assert.equal(mapStatusDisplay("PENDING").label, "Payment pending");
  assert.equal(mapStatusDisplay("SETTLED").label, "Transfer completed");
  assert.equal(mapStatusDisplay("HELD").label, "Money reserved at sender");
  assert.equal(mapStatusDisplay("RELEASED").label, "Released");
  assert.equal(mapStatusDisplay("BOUNDARY_EXIT").label, "Outside trace boundary");
});

test("ScenarioCards includes SCN-06 default, SCN-05, SCN-04 with LIVE SYNTHETIC label", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "components/ScenarioCards.jsx"), "utf8");
  assert.match(src, /SCN-06/);
  assert.match(src, /Follow the money/);
  assert.match(src, /SCN-05/);
  assert.match(src, /Review suspicious transfer/);
  assert.match(src, /SCN-04/);
  assert.match(src, /Legitimate merchant/);
  assert.match(src, /LIVE SYNTHETIC/);
});

test("useScenarioReplay enforces AbortController, conflict refresh, timeout retry, and bounded run", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "hooks/useScenarioReplay.js"), "utf8");
  assert.match(src, /new AbortController\(\)/);
  assert.match(src, /inFlightRef\.current/);
  assert.match(src, /mode:\s*"step"/);
  assert.match(src, /max_events:\s*1/);
  assert.match(src, /STALE_GENERATION/);
  assert.match(src, /TIMEOUT/);
  assert.match(src, /pendingRetryOp/);
});

test("ScenarioControls hides mutation controls for AUDITOR and requires reset confirmation", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "components/ScenarioControls.jsx"), "utf8");
  assert.match(src, /isAuditor/);
  assert.match(src, /Read-only auditor view/);
  assert.match(src, /Confirm reset\?/);
});
