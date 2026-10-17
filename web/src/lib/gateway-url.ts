/**
 * WebSocket URL of the API's authenticated gateway proxy. The browser's session cookie authenticates it, so no
 * token is passed. `apiWsOrigin` (NEXT_PUBLIC_API_WS_ORIGIN) reaches the API directly when Next cannot proxy
 * WebSocket upgrades, for example `ws://100.x.y.z:8081`.
 */
export function gatewayWsUrl(location: Pick<Location, "protocol" | "host">, apiWsOrigin?: string | null): string {
  const override = apiWsOrigin?.trim().replace(/\/+$/, "");
  if (override) return `${override}/api/v2/gateway/ws`;
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${location.host}/api/v2/gateway/ws`;
}
