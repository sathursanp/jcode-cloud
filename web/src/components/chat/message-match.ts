const ATTACHMENTS_MARKER = "Attached files (private local paths):\n";

// The API appends attachment references to the stored user message, so the
// server copy is "<text>\n\n<marker>..." (or "<marker>..." when there is no text).
export function serverMatchesLocalUser(serverContent: string, localContent: string): boolean {
  if (serverContent === localContent) return true;
  if (localContent) return serverContent.startsWith(`${localContent}\n\n${ATTACHMENTS_MARKER}`);
  return serverContent.startsWith(ATTACHMENTS_MARKER);
}
