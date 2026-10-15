# Deploy

The deploy scripts build and restart from the checkout on the host. They don't pull, so update the checkout first:

```bash
cd /home/ubuntu/jcode-ui-v2
git pull --ff-only
scripts/deploy.sh            # or deploy-api.sh / deploy-ui.sh alone
```

The services themselves are described in [install](install.md#6-run-the-two-services).

Three deploy scripts build on the host. All take an exclusive deploy lock (so two deploys never overlap) and the same flags: `--check-only` runs only the checks, `--no-restart` stops before the restart, and `--allow-dirty` skips the clean-tree check.

| Script | Deploys | Steps |
|---|---|---|
| `scripts/deploy-api.sh` | Backend | Refuses uncommitted changes in `api/`; installs `api/requirements.txt` into `api/.venv` (creating it if missing); runs the API tests; restarts `jcode-api-beta` and polls `:8081/api/v2/health`; warns if another process holds the Discord handoff port (`JCODE_HANDOFF_PORT`, default 8090). |
| `scripts/deploy-ui.sh` | Web UI | Refuses uncommitted changes in `web/`; runs `tsc` and lint; checks for at least 1.5 GB of free memory, then runs `npm run build` (memory-capped when a systemd user scope is available); restarts `jcode-cloud` and polls `:8080/api/v2/health`. |
| `scripts/deploy.sh` | Both | Runs `deploy-api.sh`, then `deploy-ui.sh`, under one lock. If the backend step fails, the UI is not deployed. |

The repo path defaults to `/home/ubuntu/jcode-ui-v2`; set `JCODE_UI_ROOT` to use another checkout. The unit names are set at the top of each script, so edit them for your host.

## What a deploy does not cover

- **The turn_end hook** runs straight from `scripts/` in the checkout, so `git pull` updates it. There is nothing to restart. When a change touches both the hook and `/handoff/post` or `/internal/turn-end`, deploy the API first. See [hooks](hooks.md#changing-the-hooks).
- **jcode itself** is installed and updated separately.
- **The iOS app** is installed from a Mac with `scripts/install-ios-mac.sh`.

## After a deploy

```bash
curl -fsS http://127.0.0.1:8081/api/v2/health   # API: "commit" is the deployed git commit
curl -fsS http://127.0.0.1:8080/api/v2/health   # through the Next.js proxy
```

A restart of the API kills turns that it started and that no browser or phone is watching. jcode marks those sessions Crashed (see [security](../security.md#open-findings)). Deploy between turns when you can.
