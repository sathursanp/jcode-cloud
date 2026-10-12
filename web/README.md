# web

The Next.js app for jcode Cloud. Setup, configuration, development and deploy instructions are in the [root README](../README.md).

```bash
npm ci
npm run dev -- -p 8080        # needs the API on 127.0.0.1:8081, or MOCKS=1
npm run lint
node --test tests/*.test.mjs
```
