import assert from "node:assert/strict";
import test from "node:test";
import { brainManagement, BrainManagementError, isProtectedBrainPath, newBrainPath } from "./management-client.ts";

test("protected operational paths never offer deletion, including case variants", () => {
  for (const path of ["", "index.md", "CONTEXT.md", "AGENTS.md", "settings.md", "Docs/token-baseline.md", "Rules", "Rules/nested/test.md", "Agents/state.md"]) {
    assert.equal(isProtectedBrainPath(path), true, path);
  }
  for (const path of ["Docs/note.md", "Projects/agents.md", "Research/rules.md"]) assert.equal(isProtectedBrainPath(path), false, path);
});

test("creation is restricted to a single child with a Markdown extension", () => {
  assert.equal(newBrainPath("Docs", "new note", "page"), "Docs/new note.md");
  assert.equal(newBrainPath("", "Readme.MD", "page"), "Readme.MD");
  assert.equal(newBrainPath("Docs", "Empty", "folder"), "Docs/Empty");
  for (const name of ["", ".", "..", "../escape", "nested/name", "bad\\name", ".trash", "bad\u0000name"]) {
    assert.throws(() => newBrainPath("Docs", name, "page"), Error, name);
  }
});

test("management requests encode segments and preserve revision/confirmation bodies", async () => {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    calls.push({ url, ...init });
    return new Response(JSON.stringify({ path: "Docs/a #.md" }), { status: 200 });
  };
  try {
    await brainManagement.createPage("Docs/a #.md", "draft");
    await brainManagement.deletePage("Docs/a #.md", "loaded-revision");
    await brainManagement.deleteFolder("Docs/Empty", "folder-revision");
    await brainManagement.restore("trash/id", "trash-revision");
    await brainManagement.permanentlyDelete("trash/id", "trash-revision");
    assert.equal(calls[0].url, "/api/v2/brain/pages/Docs/a%20%23.md");
    assert.equal(calls[0].method, "POST");
    assert.deepEqual(JSON.parse(calls[0].body), { content: "draft" });
    assert.deepEqual(JSON.parse(calls[1].body), { expected_revision: "loaded-revision" });
    assert.deepEqual(JSON.parse(calls[2].body), { expected_revision: "folder-revision" });
    assert.equal(calls[3].url, "/api/v2/brain/trash/trash%2Fid/restore");
    assert.deepEqual(JSON.parse(calls[4].body), { expected_revision: "trash-revision", confirmed: true });
  } finally { globalThis.fetch = original; }
});

test("HTTP failures retain visible status and server detail", async () => {
  const original = globalThis.fetch;
  try {
    for (const status of [409, 404, 413, 403]) {
      globalThis.fetch = async () => new Response(JSON.stringify({ detail: "Rejected safely" }), { status });
      await assert.rejects(brainManagement.tree(), (error) => error instanceof BrainManagementError && error.status === status && error.message.includes("Rejected safely"));
    }
    globalThis.fetch = async () => new Response(null, { status: 204 });
    await brainManagement.deletePage("Docs/test.md", "revision");
  } finally { globalThis.fetch = original; }
});
