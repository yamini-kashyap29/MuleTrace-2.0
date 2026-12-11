import test from "node:test";
import assert from "node:assert/strict";
import { demoApi } from "../src/shared/demoApi.js";

test("shared demo client uses the documented session and event routes", async () => {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ session_id: "session-1", seq: 0 }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };

  await demoApi.session();
  await demoApi.events({ after: 7 });

  assert.equal(calls[0].url, "/demo/v1/session");
  assert.equal(calls[1].url, "/demo/v1/events?after=7");
  assert.equal(calls[1].options.credentials, "same-origin");
});

test("shared demo client forwards scenario and security mutations", async () => {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify({ status: "ok" }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };

  await demoApi.securityDemo({ kind: "VALID", operation_id: "op-1" });
  await demoApi.stepScenario("SCN-06", {
    operation_id: "op-2",
    expected_generation: 1,
    expected_step: 0,
  });
  await demoApi.decideCase("case-1", { decision: "APPROVE" });

  assert.equal(calls[0].url, "/demo/v1/security-demo");
  assert.equal(calls[0].options.method, "POST");
  assert.equal(calls[1].url, "/demo/v1/scenarios/SCN-06/step");
  assert.equal(calls[2].url, "/demo/v1/cases/case-1/decision");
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

  await assert.rejects(
    demoApi.stepScenario("SCN-06", {}),
    (error) => error.code === "STALE_GENERATION"
      && error.status === 409
      && error.retryable === false,
  );
});
