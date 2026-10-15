# Development

## Run it locally

```bash
# API
cd api && .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8081 --reload

# Web (second shell)
cd web && npm run dev -- -p 8080
```

Open `http://localhost:8080`. For UI-only work without jcode, run `MOCKS=1 npm run dev -- -p 8080`. The mocks are in `web/mocks/`.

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
