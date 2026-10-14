export type SlashCommand = { name: string; args: string; hint: string };

export const SLASH_COMMANDS: SlashCommand[] = [
  { name: "/goal", args: " <objective>", hint: "Keep working until a judge says it's done" },
  { name: "/plan", args: " <task>", hint: "Plan before changing anything" },
  { name: "/continue", args: "", hint: "Pick up interrupted work" },
  { name: "/compact", args: "", hint: "Summarise the conversation" },
  { name: "/model", args: " [model]", hint: "Switch model" },
  { name: "/effort", args: " [level]", hint: "Set reasoning effort" },
  { name: "/rename", args: " <title>", hint: "Rename this session" },
  { name: "/handoff", args: " [label]", hint: "Continue this session in a Discord thread" },
];

// Suggest commands only while the draft is a bare "/word" (no whitespace yet).
export function matchSlashCommands(draft: string): SlashCommand[] {
  if (!draft.startsWith("/") || /\s/.test(draft)) return [];
  const query = draft.toLowerCase();
  return SLASH_COMMANDS.filter((command) => command.name.toLowerCase().startsWith(query));
}
