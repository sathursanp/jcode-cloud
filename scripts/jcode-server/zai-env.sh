#!/usr/bin/env bash
# Launches an MCP server with the Z.AI key in its environment. The key stays in ~/.config/jcode/zai.env
# (written at boot by jcode-load-env), so no secret is stored in this file.
# Usage: zai-env.sh <command> [args...]
set -euo pipefail
# shellcheck source=/dev/null
source "$HOME/.config/jcode/zai.env"
export Z_AI_API_KEY="${ZHIPU_API_KEY:?ZHIPU_API_KEY is missing from ~/.config/jcode/zai.env}"
export Z_AI_MODE="ZAI"
exec "$@"
