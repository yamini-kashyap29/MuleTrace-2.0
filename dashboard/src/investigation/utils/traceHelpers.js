import { formatInrFromPaise } from "./formatters.js";

const BANK_DISPLAY_NAMES = Object.freeze({
  HDFC: "HDFC Bank",
  ICIC: "ICICI Bank",
  PYTM: "Paytm Payments Bank",
  SBIN: "State Bank of India",
  TRACE_BOUNDARY: "Trace Boundary",
});

export function formatBankName(bankCode) {
  if (!bankCode) return "Unknown Bank";
  return BANK_DISPLAY_NAMES[bankCode] || String(bankCode);
}

export function shortenToken(token) {
  if (!token || typeof token !== "string") return "unknown";
  const body = token.replace(/^tok_v\d+_/, "").replace(/^tok_/, "");
  if (body.length <= 10) return body;
  return `${body.slice(0, 4)}…${body.slice(-4)}`;
}

export function formatTraceTimestamp(tsSec) {
  if (typeof tsSec !== "number" || !Number.isFinite(tsSec) || tsSec <= 0) {
    return "Timestamp unavailable";
  }
  return new Date(tsSec * 1000).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "medium",
    hour12: false,
  });
}

function classifyHopKind(hop, toBank, toToken) {
  const evType = String(hop.event_type || "").toUpperCase();
  const status = String(hop.status || "").toUpperCase();
  const isBoundary =
    evType === "EXPLICIT_EXIT" ||
    toBank === "TRACE_BOUNDARY" ||
    String(toToken || "").startsWith("tok_trace_boundary") ||
    status === "BOUNDARY_EXIT" ||
    Boolean(hop.is_boundary_exit);

  if (isBoundary) return "boundary";
  if (evType === "HELD" || status === "HELD") return "held";
  if (evType === "RELEASED" || status === "RELEASED") return "released";
  if (
    evType === "ACCEPTED" ||
    status === "VALIDATED_PENDING_PROCESSING" ||
    status === "PENDING" ||
    status === "PENDING_REVIEW_HOLD"
  ) {
    return "pending";
  }
  return "settled";
}

function buildHopExplanation({
  kind,
  fromBank,
  toBank,
  reservationBank,
  txnAmountPaise,
  attributedFlowPaise,
  senderReservedPaise,
  exitClassification,
}) {
  const fromName = formatBankName(fromBank);
  const toName = formatBankName(toBank);
  const flowNote =
    typeof attributedFlowPaise === "number" &&
    typeof txnAmountPaise === "number" &&
    attributedFlowPaise !== txnAmountPaise &&
    attributedFlowPaise > 0
      ? ` Attributed suspicious flow: ${formatInrFromPaise(attributedFlowPaise)}.`
      : "";

  switch (kind) {
    case "boundary":
      return `Synthetic trace-boundary exit from ${fromName} (${exitClassification || "EXPLICIT_EXIT"}). No destination ledger credit recorded.${flowNote}`;
    case "held":
      return `Held at ${formatBankName(reservationBank || fromBank)}: ${formatInrFromPaise(senderReservedPaise ?? txnAmountPaise)} reserved at sender; ${toName} received ₹0.00.${flowNote}`;
    case "released":
      return `Sender reservation released at ${formatBankName(reservationBank || fromBank)}; does not settle or credit ${toName}.`;
    case "pending":
      return `Attempted transfer from ${fromName} to ${toName} accepted for processing — not settled (destination credited: ₹0.00).`;
    default:
      return `Settled transfer from ${fromName} to ${toName}.${flowNote}`;
  }
}

/**
 * Normalize one backend TraceHop (src/mulenet/trace_contracts.py) into canonical
 * display fields consumed by TraceGraph and TraceTimeline.
 */
export function normalizeTraceHop(hop, index = 0) {
  const fromToken = hop.from_token || hop.src_account_token || null;
  const toToken = hop.to_token || hop.dst_account_token || null;
  const fromBank = hop.from_bank || hop.src_bank || null;
  const toBank = hop.to_bank || hop.dst_bank || null;
  const txnAmountPaise =
    typeof hop.txn_amount_paise === "number"
      ? hop.txn_amount_paise
      : typeof hop.amount_paise === "number"
        ? hop.amount_paise
        : null;
  const attributedFlowPaise =
    typeof hop.attributed_flow_paise === "number" ? hop.attributed_flow_paise : null;
  const ts = typeof hop.ts === "number" ? hop.ts : typeof hop.effective_ts === "number" ? hop.effective_ts : null;
  const kind = classifyHopKind(hop, toBank, toToken);
  const txnId = hop.txn_id || `TXN-${index + 1}`;
  const eventType = hop.event_type || hop.status || "EVENT";

  return {
    index,
    hopNumber: hop.hop ?? index + 1,
    eventId: hop.event_id || `${txnId}:${hop.event_order ?? index}`,
    eventOrder: hop.event_order ?? index,
    txnId,
    ts,
    deltaSec: hop.delta_sec ?? null,
    eventType,
    status: hop.status || eventType,
    visualKind: kind,
    isBoundaryExit: kind === "boundary",
    isSeed: Boolean(hop.is_seed),
    fromToken,
    fromBank,
    fromBankName: formatBankName(fromBank),
    toToken,
    toBank,
    toBankName: formatBankName(toBank),
    txnAmountPaise,
    attributedFlowPaise,
    channel: hop.channel || "—",
    reservationBank: hop.reservation_bank || null,
    senderReservedPaise: hop.sender_reserved_paise ?? null,
    destinationCreditedPaise: hop.destination_credited_paise ?? null,
    exitClassification: hop.exit_classification || null,
    attributionAction: hop.attribution_action || null,
    doubleCounted: Boolean(hop.double_counted),
    historySource: hop.history_source || null,
    explanation: buildHopExplanation({
      kind,
      fromBank,
      toBank,
      reservationBank: hop.reservation_bank,
      txnAmountPaise,
      attributedFlowPaise,
      senderReservedPaise: hop.sender_reserved_paise,
      exitClassification: hop.exit_classification,
    }),
  };
}

/**
 * Group chronological lifecycle hops by txn_id for the graph while preserving
 * all ordered lifecycle events for the timeline.
 */
export function normalizeTraceData(hops = []) {
  const rawList = Array.isArray(hops) ? hops : [];
  const timelineEvents = rawList
    .map((hop, idx) => normalizeTraceHop(hop, idx))
    .sort((a, b) => {
      const tsDiff = (a.ts ?? 0) - (b.ts ?? 0);
      if (tsDiff !== 0) return tsDiff;
      const ordDiff = (a.eventOrder ?? 0) - (b.eventOrder ?? 0);
      if (ordDiff !== 0) return ordDiff;
      return a.hopNumber - b.hopNumber;
    });

  const txMap = new Map();
  timelineEvents.forEach((ev, timelineIdx) => {
    let group = txMap.get(ev.txnId);
    if (!group) {
      group = {
        txnId: ev.txnId,
        transferNumber: txMap.size + 1,
        fromToken: ev.fromToken,
        fromBank: ev.fromBank,
        fromBankName: ev.fromBankName,
        toToken: ev.toToken,
        toBank: ev.toBank,
        toBankName: ev.toBankName,
        txnAmountPaise: ev.txnAmountPaise,
        attributedFlowPaise: ev.attributedFlowPaise,
        senderReservedPaise: ev.senderReservedPaise,
        destinationCreditedPaise: ev.destinationCreditedPaise,
        reservationBank: ev.reservationBank,
        channel: ev.channel,
        isSeed: ev.isSeed,
        visualKind: ev.visualKind,
        isBoundaryExit: ev.isBoundaryExit,
        exitClassification: ev.exitClassification,
        attributionAction: ev.attributionAction,
        status: ev.status,
        eventType: ev.eventType,
        ts: ev.ts,
        latestTimelineIndex: timelineIdx,
        lifecycleEvents: [],
      };
      txMap.set(ev.txnId, group);
    }

    group.lifecycleEvents.push(ev);
    // Latest lifecycle transition governs the transaction's authoritative edge state
    group.visualKind = ev.visualKind;
    group.isBoundaryExit = group.isBoundaryExit || ev.isBoundaryExit;
    group.status = ev.status;
    group.eventType = ev.eventType;
    group.ts = ev.ts ?? group.ts;
    group.latestTimelineIndex = timelineIdx;
    if (typeof ev.txnAmountPaise === "number") group.txnAmountPaise = ev.txnAmountPaise;
    if (typeof ev.attributedFlowPaise === "number" && (ev.attributedFlowPaise > 0 || group.attributedFlowPaise == null)) {
      group.attributedFlowPaise = ev.attributedFlowPaise;
    }
    if (ev.reservationBank) group.reservationBank = ev.reservationBank;
    if (ev.senderReservedPaise != null) group.senderReservedPaise = ev.senderReservedPaise;
    if (ev.destinationCreditedPaise != null) group.destinationCreditedPaise = ev.destinationCreditedPaise;
    if (ev.exitClassification) group.exitClassification = ev.exitClassification;
    if (ev.attributionAction) group.attributionAction = ev.attributionAction;
  });

  const transactions = Array.from(txMap.values());
  return { transactions, timelineEvents };
}

function buildEdgeLabel(tx) {
  const amt = formatInrFromPaise(tx.txnAmountPaise);
  const hasDistinctFlow =
    typeof tx.attributedFlowPaise === "number" &&
    tx.attributedFlowPaise > 0 &&
    tx.attributedFlowPaise !== tx.txnAmountPaise;
  const flowSuffix = hasDistinctFlow ? ` · Flow ${formatInrFromPaise(tx.attributedFlowPaise)}` : "";

  switch (tx.visualKind) {
    case "held":
      return `#${tx.transferNumber} · ${amt} (Held at ${tx.reservationBank || tx.fromBank} · ₹0 credited)`;
    case "pending":
      return `#${tx.transferNumber} · ${amt} (Pending · ₹0 credited)`;
    case "boundary":
      return `#${tx.transferNumber} · ${amt} (Boundary Exit)${flowSuffix}`;
    case "released":
      return `#${tx.transferNumber} · ${amt} (Released)`;
    default:
      return `#${tx.transferNumber} · ${amt}${flowSuffix}`;
  }
}

/**
 * Build Cytoscape elements grouped by transaction identity using stable account
 * tokens and bank context. Never fabricates SRC-0 / DST-1 nodes when tokens exist.
 */
export function buildTraceGraphElements(hops = [], selectedSelection = null) {
  const { transactions } = normalizeTraceData(hops);
  const nodesMap = new Map();
  const edges = [];

  const reservedSourceTokens = new Set(
    transactions.filter((tx) => tx.visualKind === "held" && tx.fromToken).map((tx) => tx.fromToken)
  );

  let selectedTxnId = null;
  if (typeof selectedSelection === "string") {
    selectedTxnId = selectedSelection;
  } else if (typeof selectedSelection === "number" && transactions[selectedSelection]) {
    selectedTxnId = transactions[selectedSelection].txnId;
  }

  for (const tx of transactions) {
    const srcId = tx.fromToken || `${tx.fromBank || "BANK"}:${tx.txnId}:src`;
    const dstId = tx.toToken || (tx.isBoundaryExit ? `BOUNDARY:${tx.txnId}` : `${tx.toBank || "BANK"}:${tx.txnId}:dst`);

    if (!nodesMap.has(srcId)) {
      const srcIsReserved = reservedSourceTokens.has(srcId);
      nodesMap.set(srcId, {
        data: {
          id: srcId,
          bank: tx.fromBank,
          tokenShort: shortenToken(srcId),
          label: `${tx.fromBank || tx.fromBankName}\n(${shortenToken(srcId)})`,
          kind: srcIsReserved ? "reserved" : tx.isSeed ? "seed" : "account",
        },
      });
    }

    if (!nodesMap.has(dstId)) {
      const dstIsReserved = reservedSourceTokens.has(dstId);
      nodesMap.set(dstId, {
        data: {
          id: dstId,
          bank: tx.toBank,
          tokenShort: shortenToken(dstId),
          label: tx.isBoundaryExit
            ? `Trace Boundary\n(Synthetic Exit)`
            : `${tx.toBank || tx.toBankName}\n(${shortenToken(dstId)})`,
          kind: tx.isBoundaryExit ? "boundary" : dstIsReserved ? "reserved" : "account",
        },
      });
    }

    edges.push({
      data: {
        id: `txn:${tx.txnId}`,
        txnId: tx.txnId,
        transferNumber: tx.transferNumber,
        source: srcId,
        target: dstId,
        label: buildEdgeLabel(tx),
        visualKind: tx.visualKind,
        selected: selectedTxnId === tx.txnId ? "true" : "false",
      },
    });
  }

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
    locations: trace.estimated_fund_locations || [],
  };
}
