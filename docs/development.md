# Development

## Run it locally

```bash
# API
cd api && .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8081 --reload

# Web (second shell)
cd web && npm run dev -- -p 8080
```

Before the first sign-in against a real API, create a user from the repository root:

```bash
api/.venv/bin/python -m api.admin create-user <name>
```

Open `http://localhost:8080` and sign in as that user. The API keeps its auth database under `~/.jcode` by default (`JCODE_AUTH_DB`).

For UI-only work without jcode, run `MOCKS=1 npm run dev -- -p 8080`. `MOCKS=1` skips login. The sign-in page accepts any username and password, and `/auth/me`, usage, chat and the other data calls return fixtures from `web/mocks/`. The API is not contacted and no gateway socket is opened, so use a real API to test login, caps or device revocation.

## Tests

```bash
cd api && .venv/bin/python -m pytest -q               # API, including the docs checks
cd web && npm run lint && node --test tests/*.test.mjs  # web
cd ios && swift test                                   # JCodeKit (macOS)
```

CI (`.github/workflows/ci.yml`) runs the API tests on pull requests to `main`.

For UI screenshots, `node scripts/shot.mjs <url> <out.png> [--wait …] [--click …]` runs headless Chromium in a throwaway context.

## Keeping the docs current

`api/tests/test_docs.py` fails the build when the docs fall behind the code:

| Check | Fails when | Fix |
|---|---|---|
| Map covers every route | A route is added or removed without updating `routes` in [`architecture/map.js`](architecture/map.js) | Add or remove the route entry, with its `node` and `callers` |
| Generated API docs | [`api/openapi.json`](api/openapi.json) or [`api/reference.md`](api/reference.md) differs from the app | `api/.venv/bin/python scripts/gen-openapi.py` |
| Map references | An edge, flow or route points at an id that doesn't exist | Fix the id in `map.js` |
| Links | A relative link in `README.md` or `docs/` points at a missing file | Fix the link |

What the tests can't see, and a PR should update by hand:

- **A new connection** (a service calling a new store, a client calling a new route): add the node or edge to `map.js`, and to the diagram in [architecture/overview.md](architecture/overview.md) if it changes the big picture.
- **A changed flow**: update its sequence diagram in [architecture/flows.md](architecture/flows.md) and its `steps` in `map.js`.
- **A new setting**: add it to [setup/configuration.md](setup/configuration.md).
- **A decision that shapes the system**: add a short record under [architecture/decisions](architecture/decisions/).

Edges in `map.js` that weren't seen in code carry `"inferred": true` and render dashed. Keep that distinction when you add one.
