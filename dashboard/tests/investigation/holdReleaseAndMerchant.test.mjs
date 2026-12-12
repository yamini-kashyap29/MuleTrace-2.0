import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const INVESTIGATION_DIR = path.resolve(__dirname, "../../src/investigation");

test("ActionModal explains sender reservation and non-settlement on release", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "components/ActionModal.jsx"), "utf8");
  assert.match(src, /The funds remain reserved at the sending bank/);
  assert.match(src, /receiving bank does not receive this transfer while it is held/);
  assert.match(src, /does not settle or credit the destination bank/);
});

test("CaseReviewPanel supports SCN-04 legitimate merchant review and SCN-05 hold/release", () => {
  const src = fs.readFileSync(path.join(INVESTIGATION_DIR, "components/CaseReviewPanel.jsx"), "utf8");
  assert.match(src, /Unusual activity requires review, but does not prove fraudulent activity/);
  assert.match(src, /BUSINESS_PEAK/);
  assert.match(src, /VERIFIED_LEGITIMATE_ACTIVITY/);
  assert.match(src, /Place transaction hold/);
  assert.match(src, /Release held transaction/);
  assert.match(src, /Sender reserved \(not recovered\)/);
});
