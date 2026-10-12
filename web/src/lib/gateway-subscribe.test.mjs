import assert from "node:assert/strict";
import test from "node:test";
import { buildSubscribePayload, resolveSubscribeTarget } from "./gateway-subscribe.ts";

test("subscribe without takeover keeps the original payload", () => {
  assert.deepEqual(buildSubscribePayload({ id: 4, workingDir: "/w", targetSessionId: "s1" }), {
    type: "subscribe",
    id: 4,
    working_dir: "/w",
    allow_session_takeover: false,
    crash_on_disconnect: false,
    target_session_id: "s1",
  });
});

test("subscribe with takeover:false is identical to the default", () => {
  assert.deepEqual(
    buildSubscribePayload({ id: 1, workingDir: "/w", takeover: false }),
    buildSubscribePayload({ id: 1, workingDir: "/w" }),
  );
});

test("subscribe with takeover adds the takeover and local-history flags", () => {
  const payload = buildSubscribePayload({ id: 4, workingDir: "/w", targetSessionId: "s1", takeover: true });
  assert.equal(payload.allow_session_takeover, true);
  assert.equal(payload.client_has_local_history, true);
  assert.equal(payload.target_session_id, "s1");
  assert.equal(payload.crash_on_disconnect, false);
  assert.equal("client_instance_id" in payload, false);
});

test("subscribe without a target omits target_session_id", () => {
  const payload = buildSubscribePayload({ id: 1, workingDir: "/w", targetSessionId: null, takeover: true });
  assert.equal("target_session_id" in payload, false);
});

test("id:1 with a target attaches to that target and never to the credential session", () => {
  const target = resolveSubscribeTarget("wanted", "focused-cat");
  assert.equal(target, "wanted");
  const payload = buildSubscribePayload({ id: 1, workingDir: "/w", targetSessionId: target, takeover: false });
  assert.equal(payload.target_session_id, "wanted");
  assert.equal(payload.allow_session_takeover, false);
  assert.equal("client_has_local_history" in payload, false);
});

test("id:1 with a target and takeover carries the takeover flags for that target only", () => {
  const payload = buildSubscribePayload({ id: 1, workingDir: "/w", targetSessionId: resolveSubscribeTarget("wanted", "focused-cat"), takeover: true });
  assert.equal(payload.target_session_id, "wanted");
  assert.equal(payload.allow_session_takeover, true);
  assert.equal(payload.client_has_local_history, true);
});

test("resolveSubscribeTarget falls back to the credential session only when no target is given", () => {
  assert.equal(resolveSubscribeTarget(undefined, "focused"), "focused");
  assert.equal(resolveSubscribeTarget(null, "focused"), "focused");
  assert.equal(resolveSubscribeTarget("", "focused"), "focused");
  assert.equal(resolveSubscribeTarget(undefined, null), null);
  assert.equal(resolveSubscribeTarget("wanted", null), "wanted");
});
