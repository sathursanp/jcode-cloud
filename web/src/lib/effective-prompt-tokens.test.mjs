import assert from "node:assert/strict";
import test from "node:test";
import { effectivePromptTokens, effectivePromptTokensFromEvent } from "./effective-prompt-tokens.ts";

test("Claude uncached input plus cache read and creation gives the true context", () => {
  assert.equal(effectivePromptTokens(5166, 277230, 778), 283174);
});

test("inclusive provider shape (read <= input) keeps input", () => {
  assert.equal(effectivePromptTokens(190781, 188312, 0), 190781);
});

test("missing cache fields count as zero", () => {
  assert.equal(effectivePromptTokens(1200), 1200);
  assert.equal(effectivePromptTokensFromEvent({ type: "tokens", input: 1200, output: 340 }), 1200);
});

test("event reader sums Claude fields and accepts the _tokens aliases", () => {
  assert.equal(
    effectivePromptTokensFromEvent({ type: "tokens", input: 5166, cache_read_input: 277230, cache_creation_input: 778 }),
    283174,
  );
  assert.equal(
    effectivePromptTokensFromEvent({ input_tokens: 5166, cache_read_input_tokens: 277230, cache_creation_input_tokens: 778 }),
    283174,
  );
  assert.equal(
    effectivePromptTokensFromEvent({ input: 190781, cache_read_input: 188312, cache_creation_input: 0 }),
    190781,
  );
});

test("non-finite or negative values are treated as zero", () => {
  assert.equal(effectivePromptTokens(Number.NaN, 10, 0), 10);
  assert.equal(effectivePromptTokens(100, -5, Number.POSITIVE_INFINITY), 100);
});
