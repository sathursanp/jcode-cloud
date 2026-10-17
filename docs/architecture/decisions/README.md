# Decision records

Short records of choices that shape the system: what was decided, why, and what it costs. Add one when a PR makes a choice a future reader would otherwise have to reverse-engineer. Number them in order and never reuse a number. To change a decision, add a new record that supersedes the old one.

| # | Decision | Status |
|---|---|---|
| [0001](0001-trust-the-network.md) | No login; trust the private network | Superseded by [0004](0004-login-and-api-front-door.md) |
| [0002](0002-stream-from-the-gateway.md) | Clients stream directly from the jcode gateway | Partly superseded by [0004](0004-login-and-api-front-door.md) |
| [0003](0003-turn-end-hooks-are-observers.md) | Integrations hang off jcode's `turn_end` hook | Accepted |
| [0004](0004-login-and-api-front-door.md) | Sign in, and make the API the only door to the gateway | Accepted |

Template:

```markdown
# NNNN. Title

Status: Proposed | Accepted | Superseded by NNNN

## Context
## Decision
## Consequences
```
