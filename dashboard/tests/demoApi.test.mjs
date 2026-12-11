import test from "node:test";
import assert from "node:assert/strict";
import { createDemoApiClient } from "../src/shared/demoApi.js";

test("shared demo client uses the documented session-scoped routes", async () => {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ session_id: "session-1", events: [], payments: [] }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };

  const demoApi = createDemoApiClient();
  await demoApi.getSession("session-1");
  await demoApi.getEvents(7, { sessionId: "session-1" });
  await demoApi.getPayments("session-1");

  assert.equal(calls[0].url, "/demo/v1/session?session_id=session-1");
  assert.equal(calls[1].url, "/demo/v1/events?after=7&limit=100&session_id=session-1");
  assert.equal(calls[2].url, "/demo/v1/payments?session_id=session-1");
  assert.equal(calls[1].options.credentials, "same-origin");
  assert.equal(calls[1].options.headers["X-Requested-With"], "MuleTraceDemo");
});

test("shared demo client uses operator login and security demo contracts", async () => {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ authenticated: true, outcome: "ACCEPTED_PENDING" }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };

  const demoApi = createDemoApiClient();
  await demoApi.operatorLogin("local-demo-token");
  await demoApi.securityDemo({ kind: "VALID", operationId: "op-1" });

  assert.equal(calls[0].url, "/demo/v1/operator/login");
  assert.deepEqual(JSON.parse(calls[0].options.body), { operator_token: "local-demo-token" });
  assert.equal(calls[1].url, "/demo/v1/security-demo");
  assert.deepEqual(JSON.parse(calls[1].options.body), { kind: "VALID", operation_id: "op-1" });
});

test("shared demo client preserves documented JSON errors", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({
    code: "STALE_GENERATION",
    message: "Refresh scenario status.",
    retryable: false,
  }), {
    status: 409,
    headers: { "content-type": "application/json" },
  });

  const demoApi = createDemoApiClient();
  await assert.rejects(
    demoApi.getEvents(0),
    (error) => error.code === "STALE_GENERATION"
      && error.status === 409
      && error.retryable === false,
  );
});
