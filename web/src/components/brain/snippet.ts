export type SnippetPart = { text: string; hit: boolean };

// Splits a search snippet on the literal <mark> and </mark> markers the API emits.
// Any other text, including other angle brackets, stays as plain text.
export function splitSnippet(snippet: string): SnippetPart[] {
  const parts: SnippetPart[] = [];
  let hit = false;
  for (const token of snippet.split(/(<\/?mark>)/)) {
    if (token === "<mark>") {
      hit = true;
    } else if (token === "</mark>") {
      hit = false;
    } else if (token) {
      parts.push({ text: token, hit });
    }
  }
  return parts;
}
