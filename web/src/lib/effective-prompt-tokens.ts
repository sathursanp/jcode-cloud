// Mirrors jcode's `effective_prompt_tokens`. Claude reports `input` as the uncached
// remainder (cache reads and creation are separate), so the true context is the sum.
// Other providers already include cached tokens in `input`, where read <= input.
export function effectivePromptTokens(input: number, cacheRead = 0, cacheCreation = 0): number {
  const base = finiteOrZero(input);
  const read = finiteOrZero(cacheRead);
  const creation = finiteOrZero(cacheCreation);
  return creation > 0 || read > base ? base + read + creation : base;
}

// Reads a `tokens` event's prompt usage, accepting the `_tokens` suffixed field names too.
export function effectivePromptTokensFromEvent(event: Record<string, unknown>): number {
  const pick = (...keys: string[]) => {
    for (const key of keys) {
      if (event[key] !== undefined && event[key] !== null) return Number(event[key]);
    }
    return 0;
  };
  return effectivePromptTokens(
    pick("input", "input_tokens"),
    pick("cache_read_input", "cache_read_input_tokens"),
    pick("cache_creation_input", "cache_creation_input_tokens"),
  );
}

function finiteOrZero(value: number): number {
  return Number.isFinite(value) && value > 0 ? value : 0;
}
