import assert from "node:assert/strict";
import test from "node:test";
import { BUSY_PROBE_QUIET_MS, processingAfterRefresh, shouldProbeBusy } from "./processing-state.ts";

test("a refresh between model calls keeps a live turn working", () => {
  assert.equal(processingAfterRefresh({ current: true, serverBusy: false, optimisticPending: false, connection: "connected", ownsSession: true }), true);
});

test("a refresh can start a turn the socket has not reported yet", () => {
  assert.equal(processingAfterRefresh({ current: false, serverBusy: true, optimisticPending: false, connection: "connected", ownsSession: true }), true);
});

test("a connected idle session stays idle", () => {
  assert.equal(processingAfterRefresh({ current: false, serverBusy: false, optimisticPending: false, connection: "connected", ownsSession: true }), false);
});

test("without a live socket the session file decides", () => {
  for (const connection of ["offline", "connecting", "elsewhere", "mock", "standby"]) {
    assert.equal(processingAfterRefresh({ current: true, serverBusy: false, optimisticPending: false, connection, ownsSession: true }), false);
  }
});

test("an optimistic send stays working until the server catches up", () => {
  assert.equal(processingAfterRefresh({ current: true, serverBusy: false, optimisticPending: true, connection: "offline", ownsSession: true }), true);
});

test("a sub-agent view is subscribed to its parent, so the session file decides", () => {
  assert.equal(processingAfterRefresh({ current: true, serverBusy: false, optimisticPending: false, connection: "connected", ownsSession: false }), false);
});

test("a busy connected session that has been quiet long enough is probed", () => {
  const busy = { isProcessing: true, connection: "connected", ownsSession: true };
  assert.equal(shouldProbeBusy({ ...busy, quietMs: BUSY_PROBE_QUIET_MS }), true);
  assert.equal(shouldProbeBusy({ ...busy, quietMs: BUSY_PROBE_QUIET_MS - 1 }), false);
});

test("an idle session is never probed", () => {
  assert.equal(shouldProbeBusy({ isProcessing: false, connection: "connected", ownsSession: true, quietMs: 60000 }), false);
});

test("an offline session is not probed", () => {
  assert.equal(shouldProbeBusy({ isProcessing: true, connection: "offline", ownsSession: true, quietMs: 60000 }), false);
});

test("a sub-agent view is not probed", () => {
  assert.equal(shouldProbeBusy({ isProcessing: true, connection: "connected", ownsSession: false, quietMs: 60000 }), false);
});
