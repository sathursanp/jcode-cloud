import assert from "node:assert/strict";
import test from "node:test";
import {
  awaitedSubscribeId,
  connectionAfterSkippedAttach,
  decideAfterOffline,
  isClosedSession,
  isSubscribeRejected,
  mayAttachOnLoad,
} from "./attach-policy.ts";

test("isClosedSession matches Closed regardless of case and padding", () => {
  assert.equal(isClosedSession("Closed"), true);
  assert.equal(isClosedSession(" closed "), true);
  assert.equal(isClosedSession("Active"), false);
  assert.equal(isClosedSession(undefined), false);
  assert.equal(isClosedSession(null), false);
});

test("a closed idle session does not attach on load", () => {
  assert.equal(mayAttachOnLoad({ status: "Closed", isProcessing: false, explicit: false }), false);
});

test("a closed session attaches for an explicit user action", () => {
  assert.equal(mayAttachOnLoad({ status: "Closed", isProcessing: false, explicit: true }), true);
});

test("a closed session that is processing keeps the automatic attach", () => {
  assert.equal(mayAttachOnLoad({ status: "Closed", isProcessing: true, explicit: false }), true);
});

test("live and unknown-status sessions keep the automatic attach", () => {
  assert.equal(mayAttachOnLoad({ status: "Active", isProcessing: false, explicit: false }), true);
  assert.equal(mayAttachOnLoad({ status: "Loading", isProcessing: false, explicit: false }), true);
});

test("the awaited subscribe id is 4 after a resubscribe, otherwise the gateway subscribe 1", () => {
  assert.equal(awaitedSubscribeId(true), 4);
  assert.equal(awaitedSubscribeId(false), 1);
});

test("a close before the done for the awaited subscribe is a rejection", () => {
  assert.equal(isSubscribeRejected({ configured: true, awaitedId: 4, ackedIds: new Set([1]) }), true);
  assert.equal(isSubscribeRejected({ configured: true, awaitedId: 1, ackedIds: new Set() }), true);
});

test("a close after the done for the awaited subscribe is a normal drop", () => {
  assert.equal(isSubscribeRejected({ configured: true, awaitedId: 4, ackedIds: new Set([4]) }), false);
});

test("a failure before the socket opened or the subscribe was sent is not a rejection", () => {
  assert.equal(isSubscribeRejected({ configured: false, awaitedId: 4, ackedIds: new Set() }), false);
  assert.equal(isSubscribeRejected({ configured: true, awaitedId: null, ackedIds: new Set() }), false);
});

test("a rejected attempt yields elsewhere, so the caller stops retrying", () => {
  assert.equal(decideAfterOffline({ configured: true, awaitedId: 4, ackedIds: new Set([1]) }), "elsewhere");
});

test("a dropped connection that had been acknowledged retries", () => {
  assert.equal(decideAfterOffline({ configured: true, awaitedId: 4, ackedIds: new Set([4]) }), "retry");
  assert.equal(decideAfterOffline({ configured: false, awaitedId: 4, ackedIds: new Set() }), "retry");
});

test("a skipped attach turns connecting into standby", () => {
  assert.equal(connectionAfterSkippedAttach("connecting"), "standby");
});

test("a skipped attach leaves connected unchanged", () => {
  assert.equal(connectionAfterSkippedAttach("connected"), "connected");
});

test("a skipped attach leaves other states unchanged", () => {
  for (const state of ["elsewhere", "mock", "standby"]) {
    assert.equal(connectionAfterSkippedAttach(state), state);
  }
});

test("a skipped attach leaves offline unchanged", () => {
  assert.equal(connectionAfterSkippedAttach("offline"), "offline");
});
