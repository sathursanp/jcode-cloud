import assert from "node:assert/strict";
import test from "node:test";
import { turnAssistantContent } from "../src/components/chat/turn-assistant-content.ts";

const assistant = (id, overrides = {}) => ({ id, role: "assistant", content: id, ...overrides });

test("Working keeps the latest settled commentary in the drawer until done", () => {
  const first = assistant("first commentary");
  const latest = assistant("latest commentary");
  const messages = [first, latest];

  const working = turnAssistantContent(messages, true);
  assert.deepEqual(working.intermediateAssistantMessages, messages);
  assert.equal(working.answerMessage, undefined);

  const done = turnAssistantContent(messages, false);
  assert.equal(done.answerMessage, latest);
  assert.deepEqual(done.intermediateAssistantMessages, [first]);
});

test("Working includes every streaming message, not only earlier settled notes", () => {
  const settled = assistant("settled commentary");
  const earlierStream = assistant("earlier streaming commentary", { isStreaming: true });
  const currentStream = assistant("current streaming commentary", { isStreaming: true });
  const messages = [settled, earlierStream, currentStream];

  const working = turnAssistantContent(messages, true);
  assert.deepEqual(working.intermediateAssistantMessages, messages);
  assert.equal(working.answerMessage, undefined);
});

test("done exposes only the last ordinary non-empty answer and keeps gated notes inside", () => {
  const note = assistant("ordinary commentary");
  const final = assistant("final answer");
  const gated = assistant("silent gate note", { afterSilentGate: true });
  const empty = assistant("empty", { content: " \n " });
  const messages = [note, final, gated, empty];

  const working = turnAssistantContent(messages, true);
  assert.equal(working.answerMessage, undefined);
  assert.deepEqual(working.intermediateAssistantMessages, [note, final, gated]);

  const done = turnAssistantContent(messages, false);
  assert.equal(done.answerMessage, final);
  assert.deepEqual(done.intermediateAssistantMessages, [note, gated]);
});

test("done preserves the existing all-gated fallback and ignores empty content", () => {
  const first = assistant("first gated note", { afterSilentGate: true });
  const latest = assistant("latest gated note", { afterSilentGate: true });
  const done = turnAssistantContent([first, latest], false);
  assert.equal(done.answerMessage, latest);
  assert.deepEqual(done.intermediateAssistantMessages, [first]);

  for (const isWorking of [true, false]) {
    assert.deepEqual(turnAssistantContent([assistant("empty", { content: "  " })], isWorking), {
      answerMessage: undefined,
      intermediateAssistantMessages: [],
    });
  }
});
