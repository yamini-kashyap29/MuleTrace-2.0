import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { hasSettledSeed, SEED_PENDING_MESSAGE } from "../../src/investigation/hooks/useTraceData.js";
import {
  buildTraceGraphElements,
  computeConservationSummary,
  normalizeTraceData,
  shortenToken,
} from "../../src/investigation/utils/traceHelpers.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const INVESTIGATION_DIR = path.resolve(__dirname, "../../src/investigation");

// Exact TraceHop payload captured from isolated live backend SCN-06 run (5 txns, 9 lifecycle events)
const LIVE_SCN06_HOPS = [
  {
    hop: 1,
    event_id: "evt_89093549732c420b",
    event_order: 2,
    txn_id: "SCN06_TXN_001",
    ts: 1797019642,
    delta_sec: null,
    event_type: "SETTLED",
    from_token: "tok_v1_384d34af32e5204cadee4864",
    from_bank: "HDFC",
    to_token: "tok_v1_c1bae37f9b72539f7272f92f",
    to_bank: "PYTM",
    txn_amount_paise: 20000000,
    attributed_flow_paise: 20000000,
    channel: "IMPS",
    status: "SETTLED",
    reservation_bank: null,
    sender_reserved_paise: null,
    destination_credited_paise: 20000000,
    exit_classification: null,
    is_seed: true,
  },
  {
    hop: 2,
    event_id: "evt_2a84c45c4d1647e5",
    event_order: 4,
    txn_id: "SCN06_TXN_002",
    ts: 1797019642,
    delta_sec: 0,
    event_type: "ACCEPTED",
    from_token: "tok_v1_c1bae37f9b72539f7272f92f",
    from_bank: "PYTM",
    to_token: "tok_v1_3b5406c9f39d15a25f6fc113",
    to_bank: "ICIC",
    txn_amount_paise: 11500000,
    attributed_flow_paise: 0,
    channel: "IMPS",
    status: "VALIDATED_PENDING_PROCESSING",
    reservation_bank: null,
    sender_reserved_paise: null,
    destination_credited_paise: 0,
    attribution_action: "NO_CREDIT",
  },
  {
    hop: 3,
    event_id: "evt_63ad864c8fa24390",
    event_order: 5,
    txn_id: "SCN06_TXN_002",
    ts: 1797019642,
    delta_sec: 0,
    event_type: "HELD",
    from_token: "tok_v1_c1bae37f9b72539f7272f92f",
    from_bank: "PYTM",
    to_token: "tok_v1_3b5406c9f39d15a25f6fc113",
    to_bank: "ICIC",
    txn_amount_paise: 11500000,
    attributed_flow_paise: 11500000,
    channel: "IMPS",
    status: "HELD",
    reservation_bank: "PYTM",
    sender_reserved_paise: 11500000,
    destination_credited_paise: 0,
    attribution_action: "SENDER_RESERVATION",
  },
  {
    hop: 4,
    event_id: "evt_408716d77b134e87",
    event_order: 7,
    txn_id: "SCN06_TXN_003",
    ts: 1797019643,
    delta_sec: 1,
    event_type: "ACCEPTED",
    from_token: "tok_v1_c1bae37f9b72539f7272f92f",
    from_bank: "PYTM",
    to_token: "tok_v1_d773880a51224c268bb7addc",
    to_bank: "SBIN",
    txn_amount_paise: 7500000,
    attributed_flow_paise: 0,
    channel: "IMPS",
    status: "VALIDATED_PENDING_PROCESSING",
    destination_credited_paise: 0,
    attribution_action: "NO_CREDIT",
  },
  {
    hop: 5,
    event_id: "evt_7c7254108449434a",
    event_order: 8,
    txn_id: "SCN06_TXN_003",
    ts: 1797019643,
    delta_sec: 0,
    event_type: "SETTLED",
    from_token: "tok_v1_c1bae37f9b72539f7272f92f",
    from_bank: "PYTM",
    to_token: "tok_v1_d773880a51224c268bb7addc",
    to_bank: "SBIN",
    txn_amount_paise: 7500000,
    attributed_flow_paise: 7500000,
    channel: "IMPS",
    status: "SETTLED",
    destination_credited_paise: 7500000,
    attribution_action: "SETTLED_TRANSFER",
  },
  {
    hop: 6,
    event_id: "evt_d9d603cce2484c0f",
    event_order: 10,
    txn_id: "SCN06_TXN_004",
    ts: 1797019643,
    delta_sec: 0,
    event_type: "ACCEPTED",
    from_token: "tok_v1_d773880a51224c268bb7addc",
    from_bank: "SBIN",
    to_token: "tok_v1_c1bae37f9b72539f7272f92f",
    to_bank: "PYTM",
    txn_amount_paise: 5000000,
    attributed_flow_paise: 0,
    channel: "IMPS",
    status: "VALIDATED_PENDING_PROCESSING",
    destination_credited_paise: 0,
    attribution_action: "NO_CREDIT",
  },
  {
    hop: 7,
    event_id: "evt_66eb745997664ebc",
    event_order: 11,
    txn_id: "SCN06_TXN_004",
    ts: 1797019643,
    delta_sec: 0,
    event_type: "SETTLED",
    from_token: "tok_v1_d773880a51224c268bb7addc",
    from_bank: "SBIN",
    to_token: "tok_v1_c1bae37f9b72539f7272f92f",
    to_bank: "PYTM",
    txn_amount_paise: 5000000,
    attributed_flow_paise: 5000000,
    channel: "IMPS",
    status: "SETTLED",
    destination_credited_paise: 5000000,
    attribution_action: "SETTLED_TRANSFER",
  },
  {
    hop: 8,
    event_id: "evt_04b9493385ad439d",
    event_order: 13,
    txn_id: "SCN06_TXN_005",
    ts: 1797019643,
    delta_sec: 0,
    event_type: "ACCEPTED",
    from_token: "tok_v1_c1bae37f9b72539f7272f92f",
    from_bank: "PYTM",
    to_token: "tok_trace_boundary_scn06",
    to_bank: "TRACE_BOUNDARY",
    txn_amount_paise: 4000000,
    attributed_flow_paise: 0,
    channel: "UPI",
    status: "VALIDATED_PENDING_PROCESSING",
    destination_credited_paise: 0,
    exit_classification: "SYNTHETIC_TRACE_BOUNDARY_EXIT_NOT_ACTUAL_LEDGER_EXIT",
    attribution_action: "NO_CREDIT",
  },
  {
    hop: 9,
    event_id: "evt_4e0a23883ef24b16",
    event_order: 14,
    txn_id: "SCN06_TXN_005",
    ts: 1797019643,
    delta_sec: 0,
    event_type: "EXPLICIT_EXIT",
    from_token: "tok_v1_c1bae37f9b72539f7272f92f",
    from_bank: "PYTM",
    to_token: "tok_trace_boundary_scn06",
    to_bank: "TRACE_BOUNDARY",
    txn_amount_paise: 4000000,
    attributed_flow_paise: 4000000,
    channel: "UPI",
    status: "SETTLED",
    destination_credited_paise: 0,
    exit_classification: "SYNTHETIC_TRACE_BOUNDARY_EXIT_NOT_ACTUAL_LEDGER_EXIT",
    attribution_action: "SYNTHETIC_TRACE_BOUNDARY_EXIT",
  },
];

test("hasSettledSeed returns false before settlement and true after", () => {
  assert.equal(hasSettledSeed({ seed_txn_id: "T1", events_processed: [{ txn_id: "T1", status: "PENDING" }] }), false);
  assert.equal(hasSettledSeed({ seed_txn_id: "T1", events_processed: [{ txn_id: "T1", status: "SETTLED" }] }), true);
  assert.match(SEED_PENDING_MESSAGE, /once the first transfer has settled/);
});

test("TraceGraph and TraceTimeline share one normalization utility without duplication", () => {
  const graphSrc = fs.readFileSync(path.join(INVESTIGATION_DIR, "components/TraceGraph.jsx"), "utf8");
  const timelineSrc = fs.readFileSync(path.join(INVESTIGATION_DIR, "components/TraceTimeline.jsx"), "utf8");
  assert.match(graphSrc, /from "\.\.\/utils\/traceHelpers"/);
  assert.match(timelineSrc, /from "\.\.\/utils\/traceHelpers"/);
  assert.doesNotMatch(graphSrc, /const nodesMap = new Map/);
});

test("SCN-06 real TraceHop payloads group into 5 connected transfers and 9 lifecycle events", () => {
  const normalized = normalizeTraceData(LIVE_SCN06_HOPS);
  assert.equal(normalized.timelineEvents.length, 9);
  assert.equal(normalized.transactions.length, 5);

  // Readable bank names & INR amounts present
  assert.equal(normalized.timelineEvents[0].fromBankName, "HDFC Bank");
  assert.equal(normalized.timelineEvents[0].toBankName, "Paytm Payments Bank");
  assert.equal(normalized.transactions[0].txnAmountPaise, 20000000);

  // Held transfer shows ₹0 credited and sender reservation
  const heldTx = normalized.transactions.find((t) => t.txnId === "SCN06_TXN_002");
  assert.equal(heldTx.visualKind, "held");
  assert.equal(heldTx.senderReservedPaise, 11500000);
  assert.equal(heldTx.destinationCreditedPaise, 0);

  // Return transfer SBIN -> PYTM preserved
  const returnTx = normalized.transactions.find((t) => t.txnId === "SCN06_TXN_004");
  assert.equal(returnTx.fromBank, "SBIN");
  assert.equal(returnTx.toBank, "PYTM");

  const elements = buildTraceGraphElements(LIVE_SCN06_HOPS, "SCN06_TXN_002");
  const nodes = elements.filter((e) => !e.data.source);
  const edges = elements.filter((e) => e.data.source);

  // 4 bank accounts (HDFC, PYTM, ICIC, SBIN) + 1 TRACE_BOUNDARY = 5 connected nodes; 5 edges
  assert.equal(nodes.length, 5);
  assert.equal(edges.length, 5);
  assert.ok(!nodes.some((n) => n.data.id.startsWith("SRC-") || n.data.id.startsWith("DST-")));
  assert.ok(nodes.some((n) => n.data.id === "tok_v1_c1bae37f9b72539f7272f92f" && n.data.kind === "reserved"));
  assert.ok(nodes.some((n) => n.data.id === "tok_trace_boundary_scn06" && n.data.kind === "boundary"));

  const heldEdge = edges.find((e) => e.data.txnId === "SCN06_TXN_002");
  assert.equal(heldEdge.data.visualKind, "held");
  assert.equal(heldEdge.data.selected, "true");
  assert.match(heldEdge.data.label, /1,15,000\.00/);
  assert.match(heldEdge.data.label, /₹0 credited/);

  const exitEdge = edges.find((e) => e.data.txnId === "SCN06_TXN_005");
  assert.equal(exitEdge.data.visualKind, "boundary");
  assert.match(exitEdge.data.label, /40,000\.00/);
  assert.match(exitEdge.data.label, /Boundary Exit/);

  // Return edge connects SBIN node back to the exact same PYTM node
  const returnEdge = edges.find((e) => e.data.txnId === "SCN06_TXN_004");
  assert.equal(returnEdge.data.source, "tok_v1_d773880a51224c268bb7addc");
  assert.equal(returnEdge.data.target, "tok_v1_c1bae37f9b72539f7272f92f");
  assert.match(shortenToken("tok_v1_c1bae37f9b72539f7272f92f"), /^c1ba/);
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
