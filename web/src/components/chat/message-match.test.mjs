import assert from "node:assert/strict";
import test from "node:test";
import { serverMatchesLocalUser } from "./message-match.ts";

const MARKER = "Attached files (private local paths):\n";

test("serverMatchesLocalUser accepts an exact match", () => {
  assert.equal(serverMatchesLocalUser("hello", "hello"), true);
});

test("serverMatchesLocalUser accepts text followed by the attachments suffix", () => {
  assert.equal(serverMatchesLocalUser(`look at this\n\n${MARKER}- /tmp/a.png`, "look at this"), true);
});

test("serverMatchesLocalUser accepts attachments-only when local text is empty", () => {
  assert.equal(serverMatchesLocalUser(`${MARKER}- /tmp/a.png`, ""), true);
});

test("serverMatchesLocalUser rejects a different text", () => {
  assert.equal(serverMatchesLocalUser(`goodbye\n\n${MARKER}- /tmp/a.png`, "hello"), false);
  assert.equal(serverMatchesLocalUser("goodbye", "hello"), false);
});

test("serverMatchesLocalUser rejects a mere prefix without the attachments marker", () => {
  assert.equal(serverMatchesLocalUser("hello world", "hello"), false);
});
