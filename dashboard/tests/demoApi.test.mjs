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

test("shared demo client exposes the operator investigation and audit routes", async () => {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };

  const demoApi = createDemoApiClient();
  const operationId = "123e4567-e89b-42d3-a456-426614174000";
  await demoApi.getScenarioStatus("SCN-05");
  await demoApi.stepScenario("SCN-05", { operation_id: operationId });
  await demoApi.resetScenario("SCN-05", { operation_id: operationId });
  await demoApi.getScenarioTrace("SCN-05", { generation: 2 });
  await demoApi.evaluateScenario("SCN-05", { operation_id: operationId, generation: 2 });
  await demoApi.getCase("case/1", { scenario_id: "SCN-05" });
  await demoApi.decideCase("case/1", { decision: "APPROVE" });
  await demoApi.holdTransaction("case/1", { txn_id: "txn/1" });
  await demoApi.releaseTransaction("case/1", { txn_id: "txn/1" });
  await demoApi.getAudit({
    verify_chain: true,
    data_context: "SCENARIO_REPLAY",
    scenario_id: "SCN-05",
    limit: 20,
    offset: 0,
  });

  assert.deepEqual(calls.map(({ url }) => url), [
    "/demo/v1/scenarios/SCN-05/status",
    "/demo/v1/scenarios/SCN-05/step",
    "/demo/v1/scenarios/SCN-05/reset",
    "/demo/v1/scenarios/SCN-05/trace?generation=2",
    "/demo/v1/scenarios/SCN-05/evaluate",
    "/demo/v1/cases/case%2F1?data_context=SCENARIO_REPLAY&scenario_id=SCN-05",
    "/demo/v1/cases/case%2F1/decision",
    "/demo/v1/cases/case%2F1/transactions/txn%2F1/hold",
    "/demo/v1/cases/case%2F1/transactions/txn%2F1/release",
    "/demo/v1/audit?verify_chain=true&data_context=SCENARIO_REPLAY&scenario_id=SCN-05&limit=20&offset=0",
  ]);
  assert.ok(calls.every(({ options }) => options.headers["X-Demo-Actor"] === "operator"));
  assert.equal(calls[1].options.method, "POST");
  assert.deepEqual(JSON.parse(calls[1].options.body), { operation_id: operationId });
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
