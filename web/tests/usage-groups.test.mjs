import assert from "node:assert/strict";
import test from "node:test";
import {
  groupHeadingText,
  groupUsageWindows,
  groupedWindowLabel,
  hasUsageGroups,
  planFromExtraInfo,
} from "../src/components/dashboard/usage-groups.ts";

const antigravity = [
  { label: "Gemini weekly", group: "Gemini Models", window: "weekly" },
  { label: "Gemini 5-hour", group: "Gemini Models", window: "5h" },
  { label: "Claude and GPT weekly", group: "Claude and GPT models", window: "weekly" },
  { label: "Claude and GPT 5-hour", group: "Claude and GPT models", window: "5h" },
];

test("windows group in order of first appearance and keep API order within a group", () => {
  const groups = groupUsageWindows([
    { label: "A", group: "B" },
    { label: "C", group: "A" },
    { label: "D", group: "B" },
  ]);
  assert.deepEqual(groups.map((g) => g.group), ["B", "A"]);
  assert.deepEqual(groups[0].windows.map((w) => w.label), ["A", "D"]);
});

test("ungrouped windows form a null bucket and hasUsageGroups detects groups", () => {
  assert.equal(hasUsageGroups([{ label: "5-hour window" }]), false);
  assert.equal(hasUsageGroups(antigravity), true);
  const groups = groupUsageWindows([{ label: "x" }, { label: "y", group: null }]);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].group, null);
});

test("grouped row labels map weekly and 5h, falling back to the API label", () => {
  assert.equal(groupedWindowLabel(antigravity[0]), "Weekly");
  assert.equal(groupedWindowLabel(antigravity[1]), "5-hour");
  assert.equal(groupedWindowLabel({ label: "Custom", window: "monthly" }), "Custom");
  assert.equal(groupedWindowLabel({ label: "Plain" }), "Plain");
});

test("group headings use sentence case without lowercasing acronyms", () => {
  assert.equal(groupHeadingText("Gemini Models"), "Gemini models");
  assert.equal(groupHeadingText("Claude and GPT models"), "Claude and GPT models");
  assert.equal(groupHeadingText("Claude and GPT Models"), "Claude and GPT models");
});

test("plan is read case-insensitively from extra_info and ignored when blank", () => {
  assert.equal(planFromExtraInfo([["Plan", "Google AI Pro"]]), "Google AI Pro");
  assert.equal(planFromExtraInfo([["plan", "free"]]), "free");
  assert.equal(planFromExtraInfo([["Plan", "  "]]), null);
  assert.equal(planFromExtraInfo([["Last used", "now"]]), null);
  assert.equal(planFromExtraInfo(undefined), null);
});
