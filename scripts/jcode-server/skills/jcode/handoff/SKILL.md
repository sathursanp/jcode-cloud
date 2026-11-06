---
name: handoff
description: Hand the current jcode session off to Discord so replies can continue from a phone.
allowed-tools: bash
---

# Handoff

To hand off the current session, run:

```bash
handoff-discord start
```

Show the user the `Thread URL` printed by the command. Replies in that Discord
thread now reach the session.

Use `handoff-discord stop` to stop the handoff, or `handoff-discord status` to
check the gateway and active handoffs.
