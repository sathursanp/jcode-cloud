# 0002. Clients stream directly from the jcode gateway

> Partly superseded by [0004](0004-login-and-api-front-door.md). Clients no longer open the gateway themselves. They open `/api/v2/gateway/ws` on the API, which relays to the gateway, and the API sends `continue_on_disconnect`. The text below is kept as history.

Status: Partly superseded by [0004](0004-login-and-api-front-door.md)

## Context

Chat needs live streaming (text deltas, tool calls, interrupts) with low latency, and jcode already exposes a WebSocket gateway on `:7643` that the TUI protocol runs over. Proxying that stream through FastAPI would add a hop and a second implementation of the protocol.

## Decision

Browsers and phones open their own WebSocket to the jcode gateway. The API only hands out the token (`POST /api/v2/gateway-token`) and handles request/response work over REST. The API also keeps its own short-lived gateway sockets for sending messages and actions, so a send works even when no client socket is open.

## Consequences

- Streaming has no extra hop, and the gateway's protocol is the only one to keep up with.
- Port 7643 must be reachable from clients, and they must hold a gateway credential. That credential is a full device token. See [0001](0001-trust-the-network.md).
- Browsers can't set WebSocket headers, so the web client sends the token in the query string.
- Turns started by the API depend on the API's socket staying open until the turn ends. Without `continue_on_disconnect`, an API restart crashes them. See [security](../../security.md#open-findings).
