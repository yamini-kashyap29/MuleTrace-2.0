import React, { useEffect, useMemo, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { formatNumber } from "./bankModel.js";
import {
  BANK_COLOR_MAP,
  buildRingCytoElements,
  computeRingSummaryStats,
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
  const [showLabels, setShowLabels] = useState(false);
  const [selection, setSelection] = useState(null);
  const neighborCount = (ringDetail.nodes || []).filter(n => !n.in_ring).length;
  const elements = useMemo(() => buildRingCytoElements(ringDetail, { includeNeighbors }).map(el => {
    if (el.data.source) return el;
    return {...el, data:{...el.data, compactLabel:el.data.bank, accountLabel:el.data.label.split("\n")[0]}};
  }), [ringDetail, includeNeighbors]);
  const coverage = useMemo(() => {
    const internal = buildRingCytoElements(ringDetail).filter(el => el.data.source);
    const pairs = new Set(internal.map(el => JSON.stringify([el.data.source,el.data.target].sort())));
    const attached = new Set(internal.flatMap(el => [el.data.source,el.data.target]));
    return { directed:internal.length, pairs:pairs.size, isolated:(ringDetail.nodes || []).filter(n=>n.in_ring && !attached.has(n.id)).length };
  }, [ringDetail]);

  useEffect(() => {
    setSelection(null);
    if (!containerRef.current || !ringDetail.network_available || !elements.length) return undefined;
    const cy = cytoscape({
      container:containerRef.current, elements,
      style:[
        {selector:"node",style:{"background-color":"data(color)",label:"data(compactLabel)",color:"#fff","font-size":9,"font-weight":700,"text-valign":"center","text-halign":"center",width:32,height:32,"border-width":2,"border-color":"#fff"}},
        {selector:'node[inRing = "no"]',style:{"border-style":"dashed","border-color":"#475569",width:24,height:24,"font-size":7}},
        {selector:"edge",style:{width:1.5,"line-color":"#64748b","target-arrow-color":"#64748b","target-arrow-shape":"triangle","curve-style":"bezier",label:"","font-size":9,color:"#334e6b","text-background-color":"#fff","text-background-opacity":0.95,"text-background-padding":2}},
        {selector:'edge[internalToRing = "yes"]',style:{width:2,"line-color":"#1d4ed8","target-arrow-color":"#1d4ed8"}},
        {selector:'edge[internalToRing = "no"]',style:{"line-style":"dashed","line-color":"#94a3b8","target-arrow-color":"#94a3b8"}},
        {selector:"node:selected",style:{"border-width":4,"border-color":"#0f172a"}},
        {selector:"edge:selected",style:{width:4,"line-color":"#0f766e","target-arrow-color":"#0f766e",label:"data(label)"}}
      ],
      layout:{name:"cose",animate:false,fit:true,padding:34,nodeRepulsion:12000,idealEdgeLength:130,nodeOverlap:35,componentSpacing:100,nodeDimensionsIncludeLabels:true},
      minZoom:0.05,maxZoom:3
    });
    cyRef.current=cy;
    cy.on("tap","node, edge",(event)=>{
      const target=event.target;
      if(target.isNode()) {
        const d=target.data();
        setSelection({kind:"node",label:d.accountLabel,bank:d.bank,risk:d.risk,inRing:d.inRing});
      } else {
        const d=target.data();
        setSelection({kind:"edge",label:d.label,source:target.source().data("accountLabel"),target:target.target().data("accountLabel"),inRing:d.internalToRing});
      }
    });
    cy.on("tap",event=>{if(event.target===cy)setSelection(null);});
    cy.fit(undefined,34);
    return ()=>{cy.destroy();if(cyRef.current===cy)cyRef.current=null;};
  },[ringDetail,elements]);

  useEffect(()=>{
    const cy=cyRef.current;
    if(cy) {
      cy.edges().style("label",showLabels ? "data(label)" : "");
      if(!showLabels) cy.edges().removeStyle("label");
    }
  },[showLabels,elements]);

  const zoomBy=factor=>{
    const cy=cyRef.current;
    if(cy)cy.zoom({level:Math.max(0.05,Math.min(3,cy.zoom()*factor)),renderedPosition:{x:cy.width()/2,y:cy.height()/2}});
  };
  if(!ringDetail.network_available)return <div className="mt-empty-state">Detailed network unavailable: {ringDetail.network_unavailable_reason || "Account neighbourhood graph could not be retrieved."}</div>;
  const expected=ringDetail.summary?.internal_edges;
  const partial=Number.isSafeInteger(expected) && coverage.pairs<expected;
  return <div className="mt-ring-graph-wrap">
    <div className="mt-ring-toolbar">
      <div className="mt-ring-legend" aria-label="Bank colour legend">{Object.entries(BANK_COLOR_MAP).map(([bank,color])=><span key={bank} className="mt-ring-legend-item"><i style={{backgroundColor:color}}/>{bank}</span>)}</div>
      <div className="mt-ring-controls">
        <button type="button" className="mt-button secondary" onClick={()=>zoomBy(1.25)}>Zoom +</button>
        <button type="button" className="mt-button secondary" onClick={()=>zoomBy(0.8)}>Zoom -</button>
        <button type="button" className="mt-button secondary" onClick={()=>cyRef.current?.fit(undefined,34)}>Fit Network</button>
      </div>
    </div>
    <div className="mt-ring-toolbar">
      <span className="mt-ring-toggle"><label><input type="checkbox" checked={showLabels} onChange={e=>setShowLabels(e.target.checked)}/> Show edge labels</label></span>
      {neighborCount>0 && <label className="mt-ring-toggle"><input type="checkbox" checked={includeNeighbors} onChange={e=>setIncludeNeighbors(e.target.checked)}/> Show outside neighbours ({neighborCount})</label>}
    </div>
    <div className="mt-ring-coverage"><strong>Internal relationship coverage: {coverage.pairs} / {expected ?? "unavailable"} undirected pairs</strong><span>{coverage.directed} directed relationships returned · {coverage.isolated} members with no visible internal connection.</span>
      {partial && <span>Partial view: the gateway samples bounded neighbourhoods from up to three high-risk members. Missing relationships are not fabricated; these members still belong to the historical community.</span>}
    </div>
    <div ref={containerRef} className="mt-ring-canvas mt-ring-readable" role="img" aria-label={`Historical Ring #${ringDetail.cluster} interactive network`}/>
    <div className="mt-ring-inspector" aria-live="polite">
      {!selection ? <span>Select an account or arrow to inspect its evidence. Bank codes are shown inside nodes to avoid overlapping labels.</span> : selection.kind==="node" ? <><strong>{selection.label}</strong><span>Bank: {selection.bank} · {selection.inRing==="yes"?"Ring member":"Outside neighbour"}</span><span>Risk ranking: {typeof selection.risk==="number" && Number.isFinite(selection.risk)?selection.risk.toFixed(4):"Unavailable"}</span></> : <><strong>{selection.source} → {selection.target}</strong><span>{selection.label || "Transaction amount/count unavailable"}</span><span>{selection.inRing==="yes"?"Internal relationship":"Outside-ring relationship"}</span></>}
    </div>
    <small className="mt-card-footnote">Solid nodes: confirmed members. Dashed nodes: optional outside context. This is historical transaction evidence, not chronological fund tracing.</small>
  </div>;
}

export default function RingAnalyticsSection({ demoApi }) {
  const [ringsState, setRingsState] = useState({ status: "loading", data: null, error: "" });
  const [selectedCluster, setSelectedCluster] = useState(null);
  const [detailState, setDetailState] = useState({ status: "idle", data: null, error: "" });
  const requestRef = useRef(0);

  useEffect(() => {
    let active = true;
    requestRef.current += 1;
    setSelectedCluster(null);
    setDetailState({status:"idle",data:null,error:""});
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
    return () => { active = false; requestRef.current += 1; };
  }, [demoApi]);

  async function selectRing(clusterId) {
    const requestId = ++requestRef.current;
    setSelectedCluster(clusterId);
    if (clusterId === null) { setDetailState({status:"idle",data:null,error:""}); return; }
    if (!demoApi || typeof demoApi.ringDetail !== "function") {
      setDetailState({ status: "error", data: null, error: "Ring network inspection endpoint is unavailable." });
      return;
    }
    setDetailState({ status: "loading", data: null, error: "" });
    try {
      const detail = await demoApi.ringDetail(clusterId);
      if (requestId !== requestRef.current) return;
      setDetailState({ status: "ready", data: detail, error: "" });
    } catch (err) {
      if (requestId !== requestRef.current) return;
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

      <details className="mt-analytics-disclosure"><summary>How the technologies work together</summary>
      <div className="mt-ring-role-strip" aria-label="Pipeline role distinctions">
        <span><strong>XGBoost:</strong> individual account behaviour</span>
        <span><strong>GraphSAGE:</strong> graph-based risk learning</span>
        <span><strong>NetworkX:</strong> community detection</span>
        <span><strong>Cytoscape.js:</strong> visual representation</span>
        <span><strong>Ledger tracer:</strong> actual synthetic fund movement &amp; conservation</span>
      </div>

      </details>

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
            <>
            <label className="mt-analytics-select">Select a mule community
              <select value={selectedCluster ?? ""} onChange={e=>selectRing(e.target.value === "" ? null : Number(e.target.value))}>
                <option value="">Choose a ring</option>
                {rings.map(r=><option key={r.cluster} value={r.cluster}>Ring #{r.cluster} — {r.size} members</option>)}
              </select>
            </label>
            <details className="mt-analytics-disclosure"><summary>All detected mule-ring records ({rings.length})</summary>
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
            </details></>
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
                    {detailState.data.summary.size} members · {(detailState.data.summary.banks || []).join(", ")}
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
                  <RingNetworkCanvas key={selectedCluster} ringDetail={detailState.data} />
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
