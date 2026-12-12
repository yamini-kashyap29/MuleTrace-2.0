import React from "react";

const grid = {display:"grid",gridTemplateColumns:"repeat(auto-fit, minmax(min(100%, 180px), 1fr))",gap:"0.75rem"};
const tile = {minWidth:0,border:"1px solid #cbd5e1",borderRadius:"8px",padding:"0.75rem",overflowWrap:"anywhere"};
const steps = [
  ["1. Pair and pay","Use the phone pairing control above. Submit a synthetic payment.","React · QRCode · FastAPI","/bank"],
  ["2. Inspect the payment","Check status, local risk score and SHAP evidence.","XGBoost · SHAP · SQLite","/bank/payments"],
  ["3. Review unusual activity","Inspect actual alerts and available review evidence.","Python · behavioural rules","/bank/alerts"],
  ["4. Verify security","Run the four security checks on Overview.","HMAC-SHA256 · nonce · idempotency","/bank"],
  ["5. Explore technical evidence","Compare model benchmarks and historical ring evidence.","PyTorch · FedAvg · NetworkX","/bank/analytics"],
  ["6. Trace and protect funds","Run the independent synthetic investigation scenarios.","Ledger tracing · Cytoscape.js","/bank/investigate"],
  ["7. Verify accountability","Inspect the authorized audit history.","SHA-256 hash chain","/bank/audit"],
];

export function DemoGuide() {
  return <details className="mt-card">
    <summary style={{cursor:"pointer",fontWeight:700}}>Demonstration guide · feature and technology walkthrough</summary>
    <p>Follow the steps in order. Primary synthetic payments and scenario replay are separate.</p>
    <div style={grid}>{steps.map(([title,description,tech,route])=><article key={title} style={tile}>
      <strong>{title}</strong><p>{description}</p><small>{tech}</small>
      <p><a href={"#"+route}>Open workspace</a></p>
    </article>)}</div>
  </details>;
}

const metricKeys = [["PR-AUC","pr_auc"],["Recall at 1% FPR","recall@1%fpr"],["Precision at top 5%","precision@5%"],["Ring recall at top 5%","ring_recall@5%"]];
const modelNames = {typology_rule:"Rules",per_bank_xgboost:"XGBoost",FedGraphSAGE:"FedGraphSAGE",integrated_hybrid:"Hybrid"};
const count = v => Number.isSafeInteger(v) && v >= 0 ? v.toLocaleString("en-IN") : "Unavailable";
const rate = v => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1 ? v : null;

export function BenchmarkVisuals({data}) {
  const protocol = data?.protocol || {};
  const rows = Array.isArray(data?.results) ? data.results.filter(r=>r && typeof r==="object") : [];
  const clients = Array.isArray(protocol.fedavg_clients_per_round) ? protocol.fedavg_clients_per_round : [];
  return <div style={{display:"grid",gap:"1rem",minWidth:0}}>
    <section aria-label="Federated learning evidence">
      <h3>Federated learning · recorded B4 experiment</h3>
      <p>Bank-local model training → parameter aggregation (FedAvg) → shared GraphSAGE model.</p>
      <div style={grid}>
        {[["Completed rounds",protocol.fedavg_rounds_completed],["Client updates",protocol.fedavg_client_updates],["Model parameters",protocol.fedavg_model_parameters],["Raw records exchanged",protocol.fedavg_records_exchanged]].map(([label,value])=><div key={label} style={tile}><small>{label}</small><div><strong>{count(value)}</strong></div></div>)}
      </div>
      {clients.length>0 && <div style={{display:"flex",flexWrap:"wrap",gap:"0.5rem",marginTop:"0.75rem"}}>{clients.map((n,i)=><span key={i} style={tile}>Round {i+1}: {count(n)} clients</span>)}</div>}
      <p className="mt-muted-copy">Historical, in-process synthetic experiment; not live bank-to-bank training or a guarantee of privacy.</p>
    </section>
    {rows.length>0 && <section aria-label="Model metric comparison">
      <h3>Compare measured model performance</h3>
      <div style={grid}>{metricKeys.map(([label,key])=><div key={key} style={tile}>
        <strong>{label}</strong>
        {rows.map((row,i)=>{const v=rate(row[key]);return <div key={i} style={{marginTop:"0.65rem"}}>
          <div style={{display:"flex",justifyContent:"space-between",gap:"0.5rem",flexWrap:"wrap"}}><small>{modelNames[row.model]||row.name||row.model||"Model"}</small><small>{v===null?"Unavailable":(v*100).toFixed(2)+"%"}</small></div>
          {v!==null && <div aria-hidden="true" style={{background:"#e2e8f0",borderRadius:"4px",height:"9px",overflow:"hidden"}}><div style={{background:"#2563eb",width:(v*100)+"%",height:"100%"}}/></div>}
        </div>;})}
      </div>)}</div>
      <p className="mt-muted-copy">Measured on the synthetic benchmark only. Ranking scores are not fraud probabilities.</p>
    </section>}
  </div>;
}

const value = v => typeof v==="string" && v.length ? v : typeof v==="number" && Number.isFinite(v) ? String(v) : "Unavailable";
const money = v => Number.isSafeInteger(v) ? new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR"}).format(v/100) : "Unavailable";

export function InvestigationSummary({scenarioId,status,traceData,caseData,ledgerResult,busy}) {
  if(busy || !status || !traceData?.trace || traceData.scenario_id!==scenarioId || traceData.generation!==status.generation || status.scenario_id!==scenarioId) return null;
  const t=traceData.trace;
  const c=caseData?.scenario_id===scenarioId ? caseData : null;
  const l=c ? ledgerResult : null;
  const rows=[
    ["Scenario",scenarioId],["Generation",value(status.generation)],
    ["Scenario step when viewed",value(status.current_step)],
    ["Trace history",value(traceData.history_status)],
    ["Original seed",money(t.seed_amount_paise)],
    ["Retained",money(t.retained_total_paise)],
    ["Reserved at sender",money(t.reserved_total_paise)],
    ["Exited boundary",money(t.exited_total_paise)],
    ["Unknown",money(t.unknown_total_paise)],
    ["Discrepancy",money(t.discrepancy_paise)],
    ["Case reference",value(c?.case_id)],["Evidence source",value(c?.risk_provenance)],
    ["Risk ranking score",value(c?.risk_score)],["Recommendation",value(c?.recommended_level)],
    ["Case decision state",value(c?.workflow_state)],["Enforcement status",value(c?.enforcement_status)],
    ["Ledger action status",value(l?.status)],["Sender reserved",money(l?.sender_reserved_paise)],
    ["Destination credited",money(l?.destination_credited_paise)],
    ["Ledger audit reference",value(l?.audit_event_id ?? l?.enforcement_reference)],
    ["Trace history audit check",traceData.audit_chain_verified===true?"Verified":traceData.audit_chain_verified===false?"Not verified":"Unavailable"],
  ];
  const hops=Array.isArray(t.hops)?t.hops:[];
  const lines=hops.map((h,i)=>[(i+1)+".",value(h?.txn_id),value(h?.from_bank ?? h?.src_bank)+" → "+value(h?.to_bank ?? h?.dst_bank),money(h?.txn_amount_paise ?? h?.amount_paise),value(h?.event_type ?? h?.status)].join(" | "));
  const report=["MuleTrace 2.0 — Synthetic investigation summary","Read-only snapshot of currently loaded evidence; not an official bank report.","Generated: "+new Date().toLocaleString("en-IN"),"",...rows.map(([k,v])=>k+": "+v),"","Chronological lifecycle events",...(lines.length?lines:["Unavailable"]),"","Reserved funds are not recovered funds. Check Audit separately for full chain verification."].join("\n");
  const download=()=>{const url=URL.createObjectURL(new Blob([report],{type:"text/plain;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="MuleTrace-"+scenarioId+"-summary.txt";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  const print=()=>{const w=window.open("","_blank");if(!w){download();return;}w.opener=null;w.document.title="MuleTrace synthetic investigation summary";const pre=w.document.createElement("pre");pre.style.whiteSpace="pre-wrap";pre.style.overflowWrap="anywhere";pre.style.font="13px/1.5 system-ui";pre.textContent=report;w.document.body.appendChild(pre);w.focus();w.print();};
  return <details className="inv-card"><summary style={{cursor:"pointer",fontWeight:700}}>Investigation summary · print or save</summary>
    <p>Read-only synthetic evidence snapshot. No ledger changes are performed.</p>
    <div style={grid}>{rows.map(([k,v])=><div key={k} style={tile}><small>{k}</small><div><strong>{v}</strong></div></div>)}</div>
    <div style={{display:"flex",gap:"0.5rem",flexWrap:"wrap",marginTop:"0.75rem"}}><button type="button" className="inv-btn" onClick={print}>Print summary / Save PDF</button><button type="button" className="inv-btn" onClick={download}>Download text summary</button></div>
  </details>;
}
