import type { TranscriptMessage } from "@/lib/api";

export function turnAssistantContent(
  messages: Array<TranscriptMessage & { afterSilentGate?: boolean }>,
  isWorking: boolean,
) {
  const nonEmptyAssistantMessages = messages.filter((message) => message.content.trim());
  const answerMessage = isWorking ? undefined : [...nonEmptyAssistantMessages].reverse().find((message) => !message.afterSilentGate) ?? nonEmptyAssistantMessages.at(-1);
  const intermediateAssistantMessages = nonEmptyAssistantMessages.filter((message) => message !== answerMessage);
  return { answerMessage, intermediateAssistantMessages };
}
