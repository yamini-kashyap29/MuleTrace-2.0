export const BANK_COLOR_MAP = {
  HDFC: "#1d4ed8",
  ICIC: "#d97706",
  PYTM: "#0d9488",
  SBIN: "#7c3aed",
};

export function bankColorFor(bankCode) {
  return BANK_COLOR_MAP[String(bankCode || "").toUpperCase()] || "#475569";
}

export function formatInrCompact(valueInr) {
  if (typeof valueInr !== "number" || !Number.isFinite(valueInr)) return null;
  return `₹${Math.round(valueInr).toLocaleString("en-IN")}`;
}

/**
 * Compute aggregate summary cards purely from gateway/backend ring payloads.
 * Returns null for fields when no valid ring array is available.
 */
export function computeRingSummaryStats(response) {
  const rings = Array.isArray(response?.rings) ? response.rings : null;
  if (!rings) {
    return {
      totalRings: null,
      multiBankRings: null,
      participatingAccounts: null,
      largestRingSize: null,
    };
  }
  if (rings.length === 0) {
    return {
      totalRings: 0,
      multiBankRings: 0,
      participatingAccounts: 0,
      largestRingSize: 0,
    };
  }
  const serverSummary = response?.summary;
  if (
    serverSummary &&
    Number.isSafeInteger(serverSummary.total_rings) &&
    Number.isSafeInteger(serverSummary.multi_bank_rings) &&
    Number.isSafeInteger(serverSummary.participating_accounts) &&
    Number.isSafeInteger(serverSummary.largest_ring_size)
  ) {
    return {
      totalRings: serverSummary.total_rings,
      multiBankRings: serverSummary.multi_bank_rings,
      participatingAccounts: serverSummary.participating_accounts,
      largestRingSize: serverSummary.largest_ring_size,
    };
  }
  let multiBankRings = 0;
  let participatingAccounts = 0;
  let largestRingSize = 0;
  for (const r of rings) {
    const size = Number.isSafeInteger(r?.size) ? r.size : 0;
    const banksCount = Number.isSafeInteger(r?.n_banks)
      ? r.n_banks
      : Array.isArray(r?.banks)
        ? r.banks.length
        : 0;
    if (banksCount > 1) multiBankRings += 1;
    participatingAccounts += size;
    if (size > largestRingSize) largestRingSize = size;
  }
  return {
    totalRings: rings.length,
    multiBankRings,
    participatingAccounts,
    largestRingSize,
  };
}

/**
 * Build read-only Cytoscape.js graph elements from sanitized ring detail response.
 * Never fabricates edges or member accounts. Distinguishes ring members from
 * outside neighbourhood context accounts cleanly.
 */
export function buildRingCytoElements(ringDetail, { includeNeighbors = false } = {}) {
  if (!ringDetail || !Array.isArray(ringDetail.nodes)) return [];
  const visibleNodes = ringDetail.nodes.filter(
    (node) => node && (includeNeighbors || node.in_ring === true)
  );
  const visibleIds = new Set(visibleNodes.map((n) => n.id));

  const nodeElements = visibleNodes.map((node) => {
    const isRingMember = node.in_ring === true;
    const riskText =
      typeof node.risk === "number" && Number.isFinite(node.risk)
        ? `\n${node.risk.toFixed(3)}`
        : "";
    const roleTag = isRingMember ? "" : "\n[Outside ring]";
    return {
      data: {
        id: node.id,
        label: `${node.label || node.id}${riskText}${roleTag}`,
        bank: node.bank || "UNKNOWN",
        color: isRingMember ? bankColorFor(node.bank) : "#64748b",
        inRing: isRingMember ? "yes" : "no",
        risk: node.risk,
      },
    };
  });

  const rawEdges = Array.isArray(ringDetail.edges) ? ringDetail.edges : [];
  const edgeElements = rawEdges
    .filter(
      (edge) =>
        edge &&
        visibleIds.has(edge.source) &&
        visibleIds.has(edge.target) &&
        (includeNeighbors || edge.internal_to_ring === true)
    )
    .map((edge, idx) => {
      const amt = formatInrCompact(edge.value_inr);
      const cnt = Number.isSafeInteger(edge.n_txn) ? `${edge.n_txn} txns` : null;
      const edgeLabel = [amt, cnt].filter(Boolean).join(" · ");
      return {
        data: {
          id: edge.id || `ring_edge_${idx}`,
          source: edge.source,
          target: edge.target,
          label: edgeLabel,
          internalToRing: edge.internal_to_ring === true ? "yes" : "no",
        },
      };
    });

  return [...nodeElements, ...edgeElements];
}
