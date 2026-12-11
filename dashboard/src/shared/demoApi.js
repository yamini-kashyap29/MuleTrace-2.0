const DEMO_BASE = "/demo/v1";

async function request(path, { method = "GET", body, signal } = {}) {
  let response;
  try {
    response = await fetch(DEMO_BASE + path, {
      method,
      signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    });
  } catch (error) {
    if (error?.name === "AbortError") throw error;
    const wrapped = new Error("The shared demo gateway could not be reached.");
    wrapped.code = "GATEWAY_UNAVAILABLE";
    wrapped.status = 0;
    wrapped.retryable = true;
    throw wrapped;
  }

  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const detail = payload && typeof payload === "object" ? payload : {};
    const error = new Error(
      detail.message
      || detail.detail
      || (typeof payload === "string" && payload)
      || `Demo gateway request failed with HTTP ${response.status}.`,
    );
    error.code = detail.code || detail.error || `HTTP_${response.status}`;
    error.status = response.status;
    error.retryable = detail.retryable ?? (response.status >= 500);
    throw error;
  }
  return payload;
}

function queryString(params = {}) {
  const query = new URLSearchParams(
    Object.entries(params).filter(([, value]) =>
      value !== undefined
      && value !== null
      && value !== "",
    ),
  );
  return query.toString();
}

export const demoApi = {
  createSession: () => request("/sessions", { method: "POST", body: {} }),
  session: () => request("/session"),
  getEvents: ({ after = 0 } = {}) =>
    request(`/events?${queryString({ after })}`),
  events: ({ after = 0 } = {}) =>
    request(`/events?${queryString({ after })}`),
  payments: () => request("/payments"),
  payment: (paymentId) => request(`/payments/${encodeURIComponent(paymentId)}`),
  explainPayment: (paymentId) => request(`/explain/${encodeURIComponent(paymentId)}`),
  securityDemo: (body) => request("/security-demo", { method: "POST", body }),
  bankSummary: () => request("/bank-summary"),
  analytics: () => request("/analytics"),

  getScenarioStatus: (scenarioId, { signal } = {}) =>
    request(`/scenarios/${encodeURIComponent(scenarioId)}`, { signal }),
  resetScenario: (scenarioId, body) =>
    request(`/scenarios/${encodeURIComponent(scenarioId)}/reset`, {
      method: "POST",
      body,
    }),
  stepScenario: (scenarioId, body) =>
    request(`/scenarios/${encodeURIComponent(scenarioId)}/step`, {
      method: "POST",
      body,
    }),
  getScenarioTrace: (scenarioId, { signal } = {}) =>
    request(`/scenarios/${encodeURIComponent(scenarioId)}/trace`, { signal }),
  evaluateScenario: (scenarioId, body) =>
    request(`/scenarios/${encodeURIComponent(scenarioId)}/evaluate`, {
      method: "POST",
      body,
    }),
  decideCase: (caseId, body) =>
    request(`/cases/${encodeURIComponent(caseId)}/decision`, {
      method: "POST",
      body,
    }),
  holdTransaction: (caseId, body) =>
    request(`/cases/${encodeURIComponent(caseId)}/hold`, {
      method: "POST",
      body,
    }),
  releaseTransaction: (caseId, body) =>
    request(`/cases/${encodeURIComponent(caseId)}/release`, {
      method: "POST",
      body,
    }),
  getAudit: (params = {}) =>
    request(`/audit?${queryString(params)}`),
};

export { request as demoRequest };
