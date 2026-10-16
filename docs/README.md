# jcode Cloud docs

| I want to… | Read |
|---|---|
| Understand how the pieces connect | [Architecture overview](architecture/overview.md), then the [interactive map](architecture/map.html) |
| Follow one request end to end | [Flows](architecture/flows.md): sign-in, iOS sign-in, send a message, goals, Discord, Brain, graphs |
| Know why it's built this way | [Decision records](architecture/decisions/README.md) |
| Install it on a host | [Install](setup/install.md) |
| Look up a setting | [Configuration](setup/configuration.md) |
| Set token caps, add users, revoke a device | [Usage caps and admin commands](setup/install.md#usage-caps), [create users and set caps](setup/deploy.md#6-create-the-first-user-and-set-caps) |
| Set up goals, push and Discord replies | [The turn_end hook](setup/hooks.md), [Discord handoff](setup/discord.md), [Push notifications](setup/push.md) |
| Deploy a change | [Deploy](setup/deploy.md) |
| Find a route and who calls it | [API reference](api/reference.md) (generated), [openapi.json](api/openapi.json) |
| Fix something that broke | [Runbook](operations/runbook.md) |
| Know what's exposed and what's open | [Security](security.md) |
| Run it locally, test it, keep these docs current | [Development](development.md) |
| Build or run the iOS app | [`ios/README.md`](../ios/README.md) |

## The interactive map

[`architecture/map.html`](architecture/map.html) is a pannable, zoomable map with 52 components, 79 connections and 7 highlightable flows. Clicking a box shows its files, routes and callers. GitHub shows the file as source, so open it from a clone in a browser (`open docs/architecture/map.html`; it works from `file://`). Its data is in [`architecture/map.js`](architecture/map.js), and a test keeps the route table in step with the API.

## Conventions

- Diagrams in Markdown are [Mermaid](https://mermaid.js.org/), which GitHub renders inline.
- File references are repo-relative. References into jcode are marked *jcode* and point at paths in [1jehuang/jcode](https://github.com/1jehuang/jcode).
- Anything inferred rather than read in code is labelled as inferred.
- `api/tests/test_docs.py` checks routes, generated files and links. See [Development](development.md#keeping-the-docs-current).
