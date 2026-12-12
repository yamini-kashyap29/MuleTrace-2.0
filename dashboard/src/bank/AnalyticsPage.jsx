import React, { useEffect, useState } from "react";
import { formatNumber } from "./bankModel.js";
import RingAnalyticsSection from "./RingAnalyticsSection.jsx";
import "./analyticsCompact.css";

function Metric({ label, value }) {
  return <div className="mt-analytics-metric"><span>{label}</span><strong>{value}</strong></div>;
}

function displayMetric(value, digits = 4) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "Unavailable";
}

function percentMetric(value) {
  return typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : "Unavailable";
}

const METRICS = [
  ["pr_auc", "PR-AUC"],
  ["recall@1%fpr", "Recall at 1% false-positive rate"],
  ["precision@5%", "Precision at top 5% alert budget"],
  ["ring_recall@5%", "Ring recall at top 5% alert budget"],
];

function ModelComparison({ results }) {
  const [metric, setMetric] = useState("recall@1%fpr");
  if (!results.length) return <p className="mt-muted-copy">Benchmark results unavailable.</p>;
  return <div className="mt-compact-chart">
    <label className="mt-analytics-select">Compare models
      <select value={metric} onChange={(e) => setMetric(e.target.value)}>
        {METRICS.map(([key, label]) => <option value={key} key={key}>{label}</option>)}
      </select>
    </label>
    {results.map((row, i) => {
      const v = row[metric];
      const valid = typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1;
      return <div className="mt-compact-bar-row" key={row.model ?? i}>
        <div className="mt-compact-bar-caption"><strong>{row.name || row.model || "Model"}</strong><span>{valid ? percentMetric(v) : "Unavailable"}</span></div>
        <div className="mt-compact-bar-track" aria-hidden="true"><div style={{width: valid ? (v*100)+"%" : "0%", background: row.model === "integrated_hybrid" ? "#087f70" : "#2563eb"}} /></div>
      </div>;
    })}
    <small>Measured on the B4 synthetic test set; not a fraud probability or production accuracy.</small>
  </div>;
}

function LegacyAnalytics({ data }) {
  const { meta, results = [], counts = {} } = data;
  const cleaning = Array.isArray(data.cleaning) ? data.cleaning : [];
  const repairSteps = cleaning.filter((item) => item.step === "fix_negative_amount");
  const removedEntries = cleaning.filter((item) => item.step !== "fix_negative_amount" && Number.isFinite(item.removed));
  const removedTotal = removedEntries.length
    ? removedEntries.reduce((total, item) => total + item.removed, 0)
    : undefined;
  const federated = Array.isArray(data.federated) ? data.federated : [];
  return (
    <section className="mt-card">
      <div className="mt-section-heading">
        <div><p className="mt-eyebrow">LEGACY OVERVIEW · BATCH EXPERIMENT</p><h2>Historical pipeline overview</h2></div>
        <span className="mt-badge neutral">{meta?.generated_at || "Date unavailable"}</span>
      </div>
      <p className="mt-muted-copy">These historical analytical results are separate from live demo-session payments and from the B4 benchmark.</p>
      <div className="mt-analytics-metrics">
        <Metric label="Accounts" value={formatNumber(counts.accounts)} />
        <Metric label="Transactions after cleaning" value={formatNumber(counts.transactions)} />
        <Metric label="Batch alerts" value={formatNumber(counts.alerts)} />
        <Metric label="Rings" value={formatNumber(counts.rings)} />
      </div>
      <details className="mt-analytics-disclosure"><summary>Full historical model results</summary><div className="mt-analytics-disclosure-body">
      <div className="mt-table-wrap">
        <table className="mt-table">
          <thead><tr><th>Experiment model</th><th>PR-AUC</th><th>Recall @ 1% FPR</th><th>Precision @ 5%</th><th>F1</th></tr></thead>
          <tbody>{results.map((row) => (
            <tr key={row.model}>
              <td>{row.model || "Model unavailable"}</td>
              <td>{displayMetric(row.pr_auc)}</td>
              <td>{displayMetric(row["recall@1%fpr"])}</td>
              <td>{displayMetric(row["precision@5%"])}</td>
              <td>{displayMetric(row.best_f1)}</td>
            </tr>
          ))}</tbody>
        </table>
        {!results.length && <div className="mt-empty-state">Legacy result rows are unavailable.</div>}
      </div>
      </div></details>
      <details className="mt-analytics-disclosure"><summary>Data cleaning and preprocessing</summary><div className="mt-analytics-disclosure-body">
      <div className="mt-cleaning-summary">
        <h3>Preprocessing record counts</h3>
        <p>Raw input: <strong>{formatNumber(meta?.cleaning?.rows_in)}</strong> · Cleaned output: <strong>{formatNumber(meta?.cleaning?.rows_out)}</strong></p>
        <p>Removed by cleaning steps: <strong>{formatNumber(removedTotal)}</strong></p>
        <p>Negative-amount handling: <strong>{repairSteps.map((step) => step.note).filter(Boolean).join("; ") || "Unavailable"}</strong></p>
        <details className="mt-cleaning-details">
          <summary>Cleaning steps reported by the backend</summary>
          <div className="mt-cleaning-step-list">
            {cleaning.map((step) => (
              <p key={step.step}>
                <strong>{step.step?.replaceAll("_", " ") || "Step unavailable"}</strong>
                <span>{step.step === "fix_negative_amount" ? step.note || "Repair details unavailable" : `${formatNumber(step.removed)} rows removed`}</span>
              </p>
            ))}
            {!cleaning.length && <span>Step details unavailable.</span>}
          </div>
        </details>
        <small>Amount repairs are displayed separately from rows removed. Missing source metrics are unavailable, not zero.</small>
      </div>
      </div></details>
      <details className="mt-analytics-disclosure"><summary>Legacy federated training transcript</summary><div className="mt-analytics-disclosure-body">
      <div className="mt-federated-summary">
        <h3>Legacy federated training · separate experiment</h3>
        {federated.length ? (
          <div className="mt-table-wrap">
            <table className="mt-table">
              <thead><tr><th>Round</th><th>Mean client loss</th><th>Weights exchanged</th></tr></thead>
              <tbody>{federated.map((round, index) => (
                <tr key={round.round ?? index}>
                  <td>{round.round ?? "Unavailable"}</td>
                  <td>{displayMetric(round.mean_client_loss)}</td>
                  <td>{formatNumber(round.weights_exchanged)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <p className="mt-muted-copy">Federated training rounds are unavailable from this response.</p>}
      </div>
      </div></details>
      <details className="mt-analytics-disclosure"><summary>Legacy experiment limitations</summary><div className="mt-analytics-disclosure-body">
      <div className="mt-analytics-caveat">
        {meta?.records_exchanged == null
          ? "Legacy record-exchange measurement is unavailable."
          : `Reported legacy records exchanged: ${formatNumber(meta.records_exchanged)}. This experiment counter is not proof of end-to-end privacy.`}
        {" "}DP noise standard deviation: {meta?.dp_noise_std == null ? "Unavailable" : meta.dp_noise_std}. A zero value is not differential privacy protection.
      </div>
      </div></details>
    </section>
  );
}

function BenchmarkAnalytics({ data }) {
  const results = Array.isArray(data?.results) ? data.results : [];
  const protocol = data?.protocol || {};
  const sizes = data?.split_sizes || {};
  return (
    <section className="mt-card">
      <div className="mt-section-heading">
        <div><p className="mt-eyebrow">B4 · CHRONOLOGICAL BENCHMARK</p><h2>Model benchmark</h2></div>
        <div className="mt-badge-row">
          <span className="mt-badge neutral">{data?.split_mode || "Split mode unavailable"}</span>
          <span className="mt-badge neutral">{data?.generated_at || data?.report_date || "Date unavailable"}</span>
        </div>
      </div>
      <p className="mt-muted-copy">A separate ring-disjoint chronological synthetic experiment. Ranking metrics are not calibrated fraud probabilities.</p>
      <ModelComparison results={results} />
      <h3>Federated learning · simulated FedAvg</h3>
      <div className="mt-analytics-metrics">
        <Metric label="Completed rounds" value={formatNumber(protocol.fedavg_rounds_completed)} />
        <Metric label="Clients per round" value={Array.isArray(protocol.fedavg_clients_per_round) && protocol.fedavg_clients_per_round.length ? [...new Set(protocol.fedavg_clients_per_round)].map(formatNumber).join(" / ") : "Unavailable"} />
        <Metric label="Client updates" value={formatNumber(protocol.fedavg_client_updates)} />
        <Metric label="Model parameters" value={formatNumber(protocol.fedavg_model_parameters)} />
        <Metric label="Raw records exchanged" value={formatNumber(protocol.fedavg_records_exchanged)} />
      </div>
      <p className="mt-muted-copy">Bank-local GraphSAGE training → parameter aggregation → shared model. Historical in-process experiment, not live distributed banking or proof of privacy.</p>
      <details className="mt-analytics-disclosure"><summary>Complete B4 benchmark table</summary><div className="mt-analytics-disclosure-body">
      <div className="mt-table-wrap">
        <table className="mt-table">
          <thead><tr><th>Model</th><th>Test n</th><th>Positives</th><th>PR-AUC</th><th>Recall @ 1% FPR</th><th>Recall @ 5%</th><th>Precision @ 5%</th><th>FPR @ 5%</th><th>Ring recall @ 5%</th><th>High-activity FP</th><th>F1</th><th>Inference / account</th></tr></thead>
          <tbody>{results.map((row) => (
            <tr key={row.model}>
              <td>{row.name || row.model || "Model unavailable"}</td>
              <td>{formatNumber(row.n)}</td>
              <td>{formatNumber(row.positives)}</td>
              <td>{displayMetric(row.pr_auc)}</td>
              <td>{displayMetric(row["recall@1%fpr"])}</td>
              <td>{displayMetric(row["recall@5%"])}</td>
              <td>{displayMetric(row["precision@5%"])}</td>
              <td>{displayMetric(row["false_positive_rate@5%"])}</td>
              <td>{displayMetric(row["ring_recall@5%"])}</td>
              <td>{row.legitimate_high_activity ? `${formatNumber(row.legitimate_high_activity.false_positives)} / ${formatNumber(row.legitimate_high_activity.eligible_accounts)}` : "Unavailable"}</td>
              <td>{displayMetric(row.best_f1 ?? row.f1)}</td>
              <td>{typeof row.latency?.milliseconds_per_test_account === "number" ? `${row.latency.milliseconds_per_test_account.toFixed(2)} ms` : "Not measured"}</td>
            </tr>
          ))}</tbody>
        </table>
        {!results.length && <div className="mt-empty-state">Benchmark result rows are unavailable.</div>}
      </div>
      </div></details>
      <details className="mt-analytics-disclosure"><summary>Training details and experiment limitations</summary><div className="mt-analytics-disclosure-body">
      <div className="mt-analytics-metrics">
        <Metric label="Train / validation / test" value={`${formatNumber(sizes.train)} / ${formatNumber(sizes.validation)} / ${formatNumber(sizes.test)}`} />
        <Metric label="FedAvg rounds completed" value={protocol.fedavg_rounds_completed == null ? "Unavailable" : `${protocol.fedavg_rounds_completed} / ${formatNumber(protocol.fedavg_rounds_requested)}`} />
        <Metric label="FedAvg client updates" value={formatNumber(protocol.fedavg_client_updates)} />
        <Metric label="Per-bank XGBoost training" value={typeof data?.training_seconds?.per_bank_xgboost === "number" ? `${data.training_seconds.per_bank_xgboost.toFixed(2)} sec` : "Not measured"} />
        <Metric label="FedGraphSAGE training" value={typeof data?.training_seconds?.FedGraphSAGE === "number" ? `${data.training_seconds.FedGraphSAGE.toFixed(2)} sec` : "Not measured"} />
        <Metric label="Funds intercepted" value={data?.funds_intercepted_pct == null ? "Not measured" : percentMetric(data.funds_intercepted_pct)} />
      </div>
      <div className="mt-analytics-caveat">
        {protocol.fedavg_records_exchanged == null
          ? "FedAvg record-exchange counter unavailable."
          : `Reported FedAvg raw customer records exchanged: ${formatNumber(protocol.fedavg_records_exchanged)}. This is a simulated aggregation counter, not proof of end-to-end privacy.`}
        {" "}Training status: {protocol.fedavg_training_status || "Unavailable"}.
      </div>
      {data?.funds_intercepted_pct == null && (
        <p className="mt-card-footnote">{data?.funds_interception_note || "Fund interception was not measured."}</p>
      )}
      </div></details>
    </section>
  );
}

function unavailableMessage(result, label) {
  const error = result?.error;
  return typeof error === "string" ? error : error?.message || `${label} data was not returned by the gateway.`;
}

export default function AnalyticsPage({ demoApi }) {
  const [legacy, setLegacy] = useState({ status: "loading", data: null, error: "" });
  const [benchmark, setBenchmark] = useState({ status: "loading", data: null, error: "" });

  useEffect(() => {
    let active = true;
    setLegacy({ status: "loading", data: null, error: "" });
    setBenchmark({ status: "loading", data: null, error: "" });
    if (!demoApi || typeof demoApi.analytics !== "function") {
      setLegacy({ status: "error", data: null, error: "Shared gateway analytics are unavailable." });
      setBenchmark({ status: "error", data: null, error: "Shared gateway analytics are unavailable." });
      return () => { active = false; };
    }
    demoApi.analytics().then((response) => {
      if (!active) return;
      const historical = response?.historical_overview;
      const benchmarkResult = response?.b4_benchmark;
      setLegacy(historical?.available === true && historical.data
        ? { status: "ready", data: historical.data, error: "" }
        : { status: "error", data: null, error: unavailableMessage(historical, "Historical overview") });
      setBenchmark(benchmarkResult?.available === true && benchmarkResult.data
        ? { status: "ready", data: benchmarkResult.data, error: "" }
        : { status: "error", data: null, error: unavailableMessage(benchmarkResult, "B4 benchmark") });
    }).catch((error) => {
      if (!active) return;
      const message = error instanceof Error ? error.message : "Gateway analytics are unavailable.";
      setLegacy({ status: "error", data: null, error: message });
      setBenchmark({ status: "error", data: null, error: message });
    });
    return () => { active = false; };
  }, [demoApi]);

  return (
    <section className="mt-page">
      <div className="mt-page-heading">
        <div><p className="mt-eyebrow">TECHNICAL EVIDENCE</p><h1>Analytics & benchmarks</h1>
          <p className="mt-page-subtitle">Historical model experiments, separated from live payment and alert activity.</p></div>
      </div>
      {legacy.status === "loading" && <div className="mt-card mt-empty-state">Loading legacy overview…</div>}
      {legacy.status === "error" && <div className="mt-card mt-error-state" role="alert">Legacy overview unavailable: {legacy.error}</div>}
      {legacy.data && <LegacyAnalytics data={legacy.data} />}
      {benchmark.status === "loading" && <div className="mt-card mt-empty-state">Loading B4 benchmark…</div>}
      {benchmark.status === "error" && <div className="mt-card mt-error-state" role="alert">B4 benchmark unavailable: {benchmark.error}</div>}
      {benchmark.data && <BenchmarkAnalytics data={benchmark.data} />}
      <RingAnalyticsSection demoApi={demoApi} />
    </section>
  );
}
