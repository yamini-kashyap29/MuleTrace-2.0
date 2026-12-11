import test from "node:test";
import assert from "node:assert/strict";

import { hasSettledSeed, SEED_PENDING_MESSAGE } from "../../src/investigation/hooks/useTraceData.js";
import {
  buildTraceGraphElements,
  computeConservationSummary,
} from "../../src/investigation/utils/traceHelpers.js";

test("hasSettledSeed returns false before settlement and true after", () => {
  assert.equal(hasSettledSeed({ seed_txn_id: "T1", events_processed: [{ txn_id: "T1", status: "PENDING" }] }), false);
  assert.equal(hasSettledSeed({ seed_txn_id: "T1", events_processed: [{ txn_id: "T1", status: "SETTLED" }] }), true);
  assert.match(SEED_PENDING_MESSAGE, /once the first transfer has settled/);
});

test("buildTraceGraphElements marks held edge dashed and boundary node distinct", () => {
  const elements = buildTraceGraphElements([
    { src_bank: "HDFC", dst_bank: "PYTM", src_account_token: "a1", dst_account_token: "a2", amount_paise: 20000000, status: "SETTLED" },
    { src_bank: "PYTM", dst_bank: "ICIC", src_account_token: "a2", dst_account_token: "a3", amount_paise: 11500000, status: "HELD" },
    { src_bank: "PYTM", dst_bank: "MERCH", src_account_token: "a2", dst_account_token: "a4", amount_paise: 4000000, status: "BOUNDARY_EXIT" },
  ]);
  const edges = elements.filter((e) => e.data.source);
  const nodes = elements.filter((e) => !e.data.source);
  assert.equal(edges[0].data.edgeStyle, "solid");
  assert.equal(edges[1].data.edgeStyle, "dashed");
  assert.ok(nodes.some((n) => n.data.kind === "boundary"));
});

test("computeConservationSummary preserves SCN-06 exact values and never turns missing into zero", () => {
  const scn06 = computeConservationSummary({
    seed_amount_paise: 20000000,
    retained_total_paise: 4500000,
    reserved_total_paise: 11500000,
    exited_total_paise: 4000000,
    unknown_total_paise: 0,
    discrepancy_paise: 0,
  });
  assert.equal(scn06.accounted, 20000000);
  assert.equal(scn06.discrepancy, 0);

  const missing = computeConservationSummary({ seed_amount_paise: 20000000 });
  assert.equal(missing.accounted, null);
  assert.equal(missing.unknown, undefined);
});
