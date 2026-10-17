import assert from "node:assert/strict";
import test from "node:test";
import { gatewayWsUrl } from "./gateway-url.ts";
import { safeNextPath } from "./safe-next.ts";

test("gateway socket uses the page's own origin and the cookie path", () => {
  assert.equal(gatewayWsUrl({ protocol: "http:", host: "jcode.example:8080" }), "ws://jcode.example:8080/api/v2/gateway/ws");
  assert.equal(gatewayWsUrl({ protocol: "https:", host: "jcode.example" }), "wss://jcode.example/api/v2/gateway/ws");
});

test("NEXT_PUBLIC_API_WS_ORIGIN overrides the page origin and drops a trailing slash", () => {
  const location = { protocol: "http:", host: "100.1.2.3:8080" };
  assert.equal(gatewayWsUrl(location, "ws://100.1.2.3:8081"), "ws://100.1.2.3:8081/api/v2/gateway/ws");
  assert.equal(gatewayWsUrl(location, "ws://100.1.2.3:8081/"), "ws://100.1.2.3:8081/api/v2/gateway/ws");
  assert.equal(gatewayWsUrl(location, "  "), "ws://100.1.2.3:8080/api/v2/gateway/ws");
});

test("safeNextPath keeps in-app paths and rejects anything that leaves the app", () => {
  assert.equal(safeNextPath("/chat?session=abc"), "/chat?session=abc");
  assert.equal(safeNextPath("/brain?path=index.md"), "/brain?path=index.md");
  assert.equal(safeNextPath("https://evil.example/"), "/");
  assert.equal(safeNextPath("//evil.example"), "/");
  assert.equal(safeNextPath("/\\evil.example"), "/");
  assert.equal(safeNextPath(""), "/");
  assert.equal(safeNextPath(null), "/");
  assert.equal(safeNextPath("/login?next=/chat"), "/");
  assert.equal(safeNextPath("/login"), "/");
});
