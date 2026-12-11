import { formatInrFromPaise } from "./formatters.js";

/**
 * Build Cytoscape elements from backend trace hops.
 * Preserves distinct account nodes even when multiple accounts share a bank.
 */
export function buildTraceGraphElements(hops = [], selectedHopIndex = null) {
  const nodesMap = new Map();
  const edges = [];

  hops.forEach((hop, idx) => {
    const srcId = hop.src_account_token || `${hop.src_bank || "SRC"}-${idx}`;
    const isBoundary =
      String(hop.status || "").toUpperCase() === "BOUNDARY_EXIT" ||
      hop.is_boundary_exit;
    const dstId = isBoundary
      ? `BOUNDARY-${hop.dst_account_token || idx}`
      : hop.dst_account_token || `${hop.dst_bank || "DST"}-${idx}`;

    if (!nodesMap.has(srcId)) {
      nodesMap.set(srcId, {
        data: {
          id: srcId,
          label: `${hop.src_bank || "Bank"}\n(${srcId.slice(0, 6)})`,
          kind:
            String(hop.status || "").toUpperCase() === "HELD"
              ? "reserved"
              : "account",
        },
      });
    }
    if (!nodesMap.has(dstId)) {
      nodesMap.set(dstId, {
        data: {
          id: dstId,
          label: isBoundary
            ? `Trace Boundary\n(${hop.dst_bank || "Exit"})`
            : `${hop.dst_bank || "Bank"}\n(${dstId.slice(0, 6)})`,
          kind: isBoundary ? "boundary" : "account",
        },
      });
    }

    const statusUpper = String(hop.status || "").toUpperCase();
    const isHeldOrPending =
      statusUpper === "HELD" ||
      statusUpper === "PENDING" ||
      statusUpper === "VALIDATED_PENDING_PROCESSING";
    const isLatest = idx === hops.length - 1 && !isHeldOrPending;

    edges.push({
      data: {
        id: `edge-${idx}`,
        source: srcId,
        target: dstId,
        label: `#${idx + 1} · ${formatInrFromPaise(hop.amount_paise)}`,
        edgeStyle: isHeldOrPending ? "dashed" : "solid",
        isLatest: isLatest ? "true" : "false",
        selected: selectedHopIndex === idx ? "true" : "false",
      },
    });
  });

  return [...nodesMap.values(), ...edges];
}

export function computeConservationSummary(trace) {
  if (!trace) return null;
  const seed = trace.seed_amount_paise;
  const retained = trace.retained_total_paise;
  const reserved = trace.reserved_total_paise;
  const exited = trace.exited_total_paise;
  const unknown = trace.unknown_total_paise;
  const discrepancy = trace.discrepancy_paise;

  const hasAll =
    typeof retained === "number" &&
    typeof reserved === "number" &&
    typeof exited === "number" &&
    typeof unknown === "number";

  const accounted = hasAll ? retained + reserved + exited + unknown : null;
  return {
    seed,
    retained,
    reserved,
    exited,
    unknown,
    discrepancy,
    accounted,
    conservationCheck: trace.conservation_check ?? null,
    locations: trace.estimated_fund_locations || {},
  };
}
