import assert from "node:assert/strict";
import test from "node:test";
import { THEME_INIT_SCRIPT, nextPreference, parsePreference, resolveTheme } from "../src/lib/theme.ts";

test("parsePreference falls back to system for unknown values", () => {
  assert.equal(parsePreference("light"), "light");
  assert.equal(parsePreference("dark"), "dark");
  assert.equal(parsePreference(null), "system");
  assert.equal(parsePreference("sepia"), "system");
});

test("nextPreference cycles system, light, dark", () => {
  assert.equal(nextPreference("system"), "light");
  assert.equal(nextPreference("light"), "dark");
  assert.equal(nextPreference("dark"), "system");
});

test("resolveTheme follows the system only when the preference is system", () => {
  assert.equal(resolveTheme("system", true), "light");
  assert.equal(resolveTheme("system", false), "dark");
  assert.equal(resolveTheme("dark", true), "dark");
  assert.equal(resolveTheme("light", false), "light");
});

test("the init script pins only stored light or dark", () => {
  for (const [stored, expected] of [["light", "light"], ["dark", "dark"], ["sepia", null], [null, null]]) {
    const attrs = {};
    const localStorage = { getItem: () => stored };
    const document = { documentElement: { setAttribute: (name, value) => { attrs[name] = value; } } };
    new Function("localStorage", "document", THEME_INIT_SCRIPT)(localStorage, document);
    assert.equal(attrs["data-theme"] ?? null, expected);
  }
});
