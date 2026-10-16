# web

The Next.js app for jcode Cloud. Setup, configuration, development and deploy instructions are in the [root README](../README.md).

```bash
npm ci
npm run dev -- -p 8080        # needs the API on 127.0.0.1:8081, or MOCKS=1
npm run lint
node --test tests/*.test.mjs
```

## Configuration

- `API_ORIGIN` (build time, default `http://127.0.0.1:8081`): where `/api/v2/*` is rewritten. Next reads it when `next build` runs, so set it before building.
- `NEXT_PUBLIC_API_WS_ORIGIN` (build time, optional, e.g. `ws://100.x.y.z:8081`): opens the gateway socket straight at the API instead of through Next. Use it only if the Next proxy cannot carry WebSocket upgrades in your setup. `next start` does forward them through the rewrite.

The browser signs in at `/login` with a session cookie. The gateway token never reaches the page.
