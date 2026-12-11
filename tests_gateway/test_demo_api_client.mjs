import assert from "node:assert/strict";
import {
  DEMO_API_BASE,
  DEFAULT_POLL_INTERVAL_MS,
  DemoApiError,
  createDemoApiClient,
  createEventPoller,
  formatPaiseToInr,
  generateOperationId,
  mergeAndDedupeEvents,
  rupeesToPaise,
} from "../dashboard/src/shared/demoApi.js";

assert.equal(DEMO_API_BASE, "/demo/v1");
assert.equal(DEFAULT_POLL_INTERVAL_MS, 1500);
assert.match(formatPaiseToInr(150000), /1,500\.00/);

// Exact rupee-to-paise conversions
assert.equal(rupeesToPaise("1500"), 150000);
assert.equal(rupeesToPaise("1500.50"), 150050);
assert.equal(rupeesToPaise("19.99"), 1999);
assert.equal(rupeesToPaise("0.50"), null);
assert.equal(rupeesToPaise("10.123"), null);
assert.equal(rupeesToPaise("-100"), null);
assert.equal(rupeesToPaise("abc"), null);

// UUID v4 generation including non-HTTPS fallback without randomUUID
const uuidRegex = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
assert.match(generateOperationId(), uuidRegex);

const origRandomUUID = globalThis.crypto.randomUUID;
try {
  Object.defineProperty(globalThis.crypto, "randomUUID", { value: undefined, configurable: true });
  assert.match(generateOperationId(), uuidRegex);
} finally {
  Object.defineProperty(globalThis.crypto, "randomUUID", { value: origRandomUUID, configurable: true });
}

// Deduplication and ascending seq sort
const merged = mergeAndDedupeEvents(
  [
    { session_id: "s1", seq: 2, event_id: "e2" },
    { session_id: "s1", seq: 1, event_id: "e1" },
  ],
  [
    { session_id: "s1", seq: 2, event_id: "e2-dup" },
    { session_id: "s1", seq: 3, event_id: "e3" },
  ]
);
assert.deepEqual(
  merged.events.map((e) => e.seq),
  [1, 2, 3]
);
assert.equal(merged.cursor, 3);

// Verify all 15 documented client methods + single-request-per-tick poller + Retry-After backoff
const originalFetch = globalThis.fetch;
try {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, method: options.method || "GET", options });
    if (url.endsWith("/pair")) {
      return new Response(
        JSON.stringify({ code: "ERR_PAIR_CODE_USED", message: "Already used", retryable: false }),
        { status: 409, headers: { "content-type": "application/json" } }
      );
    }
    if (url.includes("/events")) {
      return new Response(
        JSON.stringify({ session_id: "s1", events: [], cursor: 0, has_more: false }),
        { status: 200, headers: { "content-type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({ ok: true, session_id: "s1", payments: [], banks: {} }),
      { status: 200, headers: { "content-type": "application/json" } }
    );
  };

  const client = createDemoApiClient({ actorHint: "customer" });
  const expectedMethods = [
    "operatorLogin",
    "operatorLogout",
    "createSession",
    "resetSession",
    "pair",
    "getSession",
    "getEvents",
    "getPayments",
    "submitPayment",
    "getPayment",
    "submitCustomerResponse",
    "bankSummary",
    "analytics",
    "explainPayment",
    "securityDemo",
    "getScenarioStatus",
    "stepScenario",
    "resetScenario",
    "getScenarioTrace",
    "evaluateScenario",
    "getCase",
    "decideCase",
    "holdTransaction",
    "releaseTransaction",
    "getAudit",
  ];
  for (const name of expectedMethods) {
    assert.equal(typeof client[name], "function", `Missing method ${name}`);
  }

  await client.getSession();
  await client.getEvents({ sessionId: "s1", after: 3 });
  assert.ok(calls.some((c) => c.url.includes("/events?after=3&limit=100&session_id=s1")));

  await client.submitPayment({ recipientId: "rcpt_pytm_01", amountPaise: 150000, operationId: generateOperationId() });
  await client.getPayment("pay_1");
  await client.submitCustomerResponse("pay_1", { response: "RECOGNIZED", operationId: generateOperationId() });
  await client.bankSummary();
  await client.analytics();
  await client.explainPayment("pay_1");
  await client.securityDemo({ kind: "VALID", operationId: generateOperationId() });
  await client.getScenarioStatus("SCN-06");
  await client.stepScenario("SCN-06", { operation_id: generateOperationId(), expected_generation: 0, expected_step: 0 });
  await client.resetScenario("SCN-06", { operation_id: generateOperationId(), expected_generation: 0 });
  await client.getScenarioTrace("SCN-06", { generation: 0 });
  await client.evaluateScenario("SCN-05", { operation_id: generateOperationId(), generation: 0 });
  await client.getCase("CASE_1");
  await client.decideCase("CASE_1", { decision: "APPROVE", expected_version: 1, operation_id: generateOperationId(), reason_code: "RAPID_FORWARDING" });
  await client.holdTransaction("CASE_1", { case_id: "CASE_1", expected_version: 2, operation_id: generateOperationId(), reason_code: "RAPID_FORWARDING", synthetic_confirmation: true });
  await client.releaseTransaction("CASE_1", { case_id: "CASE_1", expected_version: 3, operation_id: generateOperationId(), reason_code: "VERIFIED_LEGITIMATE_ACTIVITY", synthetic_confirmation: true });
  await client.getAudit({ verify_chain: true, data_context: "SCENARIO_REPLAY", scenario_id: "SCN-06" });

  assert.equal(calls[0].options.credentials, "same-origin");
  assert.equal(calls[0].options.headers["X-Requested-With"], "MuleTraceDemo");

  await assert.rejects(
    () => client.pair("used-code"),
    (err) => err instanceof DemoApiError && err.code === "ERR_PAIR_CODE_USED" && err.status === 409
  );

  // Poller steady-state check + Retry-After parsing on 429
  calls.length = 0;
  let pollMode = "ok";
  let lastPollErr = null;
  globalThis.fetch = async (url) => {
    calls.push(url);
    if (pollMode === "429") {
      return new Response(
        JSON.stringify({ code: "ERR_RATE_LIMITED", message: "Slow down", retryable: true }),
        { status: 429, headers: { "content-type": "application/json", "retry-after": "2" } }
      );
    }
    if (pollMode === "401") {
      return new Response(
        JSON.stringify({ code: "ERR_SESSION_EXPIRED", message: "Expired", retryable: false }),
        { status: 401, headers: { "content-type": "application/json" } }
      );
    }
    if (url.includes("/events")) {
      return new Response(
        JSON.stringify({ session_id: "s1", events: [], cursor: 0, has_more: false }),
        { status: 200, headers: { "content-type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({ session_id: "s1", payments: [] }),
      { status: 200, headers: { "content-type": "application/json" } }
    );
  };

  let expiredErr = null;
  const poller = createEventPoller({
    client,
    intervalMs: 1000,
    onError: (err) => {
      lastPollErr = err;
    },
    onExpired: (err) => {
      expiredErr = err;
    },
  });
  poller.start();
  await new Promise((r) => setTimeout(r, 40));
  // Initial tick fetches /events + reconciles /session and /payments (3 calls)
  assert.equal(calls.length, 3);

  pollMode = "429";
  await new Promise((r) => setTimeout(r, 1080));
  assert.ok(lastPollErr instanceof DemoApiError);
  assert.equal(lastPollErr.code, "ERR_RATE_LIMITED");
  assert.equal(lastPollErr.retryAfterMs, 2000);

  poller.stop();

  // Verify 401 expiration stops poller
  pollMode = "401";
  const poller2 = createEventPoller({
    client,
    intervalMs: 1000,
    onExpired: (err) => {
      expiredErr = err;
    },
  });
  poller2.start();
  await new Promise((r) => setTimeout(r, 40));
  poller2.stop();
  assert.ok(expiredErr instanceof DemoApiError);
  assert.equal(expiredErr.code, "ERR_SESSION_EXPIRED");
} finally {
  globalThis.fetch = originalFetch;
}

console.log("demoApi.js checks passed");
