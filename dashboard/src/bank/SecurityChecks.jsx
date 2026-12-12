import React, { useState } from "react";

const ACTIONS = [
  { kind: "VALID", label: "Valid signed request", description: "Submits a valid synthetic transaction for backend verification." },
  { kind: "TAMPER", label: "Tampered request", description: "Checks the backend response to a modified signed request." },
  { kind: "REPLAY", label: "Repeated nonce", description: "Checks the backend response when a nonce is repeated." },
  { kind: "RETRY", label: "Idempotent retry", description: "Checks that a supported retry does not process a duplicate payment." },
];

function responseFields(response) {
  const body = response?.body && typeof response.body === "object" ? response.body : response;
  const detail = body?.detail && typeof body.detail === "object" ? body.detail : body;
  return {
    httpStatus: response?.http_status ?? response?.final_http_status ?? response?.httpStatus ?? null,
    status: detail?.status ?? detail?.outcome ?? null,
    code: detail?.code ?? detail?.error ?? detail?.error_code ?? null,
    duplicateCreated: typeof response?.duplicate_created === "boolean" ? response.duplicate_created : null,
    message: detail?.message ?? detail?.detail ?? response?.message ?? null,
  };
}

export default function SecurityChecks({ demoApi }) {
  const [results, setResults] = useState({});
  const [running, setRunning] = useState("");

  async function run(kind) {
    if (!demoApi || typeof demoApi.securityDemo !== "function" || running) return;
    setRunning(kind);
    try {
      const response = await demoApi.securityDemo({
        kind,
      });
      setResults((current) => ({ ...current, [kind]: { response, error: "" } }));
    } catch (error) {
      setResults((current) => ({
        ...current,
        [kind]: { response: null, error: error instanceof Error ? error.message : "The security check request failed." },
      }));
    } finally {
      setRunning("");
    }
  }

  return (
    <section className="mt-card mt-security-section">
      <div className="mt-section-heading">
        <div><p className="mt-eyebrow">OPERATOR TOOL</p><h2>Security checks</h2></div>
        <span className="mt-badge neutral">Synthetic tests · not customer payments</span>
      </div>
      <p className="mt-muted-copy">The gateway runs each check and returns the backend outcome. HMAC authenticates a request; it does not encrypt data.</p>
      <div className="mt-security-grid">
        {ACTIONS.map((action) => {
          const entry = results[action.kind];
          const fields = entry?.response ? responseFields(entry.response) : null;
          return (
            <article className="mt-security-check" key={action.kind}>
              <div><h3>{action.label}</h3><p>{action.description}</p></div>
              <button type="button" className="mt-button secondary" disabled={!demoApi || running !== ""} onClick={() => run(action.kind)}>
                {running === action.kind ? "Checking…" : "Run check"}
              </button>
              {!demoApi && <small className="mt-muted-copy">Shared security-demo endpoint unavailable.</small>}
              {entry?.error && <p className="mt-inline-error" role="alert">{entry.error}</p>}
              {fields && (
                <div className="mt-check-result" role="status">
                  <strong>{fields.httpStatus == null ? "HTTP status unavailable" : `HTTP ${fields.httpStatus}`}</strong>
                  {fields.status && <span>Outcome: {String(fields.status).replaceAll("_", " ")}</span>}
                  {fields.code && <span>Code: {fields.code}</span>}
                  {fields.duplicateCreated !== null && (
                    <span>Duplicate ledger entry: {fields.duplicateCreated ? "Created" : "Prevented (0 duplicates)"}</span>
                  )}
                  {fields.message && <span>{String(fields.message)}</span>}
                  {!fields.status && !fields.code && !fields.message && <span>The endpoint returned no displayable outcome details.</span>}
                </div>
              )}
            </article>
          );
        })}
      </div>
      <p className="mt-card-footnote">Account references are tokenized. Signing secrets and nonce values are never shown here.</p>
    </section>
  );
}
