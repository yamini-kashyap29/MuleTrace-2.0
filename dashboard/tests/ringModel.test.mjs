import test from "node:test";
import assert from "node:assert/strict";
import { buildRingCytoElements, computeRingSummaryStats } from "../src/bank/ringModel.js";

test("computeRingSummaryStats computes totals dynamically and handles unavailable payloads", () => {
  assert.deepEqual(computeRingSummaryStats(null), {
    totalRings: null,
    multiBankRings: null,
    participatingAccounts: null,
    largestRingSize: null,
  });

  assert.deepEqual(computeRingSummaryStats({ rings: [] }), {
    totalRings: 0,
    multiBankRings: 0,
    participatingAccounts: 0,
    largestRingSize: 0,
  });

  const stats = computeRingSummaryStats({
    rings: [
      { cluster: 6, size: 8, banks: ["HDFC", "ICIC", "PYTM", "SBIN"], n_banks: 4 },
      { cluster: 2, size: 4, banks: ["HDFC"], n_banks: 1 },
    ],
  });
  assert.deepEqual(stats, {
    totalRings: 2,
    multiBankRings: 1,
    participatingAccounts: 12,
    largestRingSize: 8,
  });
});

test("buildRingCytoElements distinguishes ring members from outside neighbour context without fabricating edges", () => {
  const detail = {
    cluster: 6,
    network_available: true,
    nodes: [
      { id: "ring_a", label: "HDFC · …AAAA", bank: "HDFC", risk: 0.99, in_ring: true },
      { id: "ring_b", label: "PYTM · …BBBB", bank: "PYTM", risk: 0.98, in_ring: true },
      { id: "nbr_c", label: "SBIN · …CCCC", bank: "SBIN", risk: 0.21, in_ring: false },
    ],
    edges: [
      { id: "e1", source: "ring_a", target: "ring_b", value_inr: 250000, n_txn: 3, internal_to_ring: true },
      { id: "e2", source: "ring_b", target: "nbr_c", value_inr: 40000, n_txn: 1, internal_to_ring: false },
    ],
  };

  const ringOnly = buildRingCytoElements(detail, { includeNeighbors: false });
  assert.equal(ringOnly.filter((e) => !e.data.source).length, 2);
  assert.equal(ringOnly.filter((e) => e.data.source).length, 1);
  assert.equal(ringOnly.find((e) => e.data.id === "e1").data.label, "₹2,50,000 · 3 txns");

  const withNeighbors = buildRingCytoElements(detail, { includeNeighbors: true });
  assert.equal(withNeighbors.filter((e) => !e.data.source).length, 3);
  assert.equal(withNeighbors.filter((e) => e.data.source).length, 2);
  const nbrNode = withNeighbors.find((e) => e.data.id === "nbr_c");
  assert.equal(nbrNode.data.inRing, "no");
  assert.match(nbrNode.data.label, /\[Outside ring\]/);
});
