import assert from "node:assert/strict";
import test from "node:test";
import { providerStatus } from "../src/components/dashboard/dashboard-utils.ts";

const status = (overrides = {}) => providerStatus({
  missing: false,
  error: null,
  depleted: false,
  low: false,
  ...overrides,
});

test("missing provider data is not reported as available", () => {
  assert.equal(status({ missing: true }), "missing");
});

test("provider errors take precedence over missing and quota status", () => {
  assert.equal(status({ missing: true, error: "usage failed", low: true }), "error");
});

test("available, low, and depleted quota states remain distinct", () => {
  assert.equal(status(), "available");
  assert.equal(status({ low: true }), "low");
  assert.equal(status({ depleted: true }), "depleted");
});
