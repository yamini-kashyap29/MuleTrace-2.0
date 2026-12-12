import React, { useEffect, useMemo, useRef } from "react";
import cytoscape from "cytoscape";
import {
  buildTraceGraphElements,
  normalizeTraceData,
} from "../utils/traceHelpers";

export { buildTraceGraphElements };

const GRAPH_STYLES = [
  {
    selector: "node",
    style: {
      label: "data(label)",
      "text-wrap": "wrap",
      "text-valign": "center",
      "text-halign": "center",
      "background-color": "#1e3a8a",
      "border-width": 2,
      "border-color": "#1d4ed8",
      color: "#ffffff",
      "font-size": "12px",
      "font-weight": 700,
      width: 96,
      height: 56,
      shape: "round-rectangle",
      padding: "8px",
    },
  },
  {
    selector: 'node[kind = "seed"]',
    style: {
      "background-color": "#0f766e",
      "border-color": "#0d9488",
    },
  },
  {
    selector: 'node[kind = "reserved"]',
    style: {
      "background-color": "#b45309",
      "border-width": 3,
      "border-color": "#f59e0b",
    },
  },
  {
    selector: 'node[kind = "boundary"]',
    style: {
      "background-color": "#334155",
      "border-color": "#64748b",
      shape: "diamond",
      width: 108,
      height: 68,
    },
  },
  {
    selector: "edge",
    style: {
      width: 3,
      "line-color": "#2563eb",
      "target-arrow-color": "#2563eb",
      "target-arrow-shape": "triangle",
      "arrow-scale": 1.2,
      "curve-style": "bezier",
      "control-point-step-size": 52,
      label: "data(label)",
      "font-size": "11px",
      "font-weight": 600,
      color: "#0f172a",
      "text-rotation": "autorotate",
      "text-margin-y": -10,
      "text-background-color": "#ffffff",
      "text-background-opacity": 0.94,
      "text-background-padding": "3px",
      "text-border-width": 1,
      "text-border-color": "#e2e8f0",
      "text-border-opacity": 1,
    },
  },
  {
    selector: 'edge[visualKind = "held"]',
    style: {
      "line-style": "dashed",
      "line-dash-pattern": [8, 5],
      "line-color": "#d97706",
      "target-arrow-color": "#d97706",
    },
  },
  {
    selector: 'edge[visualKind = "pending"]',
    style: {
      "line-style": "dotted",
      "line-color": "#64748b",
      "target-arrow-color": "#64748b",
    },
  },
  {
    selector: 'edge[visualKind = "boundary"]',
    style: {
      "line-style": "dashed",
      "line-dash-pattern": [6, 4],
      "line-color": "#475569",
      "target-arrow-color": "#475569",
    },
  },
  {
    selector: 'edge[visualKind = "released"]',
    style: {
      "line-style": "dashed",
      "line-color": "#0d9488",
      "target-arrow-color": "#0d9488",
    },
  },
  {
    selector: 'edge[selected = "true"]',
    style: {
      width: 4.5,
      "line-color": "#dc2626",
      "target-arrow-color": "#dc2626",
      "text-border-color": "#dc2626",
      "z-index": 20,
    },
  },
  {
    selector: "edge.newly-added",
    style: {
      width: 5,
      "line-color": "#0d9488",
      "target-arrow-color": "#0d9488",
    },
  },
];

export default function TraceGraph({
  hops = [],
  selectedTxnId = null,
  onSelectTxn = null,
  scenarioId = null,
  generation = null,
}) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);
  const onSelectRef = useRef(onSelectTxn);
  const resetKeyRef = useRef(null);

  onSelectRef.current = onSelectTxn;

  const { transactions, timelineEvents } = useMemo(
    () => normalizeTraceData(hops),
    [hops]
  );

  const elements = useMemo(
    () => buildTraceGraphElements(hops, selectedTxnId),
    [hops, selectedTxnId]
  );

  // Initialize persistent Cytoscape instance once per container / scenario-generation reset
  useEffect(() => {
    if (!containerRef.current) return undefined;
    const nextResetKey = `${scenarioId || ""}::${generation ?? ""}`;
    resetKeyRef.current = nextResetKey;

    const cy = cytoscape({
      container: containerRef.current,
      elements: [],
      style: GRAPH_STYLES,
      minZoom: 0.4,
      maxZoom: 2.2,
      wheelSensitivity: 0.25,
    });

    cy.on("tap", "edge", (evt) => {
      const txnId = evt.target.data("txnId");
      if (txnId && onSelectRef.current) {
        onSelectRef.current(txnId);
      }
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [scenarioId, generation]);

  // Incrementally sync elements and preserve existing node positions
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const prefersReducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    const desiredIds = new Set(elements.map((el) => el.data.id));
    let topologyChanged = false;
    const newlyAddedEdges = [];

    cy.batch(() => {
      // Remove elements no longer in trace (e.g., reset)
      cy.elements().forEach((el) => {
        if (!desiredIds.has(el.id())) {
          el.remove();
          topologyChanged = true;
        }
      });

      // Add or update nodes first, then edges
      for (const el of elements) {
        if (el.data.source) continue;
        const existing = cy.getElementById(el.data.id);
        if (existing.length > 0) {
          existing.data(el.data);
        } else {
          cy.add(el);
          topologyChanged = true;
        }
      }

      for (const el of elements) {
        if (!el.data.source) continue;
        const existing = cy.getElementById(el.data.id);
        if (existing.length > 0) {
          existing.data(el.data);
        } else {
          const added = cy.add(el);
          newlyAddedEdges.push(added);
          topologyChanged = true;
        }
      }
    });

    if (topologyChanged && cy.nodes().length > 0) {
      cy.layout({
        name: "breadthfirst",
        directed: true,
        padding: 36,
        spacingFactor: 1.45,
        animate: !prefersReducedMotion,
        animationDuration: 300,
      }).run();
      cy.fit(undefined, 32);
    }

    if (newlyAddedEdges.length > 0 && !prefersReducedMotion) {
      newlyAddedEdges.forEach((edge) => edge.addClass("newly-added"));
      const timer = setTimeout(() => {
        newlyAddedEdges.forEach((edge) => {
          if (!edge.removed()) edge.removeClass("newly-added");
        });
      }, 950);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [elements]);

  return (
    <div className="inv-card">
      <div className="inv-section-header">
        <div>
          <h2 className="inv-section-title">Fund Journey Graph</h2>
          <p className="inv-subtitle">
            {transactions.length} distinct {transactions.length === 1 ? "transfer" : "transfers"} across{" "}
            {timelineEvents.length} lifecycle {timelineEvents.length === 1 ? "event" : "events"} · click any edge to highlight its timeline
          </p>
        </div>
        <div className="inv-toolbar">
          <button
            type="button"
            className="inv-btn"
            aria-label="Zoom in"
            onClick={() => {
              const cy = cyRef.current;
              if (cy) cy.zoom({ level: Math.min(2.2, cy.zoom() * 1.2), renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
            }}
          >
            + Zoom
          </button>
          <button
            type="button"
            className="inv-btn"
            aria-label="Zoom out"
            onClick={() => {
              const cy = cyRef.current;
              if (cy) cy.zoom({ level: Math.max(0.4, cy.zoom() * 0.82), renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
            }}
          >
            − Zoom
          </button>
          <button
            type="button"
            className="inv-btn"
            onClick={() => cyRef.current?.fit(undefined, 32)}
          >
            Fit graph
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        className="inv-graph-canvas"
        aria-label="Chronological fund journey graph"
      />

      <div className="inv-legend" aria-label="Graph legend">
        <span className="inv-legend-item">
          <span className="inv-legend-line inv-legend-line--settled" /> Settled transfer
        </span>
        <span className="inv-legend-item">
          <span className="inv-legend-line inv-legend-line--held" /> Held (reserved at sender, ₹0 credited)
        </span>
        <span className="inv-legend-item">
          <span className="inv-legend-line inv-legend-line--pending" /> Pending attempt (₹0 credited)
        </span>
        <span className="inv-legend-item">
          <span className="inv-legend-line inv-legend-line--boundary" /> Trace boundary exit
        </span>
      </div>
    </div>
  );
}
