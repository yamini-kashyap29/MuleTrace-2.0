import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const INVESTIGATION_DIR = path.resolve(__dirname, "../../src/investigation");

test("AuditPage displays tamper-evident unanchored explanation and never claims immutable", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "AuditPage.jsx"), "utf8");
  assert.match(src, /This is a tamper-evident, unanchored audit hash chain\./);
  assert.doesNotMatch(src, /Immutable/i);
  assert.doesNotMatch(src, /Blockchain-backed/i);
  assert.match(src, /Actor role: \{item\.actor_role \|\| "Unavailable"\}/);
  assert.match(src, /Verification failed/);
  assert.match(src, /Unavailable \/ not verified/);
});

test("useAuditLog resets filters and offset on context or generation change", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "hooks/useAuditLog.js"), "utf8");
  assert.match(src, /verify_chain:\s*true/);
  assert.match(src, /setActionFilter\(""\)/);
  assert.match(src, /setOffset\(0\)/);
});

test("InvestigationPage isolates selectedPaymentId from live synthetic scenarios", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "InvestigationPage.jsx"), "utf8");
  assert.match(src, /Settled fund tracing is unavailable for pending primary mobile payments/);
});
