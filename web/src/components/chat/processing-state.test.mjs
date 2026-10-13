import assert from "node:assert/strict";
import test from "node:test";
import { processingAfterRefresh } from "./processing-state.ts";

test("a refresh between model calls keeps a live turn working", () => {
  assert.equal(processingAfterRefresh({ current: true, serverBusy: false, optimisticPending: false, connection: "connected" }), true);
});

test("a refresh can start a turn the socket has not reported yet", () => {
  assert.equal(processingAfterRefresh({ current: false, serverBusy: true, optimisticPending: false, connection: "connected" }), true);
});

test("a connected idle session stays idle", () => {
  assert.equal(processingAfterRefresh({ current: false, serverBusy: false, optimisticPending: false, connection: "connected" }), false);
});

test("without a live socket the session file decides", () => {
  for (const connection of ["offline", "connecting", "elsewhere", "mock"]) {
    assert.equal(processingAfterRefresh({ current: true, serverBusy: false, optimisticPending: false, connection }), false);
  }
});

test("an optimistic send stays working until the server catches up", () => {
  assert.equal(processingAfterRefresh({ current: true, serverBusy: false, optimisticPending: true, connection: "offline" }), true);
});
