import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  ALLOWED_SCENARIOS,
  formatInrFromPaise,
  mapStatusDisplay,
  mergeDeduplicatedEvents,
} from "../../src/investigation/utils/formatters.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const INVESTIGATION_DIR = path.resolve(__dirname, "../../src/investigation");

test("index.js exports InvestigationPage and AuditPage", () => {
  const indexSrc = fs.readFileSync(path.join(INVESTIGATION_DIR, "index.js"), "utf8");
  assert.match(indexSrc, /export\s*\{\s*default\s+as\s+InvestigationPage\s*\}\s*from\s*"\.\/InvestigationPage"/);
  assert.match(indexSrc, /export\s*\{\s*default\s+as\s+AuditPage\s*\}\s*from\s*"\.\/AuditPage"/);
});

test("formatInrFromPaise formats integer paise and handles unavailable", () => {
  assert.equal(formatInrFromPaise(20000000), "₹2,00,000.00");
  assert.equal(formatInrFromPaise(null), "Unavailable");
  assert.equal(formatInrFromPaise(undefined), "Unavailable");
});

test("mergeDeduplicatedEvents deduplicates by (session_id, seq)", () => {
  const existing = [{ session_id: "s1", seq: 1, event_type: "SCENARIO_STEP" }];
  const incoming = [
    { session_id: "s1", seq: 1, event_type: "SCENARIO_STEP" },
    { session_id: "s1", seq: 2, event_type: "TRACE_READY" },
  ];
  const merged = mergeDeduplicatedEvents(existing, incoming);
  assert.equal(merged.length, 2);
  assert.deepEqual(
    merged.map((e) => e.seq),
    [1, 2]
  );
});

test("mapStatusDisplay maps backend statuses to plain language", () => {
  assert.equal(mapStatusDisplay("VALIDATED_PENDING_PROCESSING").label, "Payment received");
  assert.equal(mapStatusDisplay("HOLD_CONFIRMED").label, "Money reserved at sender");
  assert.equal(mapStatusDisplay("RELEASED").label, "Released");
});

test("no silent mock fallback in InvestigationPage or AuditPage", () => {
  const invSrc = fs.readFileSync(path.join(INVESTIGATION_DIR, "InvestigationPage.jsx"), "utf8");
  const auditSrc = fs.readFileSync(path.join(INVESTIGATION_DIR, "AuditPage.jsx"), "utf8");
  assert.match(invSrc, /No silent mock fallback is active/);
  assert.match(auditSrc, /No silent mock fallback is active/);
  assert.deepEqual(ALLOWED_SCENARIOS, ["SCN-06", "SCN-05", "SCN-04"]);
});
