import React, { useEffect, useMemo, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { formatNumber } from "./bankModel.js";
import {
  BANK_COLOR_MAP,
  buildRingCytoElements,
  computeRingSummaryStats,
  formatInrCompact,
} from "./ringModel.js";

function RingMetric({ label, value }) {
  return (
    <div className="mt-analytics-metric">
      <span>{label}</span>
      <strong>{value == null ? "Unavailable" : formatNumber(value)}</strong>
    </div>
  );
}

function RingNetworkCanvas({ ringDetail }) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);
  const [includeNeighbors, setIncludeNeighbors] = useState(false);

  const neighborCount = useMemo(
    () => (Array.isArray(ringDetail?.nodes) ? ringDetail.nodes.filter((n) => !n.in_ring).length : 0),
    [ringDetail]
  );

  const elements = useMemo(
    () => buildRingCytoElements(ringDetail, { includeNeighbors }),
    [ringDetail, includeNeighbors]
  );

  useEffect(() => {
    if (!containerRef.current || !ringDetail?.network_available || elements.length === 0) {
      if (cyRef.current) {
        cyRef.current.destroy();
        cyRef.current = null;
      }
      return undefined;
    }

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            label: "data(label)",
            color: "#0f223d",
            "font-size": 11,
            "font-weight": 600,
            "text-wrap": "wrap",
            "text-valign": "bottom",
            "text-margin-y": 5,
            width: 34,
            height: 34,
            "border-width": 2,
            "border-color": "#ffffff",
          },
        },
        {
          selector: 'node[inRing = "no"]',
          style: {
            "border-style": "dashed",
            "border-color": "#475569",
            "border-width": 2,
            width: 26,
            height: 26,
            opacity: 0.78,
          },
        },
        {
          selector: "edge",
          style: {
            width: 2,
            "line-color": "#64748b",
            "target-arrow-color": "#64748b",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": 10,
            color: "#334e6b",
            "text-background-color": "#ffffff",
            "text-background-opacity": 0.9,
            "text-background-padding": 2,
          },
        },
        {
          selector: 'edge[internalToRing = "yes"]',
          style: {
            width: 2.5,
            "line-color": "#1d4ed8",
            "target-arrow-color": "#1d4ed8",
          },
        },
        {
          selector: 'edge[internalToRing = "no"]',
          style: {
            "line-style": "dashed",
            "line-color": "#94a3b8",
            "target-arrow-color": "#94a3b8",
            width: 1.5,
          },
        },
      ],
      layout: {
        name: "cose",
        animate: false,
        fit: true,
        padding: 28,
        nodeRepulsion: 5500,
        idealEdgeLength: 95,
      },
    });
    cy.userZoomingEnabled(true);
    cy.userPanningEnabled(true);
    cy.fit(undefined, 28);
    cyRef.current = cy;

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [ringDetail?.cluster, ringDetail?.network_available, elements]);

  function zoomBy(factor) {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: Math.max(0.25, Math.min(2.8, cy.zoom() * factor)),
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  }

  function fitNetwork() {
    if (cyRef.current) {
      cyRef.current.fit(undefined, 28);
    }
  }

  if (!ringDetail.network_available) {
    return (
      <div className="mt-empty-state">
        Detailed network visualization is unavailable for Ring #{ringDetail.cluster}:{" "}
        {ringDetail.network_unavailable_reason || "Account neighbourhood graph could not be retrieved."}
      </div>
    );
  }

  const edgesCount = elements.filter((el) => el.data?.source).length;

  return (
    <div className="mt-ring-graph-wrap">
      <div className="mt-ring-toolbar">
        <div className="mt-ring-legend" aria-label="Bank colour legend">
          {Object.entries(BANK_COLOR_MAP).map(([bank, color]) => (
            <span key={bank} className="mt-ring-legend-item">
              <i style={{ backgroundColor: color }} />
              {bank}
            </span>
          ))}
          {neighborCount > 0 && (
            <label className="mt-ring-toggle">
              <input
                type="checkbox"
                checked={includeNeighbors}
                onChange={(event) => setIncludeNeighbors(event.target.checked)}
              />
              Show outside neighbour context ({neighborCount})
            </label>
          )}
        </div>
        <div className="mt-ring-controls">
          <button type="button" className="mt-button secondary" onClick={() => zoomBy(1.25)}>
            Zoom +
          </button>
          <button type="button" className="mt-button secondary" onClick={() => zoomBy(0.8)}>
            Zoom -
          </button>
          <button type="button" className="mt-button secondary" onClick={fitNetwork}>
            Fit Network
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        className="mt-ring-canvas"
        role="img"
        aria-label={`Interactive Cytoscape network graph for historical Ring #${ringDetail.cluster}`}
      />
      <p className="mt-card-footnote">
        Confirmed ring members use solid bank colours; outside neighbourhood accounts (when shown) appear dashed.{" "}
        {edgesCount === 0
          ? "No connecting edges were returned within the neighbourhood query cap."
          : `Showing ${edgesCount} historical transaction relationship edge(s).`}
      </p>
    </div>
  );
}

export default function RingAnalyticsSection({ demoApi }) {
  const [ringsState, setRingsState] = useState({ status: "loading", data: null, error: "" });
  const [selectedCluster, setSelectedCluster] = useState(null);
  const [detailState, setDetailState] = useState({ status: "idle", data: null, error: "" });

  useEffect(() => {
    let active = true;
    setRingsState({ status: "loading", data: null, error: "" });
    if (!demoApi || typeof demoApi.rings !== "function") {
      setRingsState({ status: "error", data: null, error: "Historical ring summary route is unavailable." });
      return () => { active = false; };
    }
    demoApi
      .rings()
      .then((res) => {
        if (!active) return;
        setRingsState({ status: "ready", data: res, error: "" });
      })
      .catch((err) => {
        if (!active) return;
        setRingsState({
          status: "error",
          data: null,
          error: err instanceof Error ? err.message : "Historical ring detection data is unavailable.",
        });
      });
    return () => { active = false; };
  }, [demoApi]);

  async function selectRing(clusterId) {
    setSelectedCluster(clusterId);
    if (!demoApi || typeof demoApi.ringDetail !== "function") {
      setDetailState({ status: "error", data: null, error: "Ring network inspection endpoint is unavailable." });
      return;
    }
    setDetailState({ status: "loading", data: null, error: "" });
    try {
      const detail = await demoApi.ringDetail(clusterId);
      setDetailState({ status: "ready", data: detail, error: "" });
    } catch (err) {
      setDetailState({
        status: "error",
        data: null,
        error: err instanceof Error ? err.message : "Detailed ring network visualization is unavailable.",
      });
    }
  }

  const rings = Array.isArray(ringsState.data?.rings) ? ringsState.data.rings : [];
  const stats = useMemo(() => computeRingSummaryStats(ringsState.data), [ringsState.data]);

  return (
    <section className="mt-card mt-ring-section" aria-labelledby="mt-ring-title">
      <div className="mt-section-heading">
        <div>
          <p className="mt-eyebrow">HISTORICAL SYNTHETIC ANALYSIS · READ-ONLY COMMUNITY GRAPH</p>
          <h2 id="mt-ring-title">Mule Ring Detection — NetworkX &amp; Louvain</h2>
        </div>
        <div className="mt-badge-row">
          <span className="mt-badge neutral">Historical Synthetic Analysis</span>
          <span className="mt-badge neutral">Distinct from live MulePay</span>
        </div>
      </div>

      <p className="mt-muted-copy">
        NetworkX groups interconnected high-risk accounts into communities using Louvain community detection,
        helping investigators identify coordinated mule-account networks.
      </p>

      <div className="mt-ring-role-strip" aria-label="Pipeline role distinctions">
        <span><strong>XGBoost:</strong> individual account behaviour</span>
        <span><strong>GraphSAGE:</strong> graph-based risk learning</span>
        <span><strong>NetworkX:</strong> community detection</span>
        <span><strong>Cytoscape.js:</strong> visual representation</span>
        <span><strong>Ledger tracer:</strong> actual synthetic fund movement &amp; conservation</span>
      </div>

      {ringsState.status === "loading" && (
        <div className="mt-empty-state">Loading historical NetworkX ring communities…</div>
      )}

      {ringsState.status === "error" && (
        <div className="mt-error-state" role="alert">
          Historical ring analytics unavailable: {ringsState.error}
        </div>
      )}

      {ringsState.status === "ready" && (
        <>
          <div className="mt-analytics-metrics">
            <RingMetric label="Total detected mule rings" value={stats.totalRings} />
            <RingMetric label="Multi-bank rings" value={stats.multiBankRings} />
            <RingMetric label="Accounts in detected rings" value={stats.participatingAccounts} />
            <RingMetric label="Largest detected ring" value={stats.largestRingSize} />
          </div>

          {rings.length === 0 ? (
            <div className="mt-empty-state">No historical mule rings were returned by the backend.</div>
          ) : (
            <div className="mt-table-wrap">
              <table className="mt-table">
                <thead>
                  <tr>
                    <th>Ring</th>
                    <th>Members</th>
                    <th>Participating banks</th>
                    <th>Avg risk score</th>
                    <th>Max risk score</th>
                    <th>Internal edges</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {rings.map((ring) => {
                    const isSelected = selectedCluster === ring.cluster;
                    return (
                      <tr key={ring.cluster} className={isSelected ? "is-selected" : ""}>
                        <td><strong>Ring #{ring.cluster}</strong></td>
                        <td>{formatNumber(ring.size)}</td>
                        <td>{Array.isArray(ring.banks) && ring.banks.length ? ring.banks.join(", ") : "Unavailable"}</td>
                        <td>{typeof ring.mean_risk === "number" ? ring.mean_risk.toFixed(4) : "Unavailable"}</td>
                        <td>{typeof ring.max_risk === "number" ? ring.max_risk.toFixed(4) : "Unavailable"}</td>
                        <td>{ring.internal_edges == null ? "Unavailable" : formatNumber(ring.internal_edges)}</td>
                        <td>
                          <button
                            type="button"
                            className={`mt-button ${isSelected ? "" : "secondary"}`}
                            onClick={() => selectRing(ring.cluster)}
                          >
                            {isSelected ? "Viewing Network" : "View Network"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {selectedCluster !== null && (
            <div className="mt-ring-detail-box">
              <div className="mt-section-heading">
                <div>
                  <p className="mt-eyebrow">SELECTED COMMUNITY · RING #{selectedCluster}</p>
                  <h3>Network visualization &amp; member summary</h3>
                </div>
                {detailState.data?.summary && (
                  <span className="mt-badge neutral">
                    {detailState.data.summary.size} members · {detailState.data.summary.banks.join(", ")}
                  </span>
                )}
              </div>

              {detailState.status === "loading" && (
                <div className="mt-empty-state">Loading Cytoscape network for Ring #{selectedCluster}…</div>
              )}

              {detailState.status === "error" && (
                <div className="mt-error-state" role="alert">
                  Detailed network visualization is unavailable: {detailState.error}
                </div>
              )}

              {detailState.status === "ready" && detailState.data && (
                <>
                  <RingNetworkCanvas ringDetail={detailState.data} />
                  {Array.isArray(detailState.data.members) && detailState.data.members.length > 0 && (
                    <details className="mt-technical">
                      <summary>Pseudonymized ring member accounts ({detailState.data.members.length})</summary>
                      <div className="mt-ring-member-list">
                        {detailState.data.members.map((m) => (
                          <div key={m.account_ref} className="mt-evidence-row">
                            <span>{m.label} ({m.bank})</span>
                            <strong>
                              {typeof m.risk === "number" ? `Score ${m.risk.toFixed(4)}` : "Unavailable"}
                            </strong>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
