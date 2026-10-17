# 0004. Sign in, and make the API the only door to the gateway

Status: Accepted

## Context

The API had no login, so anyone who could reach `:8080` could use it. One of its routes handed the jcode gateway token to any caller. Browsers and phones then connected to the gateway on `:7643` with that one shared token, and the browser put it in the query string. A shared device token gives full control of every session, and it could not be revoked for one client without breaking all of them.

A turn started by the API also died whenever the API's socket to the gateway closed, for example on an API restart, a deploy or a turn longer than 15 minutes. jcode aborts a turn when its only client disconnects.

## Decision

- **The API is the only door.** Every `/api/v2` route needs a signed-in caller, except `POST /auth/login`, `GET /health`, and `POST /internal/turn-end` from loopback without `X-Forwarded-For`.
- **Login.** Users sign in with a username and password. Passwords are stored as scrypt hashes. A web browser gets an HttpOnly `jcode_session` cookie. Each browser and phone gets its own credential, which can be revoked on its own. Only sha256 hashes of the tokens are stored.
- **Gateway behind the API.** Clients reach the gateway only through the API's `/api/v2/gateway/ws` proxy, which authenticates with the cookie or a Bearer header. The gateway is bound to loopback, and only the API holds its device token.
- **Turns survive disconnects.** The API sends `continue_on_disconnect: true` on every subscribe. An API restart or a dropped socket no longer aborts a turn. Only a jcode daemon restart does.
- **Usage caps.** Daily and monthly token caps (UTC) are stored in the auth database. They are checked before a REST message, on each WebSocket message and soft-interrupt frame, and before a goal's next turn.

## Alternatives considered

- **A shared API token only.** One secret for everyone. It cannot tell devices apart, and revoking it breaks every client at once. Rejected.
- **Gateway device pairing for each client.** Every browser and phone would be a separate device in jcode's `devices.json`, with direct access to the gateway. That puts the usage caps and the login check outside the API, and jcode has no users or caps of its own. Rejected.

## Consequences

- Clients need an account. The operator creates it with `python -m api.admin create-user`, and sets the caps with `set-caps`.
- Turns no longer die with the API, so restarts and deploys are safe between turns. A jcode daemon restart still ends a running turn.
- Caps are checked before a message or turn starts, so a turn that is already running can go past its cap.
- The API holds one gateway device (`ui-token`) for all of its gateway sockets. No client holds it any more, but revoking it in jcode cuts off every client until it is re-paired.
- The remaining gaps are listed in [security](../../security.md#remaining-gaps): some usage is not counted, caps can overshoot, a 401 sign-out keeps the push registration, the rate limiter is in memory, and a daemon restart still kills turns.
