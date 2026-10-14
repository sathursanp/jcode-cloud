import assert from "node:assert/strict";
import test from "node:test";
import { matchSlashCommands } from "./slash-commands.ts";

test("a lone slash suggests all eight commands", () => {
  assert.equal(matchSlashCommands("/").length, 8);
});

test("a prefix returns the matching commands in list order", () => {
  assert.deepEqual(matchSlashCommands("/co").map((command) => command.name), ["/continue", "/compact"]);
});

test("a draft with arguments or whitespace suggests nothing", () => {
  assert.deepEqual(matchSlashCommands("/goal x"), []);
  assert.deepEqual(matchSlashCommands("/goal "), []);
});

test("a draft that does not start with a slash suggests nothing", () => {
  assert.deepEqual(matchSlashCommands("hello"), []);
  assert.deepEqual(matchSlashCommands(""), []);
});

test("matching is case-insensitive", () => {
  assert.deepEqual(matchSlashCommands("/GO").map((command) => command.name), ["/goal"]);
});

test("the removed-from-suggestions commands never appear", () => {
  const names = matchSlashCommands("/").map((command) => command.name);
  assert.equal(names.includes("/new"), false);
  assert.equal(names.includes("/clear"), false);
});
