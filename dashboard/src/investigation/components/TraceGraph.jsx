import React, { useEffect, useRef } from "react";
import cytoscape from "cytoscape";
import { formatInrFromPaise } from "../utils/formatters";

/**
 * Build Cytoscape elements from backend trace hops.
 * Preserves distinct account nodes even when multiple accounts share a bank.
 */
export function buildTraceGraphElements(hops = [], selectedHopIndex = null) {
  const nodesMap = new Map();
  const edges = [];

  hops.forEach((hop, idx) => {
    const srcId = hop.src_account_token || `${hop.src_bank || "SRC"}-${idx}`;
    const isBoundary = String(hop.status || "").toUpperCase() === "BOUNDARY_EXIT" || hop.is_boundary_exit;
    const dstId = isBoundary
      ? `BOUNDARY-${hop.dst_account_token || idx}`
      : hop.dst_account_token || `${hop.dst_bank || "DST"}-${idx}`;

    if (!nodesMap.has(srcId)) {
      nodesMap.set(srcId, {
        data: {
          id: srcId,
          label: `${hop.src_bank || "Bank"}\n(${srcId.slice(0, 6)})`,
          kind: String(hop.status || "").toUpperCase() === "HELD" ? "reserved" : "account",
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
    const isHeldOrPending = statusUpper === "HELD" || statusUpper === "PENDING" || statusUpper === "VALIDATED_PENDING_PROCESSING";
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

export default function TraceGraph({ hops = [], selectedHopIndex = null, onSelectHop }) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);

  useEffect(() => {
    if (!containerRef.current) return undefined;
    const prefersReducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    const cy = cytoscape({
      container: containerRef.current,
      elements: buildTraceGraphElements(hops, selectedHopIndex),
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "text-wrap": "wrap",
            "text-valign": "center",
            "background-color": "#1d4ed8",
            color: "#ffffff",
            "font-size": "10px",
            width: 64,
            height: 64,
          },
        },
        {
          selector: 'node[kind = "reserved"]',
          style: {
            "background-color": "#d97706",
            "border-width": 3,
            "border-color": "#92400e",
          },
        },
        {
          selector: 'node[kind = "boundary"]',
          style: {
            "background-color": "#4b5563",
            shape: "diamond",
          },
        },
        {
          selector: "edge",
          style: {
            width: 2.5,
            "line-color": "#2563eb",
            "target-arrow-color": "#2563eb",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": "9px",
            "text-background-color": "#ffffff",
            "text-background-opacity": 0.85,
          },
        },
        {
          selector: 'edge[edgeStyle = "dashed"]',
          style: {
            "line-style": "dashed",
            "line-color": "#9ca3af",
            "target-arrow-color": "#9ca3af",
          },
        },
        {
          selector: 'edge[selected = "true"]',
          style: {
            width: 4,
            "line-color": "#dc2626",
            "target-arrow-color": "#dc2626",
          },
        },
      ],
      layout: {
        name: "breadthfirst",
        directed: true,
        padding: 20,
        animate: !prefersReducedMotion,
      },
    });

    cy.on("tap", "edge", (evt) => {
      const id = evt.target.id();
      const idx = Number(id.replace("edge-", ""));
      if (Number.isInteger(idx) && onSelectHop) onSelectHop(idx);
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [hops, selectedHopIndex, onSelectHop]);

  return (
    <div className="inv-card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
        <strong>Fund Journey Graph</strong>
        <button
          type="button"
          className="inv-btn"
          onClick={() => cyRef.current?.fit(undefined, 20)}
        >
          Fit graph
        </button>
      </div>
      <div
        ref={containerRef}
        style={{ width: "100%", height: "300px", border: "1px solid #e5e7eb", borderRadius: "0.375rem" }}
        aria-label="Chronological fund journey graph"
      />
    </div>
  );
}
