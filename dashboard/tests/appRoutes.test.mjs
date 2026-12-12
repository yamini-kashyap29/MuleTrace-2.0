import test from "node:test";
import assert from "node:assert/strict";
import { BANK_NAV_ITEMS, parseHashRoute } from "../src/shared/routes.js";

test("parseHashRoute maps all customer mobile routes and preserves passport paymentId", () => {
  assert.deepEqual(parseHashRoute("#/pair?code=ONE_TIME_ABC"), {
    mode: "customer",
    path: "/pair",
    paymentId: null,
  });
  assert.deepEqual(parseHashRoute("#/pay"), {
    mode: "customer",
    path: "/pay",
    paymentId: null,
  });
  assert.deepEqual(parseHashRoute("#/passport/pay_123%2Fabc"), {
    mode: "customer",
    path: "/passport",
    paymentId: "pay_123/abc",
  });
  assert.deepEqual(parseHashRoute("#/passport"), {
    mode: "customer",
    path: "/passport",
    paymentId: null,
  });
});

test("parseHashRoute maps all six operator bank routes and defaults unknown/root to /bank", () => {
  for (const item of BANK_NAV_ITEMS) {
    assert.deepEqual(parseHashRoute(`#${item.path}`), {
      mode: "bank",
      path: item.path,
      paymentId: null,
    });
  }
  assert.deepEqual(parseHashRoute(""), { mode: "bank", path: "/bank", paymentId: null });
  assert.deepEqual(parseHashRoute("#/"), { mode: "bank", path: "/bank", paymentId: null });
  assert.deepEqual(parseHashRoute("#/unknown-route"), {
    mode: "bank",
    path: "/bank",
    paymentId: null,
  });
});
