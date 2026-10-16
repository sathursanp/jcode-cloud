# 0001. No login; trust the private network

> Superseded by [0004](0004-login-and-api-front-door.md). The text below is kept as history: login and per-device credentials replaced it.

Status: Superseded by [0004](0004-login-and-api-front-door.md)

## Context

jcode Cloud is a personal control plane for one jcode host. Everything it can do (send messages, switch models, read every session) is something the host owner can already do. It is reached from the owner's own browsers and phones, normally over a tailnet.

## Decision

jcode Cloud has no user accounts or login. The API binds to loopback, Next.js is the only way in from the network, and `tailnet_request_guard` rejects requests whose Host or Origin isn't loopback, `jcode-cloud`, `*.ts.net` or `100.64.0.0/10`. Access control is network reachability.

## Consequences

- Nothing extra to set up, and no credentials to store besides jcode's own.
- Anyone who can reach `:8080` can do anything, including fetching the gateway token with `POST /api/v2/gateway-token`. On a shared tailnet, that means everyone on it.
- The Host/Origin check stops DNS rebinding and cross-site POSTs from browsers. It doesn't stop a script on the network, which can set any Host header.
- Revisit this if the deployment is ever shared or exposed beyond one person's devices. The options and open findings are in [security](../../security.md).
