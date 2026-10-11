import assert from "node:assert/strict";
import test from "node:test";
import { splitSnippet } from "./snippet.ts";

test("splitSnippet marks only the text between mark tags", () => {
  assert.deepEqual(splitSnippet("alpha <mark>beta</mark> gamma"), [
    { text: "alpha ", hit: false },
    { text: "beta", hit: true },
    { text: " gamma", hit: false },
  ]);
});

test("splitSnippet keeps other angle brackets as literal text", () => {
  assert.deepEqual(splitSnippet("a <b> <mark>c</mark> <div>"), [
    { text: "a <b> ", hit: false },
    { text: "c", hit: true },
    { text: " <div>", hit: false },
  ]);
});

test("splitSnippet handles adjacent and missing markers", () => {
  assert.deepEqual(splitSnippet("<mark>one</mark><mark>two</mark>"), [
    { text: "one", hit: true },
    { text: "two", hit: true },
  ]);
  assert.deepEqual(splitSnippet("plain text"), [{ text: "plain text", hit: false }]);
  assert.deepEqual(splitSnippet(""), []);
});
