#!/usr/bin/env bash
# Reproduce the jcode-cloud jcode setup on a new Ubuntu server.
# Spec: brain/Docs/jcode-setup-differences.md. Templates live in scripts/jcode-server/.
#
# Usage: sudo scripts/bootstrap-jcode.sh [--prefix DIR] [--dry-run] [--user NAME]
#                                        [--skip-install] [--force-config] [--repo PATH]
#
# Secrets are never stored in this repo. The Discord token comes from SSM at install time and
# the CLIProxyAPI keys are generated locally. Optional environment overrides:
#   JCODE_SSM_REGION (us-east-1)   JCODE_SSM_PREFIX (/jcode)   JCODE_TS_HOSTNAME (jcode-cloud)
#   JCODE_USER (ubuntu)            JCODE_DISCORD_CHANNEL_ID    JCODE_APNS_KEY_PATH
#   JCODE_APNS_KEY_ID              JCODE_APNS_TEAM_ID          JCODE_APNS_TOPIC
#   (the [push] table is written only when all four APNS variables are set)
#
# Step 2b installs uv, graphify, the Chromium headless shell for scripts/shot.mjs and the pinned
# CLIProxyAPI binary as JCODE_USER, only when missing. Step 2c seeds the vendored skills (scripts/jcode-server/skills)
# and runs the npx skills restore as JCODE_USER. --skip-install skips the network steps. Prefix and dry-run runs
# only log the network steps, but still write the local seeds (skills, symlinks, skills-lock.json).
#
# --prefix DIR writes every absolute path under DIR and runs no systemctl, loginctl, aws,
# tailscale, curl or chown. Secrets become PREFIX-DUMMY-SECRET. It exists for testing.
# --dry-run prints what would happen and writes nothing.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd -- "$SCRIPT_DIR/.." && pwd)"
PREFIX=""
DRY_RUN=false
JUSER="${JCODE_USER:-ubuntu}"
SKIP_INSTALL=false
FORCE_CONFIG=false
SSM_REGION="${JCODE_SSM_REGION:-us-east-1}"
SSM_PREFIX="${JCODE_SSM_PREFIX:-/jcode}"
TS_HOSTNAME="${JCODE_TS_HOSTNAME:-jcode-cloud}"
DISCORD_CHANNEL_ID="${JCODE_DISCORD_CHANNEL_ID:-1540999281786228753}"
DUMMY_SECRET="PREFIX-DUMMY-SECRET"
STAGE=""
JGROUP=""

usage() {
  printf 'Usage: %s [--prefix DIR] [--dry-run] [--user NAME] [--skip-install] [--force-config] [--repo PATH]\n' "$0" >&2
}

while (($#)); do
  case "$1" in
    --prefix)
      if (($# < 2)); then usage; exit 2; fi
      PREFIX="${2%/}"
      shift
      ;;
    --dry-run) DRY_RUN=true ;;
    --user)
      if (($# < 2)); then usage; exit 2; fi
      JUSER="$2"
      shift
      ;;
    --repo)
      if (($# < 2)); then usage; exit 2; fi
      REPO="$(cd -- "$2" && pwd)"
      shift
      ;;
    --skip-install) SKIP_INSTALL=true ;;
    --force-config) FORCE_CONFIG=true ;;
    -h|--help) usage; exit 0 ;;
    *) usage; exit 2 ;;
  esac
  shift
done

TEMPLATES="$REPO/scripts/jcode-server"
HOME_REAL="/home/$JUSER"
HOME_P="$(printf '%s%s' "$PREFIX" "$HOME_REAL")"
LIVE=true
if [[ -n "$PREFIX" || "$DRY_RUN" == true ]]; then LIVE=false; fi
# LIVE means a real run on this machine: systemctl, loginctl, aws, tailscale and chown are used.

# Values the templates read (RV_<NAME> -> @NAME@). Real absolute paths, never the prefix.
export RV_USER="$JUSER" RV_HOME="$HOME_REAL" RV_REPO="$REPO"

# Python helper, run with `python3 -I -c`. Fills @NAME@ from RV_NAME and escapes for a
# double-quoted TOML/YAML/systemd value. Fails if a placeholder has no value.
read -r -d '' RENDER_PY <<'PYEOF' || true
import os
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
with open(src, encoding="utf-8") as fh:
    text = fh.read()


def esc(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def fill(match):
    name = match.group(1)
    key = "RV_" + name
    if key not in os.environ:
        sys.exit("render: no value for @%s@ in %s" % (name, src))
    return esc(os.environ[key])


out = re.sub(r"@([A-Z][A-Z0-9_]*)@", fill, text)
with open(dst, "w", encoding="utf-8") as fh:
    fh.write(out)
PYEOF

# Prints the api-keys entry of a CLIProxyAPI config (used only to reuse an existing key).
read -r -d '' YAML_KEY_PY <<'PYEOF' || true
import re
import sys

lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
start = next((i for i, line in enumerate(lines) if re.match(r"^api-keys:\s*$", line)), None)
if start is None:
    sys.exit(1)
for line in lines[start + 1:]:
    match = re.match(r"^\s*-\s*[\"']?([^\"'\s]+)[\"']?\s*$", line)
    if match:
        print(match.group(1))
        sys.exit(0)
    if line.strip() and not line.lstrip().startswith("-"):
        break
sys.exit(1)
PYEOF

step() { printf '\n== %s\n' "$*"; }
log() { printf '   %s\n' "$*"; }
notice() { printf 'NOTICE: %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# Maps an absolute target path to the path shown and written (under --prefix when given).
pth() { printf '%s%s' "$PREFIX" "$1"; }
rel() { printf '%s' "${1#"$PREFIX"}"; }

owned_by_user() {
  if [[ "$LIVE" == true ]]; then chown -- "$JUSER:$JGROUP" "$@"; fi
  return 0
}

# Creates missing directories from the top down and gives the new ones to the user.
# Only the leaf gets MODE; existing directories are never touched.
ensure_user_dir() {
  local dir="$1" mode="$2" p="$1" d
  local -a missing=()
  while [[ ! -e "$p" ]]; do
    missing=("$p" "${missing[@]}")
    p="$(dirname -- "$p")"
  done
  if ((${#missing[@]} == 0)); then return 0; fi
  if [[ "$DRY_RUN" == true ]]; then
    log "[dry-run] would create $(rel "$dir") (mode $mode, owner $JUSER)"
    return 0
  fi
  for d in "${missing[@]}"; do mkdir -- "$d"; done
  chmod "$mode" -- "$dir"
  owned_by_user "${missing[@]}"
}

ensure_root_dir() {
  if [[ "$DRY_RUN" == true ]]; then
    [[ -d "$1" ]] || log "[dry-run] would create $(rel "$1")"
    return 0
  fi
  mkdir -p -- "$1"
}

# Installs SRC to DEST with MODE. OWNER is root or user. Identical content is left alone.
put_file() {
  local src="$1" dest="$2" mode="$3" owner="$4" status=created
  if [[ "$DRY_RUN" == true ]]; then
    log "[dry-run] would install $(rel "$dest") (mode $mode, owner $owner)"
    return 0
  fi
  if [[ -f "$dest" ]] && cmp -s -- "$src" "$dest"; then
    log "unchanged $(rel "$dest")"
    return 0
  fi
  if [[ -e "$dest" ]]; then status=updated; fi
  install -D -m "$mode" -- "$src" "$dest"
  if [[ "$owner" == user ]]; then owned_by_user "$dest"; fi
  log "$status $(rel "$dest")"
}

# Renders TEMPLATE with the RV_* variables already exported, then installs it.
put_rendered() {
  local tmpl="$1" dest="$2" mode="$3" owner="$4" name
  if [[ "$DRY_RUN" == true ]]; then
    log "[dry-run] would render $(basename -- "$tmpl") and install $(rel "$dest") (mode $mode)"
    return 0
  fi
  name="$(basename -- "$dest")"
  python3 -I -c "$RENDER_PY" "$tmpl" "$STAGE/$name"
  put_file "$STAGE/$name" "$dest" "$mode" "$owner"
}

# Creates a symlink to the repo hook. Anything already at the link path is left alone.
link_hook() {
  local target="$1" link="$2"
  if [[ -L "$link" && "$(readlink -- "$link")" == "$target" ]]; then
    log "unchanged $(rel "$link") -> $target"
    return 0
  fi
  if [[ -e "$link" || -L "$link" ]]; then
    notice "$(rel "$link") already exists and differs from $target; left it alone"
    return 0
  fi
  if [[ "$DRY_RUN" == true ]]; then
    log "[dry-run] would link $(rel "$link") -> $target"
    return 0
  fi
  ln -s -- "$target" "$link"
  log "linked $(rel "$link") -> $target"
}

# Runs the put_* command given after DEST only when DEST is missing or --force-config is set.
seed() {
  local dest="$1"
  shift
  if [[ -e "$dest" && "$FORCE_CONFIG" != true ]]; then
    notice "$(rel "$dest") exists; left unchanged (pass --force-config to replace it)"
    return 0
  fi
  "$@"
}

if [[ "$DRY_RUN" != true ]]; then
  STAGE="$(mktemp -d)"
  trap 'rm -rf -- "$STAGE"' EXIT
fi

# ---------------------------------------------------------------------------------------------
step "1. Preflight"
if [[ "$LIVE" == true && "$(id -u)" -ne 0 ]]; then
  die "run as root (sudo) on the target server"
fi
command -v systemctl >/dev/null 2>&1 || die "systemctl not found: systemd is required"
if [[ "$LIVE" == true && ! -d /run/systemd/system ]]; then
  die "systemd is not running on this machine (/run/systemd/system is missing)"
fi
for cmd in curl openssl runuser sed git npm node tar sha256sum awk; do
  command -v "$cmd" >/dev/null 2>&1 || die "$cmd not found (install it and rerun)"
done
node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 20 || (a === 20 && b >= 9) ? 0 : 1)' \
  || die "node >= 20.9 is required (Next 16); found $(node -v). Install Node 22 LTS and rerun"
python3 -I -c 'import sys, tomllib; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || die "python3 >= 3.11 with tomllib is required"
python3 -I -c 'import venv, ensurepip' 2>/dev/null \
  || die "python3 venv and ensurepip are missing: apt-get install python3-venv"
if [[ "$LIVE" == true ]]; then
  command -v aws >/dev/null 2>&1 || die "aws CLI not found (needed for SSM secrets)"
  command -v tailscale >/dev/null 2>&1 || die "tailscale not found (needed for jcode-load-env)"
  id -u -- "$JUSER" >/dev/null 2>&1 || die "user $JUSER does not exist"
  JGROUP="$(id -gn -- "$JUSER")"
else
  JGROUP="$JUSER"
  if [[ "$DRY_RUN" != true && -n "$PREFIX" ]]; then
    log "prefix mode: $PREFIX (secrets are $DUMMY_SECRET; no system commands run)"
  fi
fi
for f in config.toml.tmpl config-push.toml.tmpl cliproxyapi-config.yaml.tmpl jcode-load-env \
  jcode-env.service jcode-server.service.tmpl jcode-update.service.tmpl jcode-update.timer \
  profile-jcode.sh cliproxyapi-antigravity.service jcode-api-beta.service.tmpl \
  jcode-cloud.service.tmpl brain-backup.service.tmpl brain-backup.timer brain-backup \
  mcp.json mcp-optional.json.tmpl zai-env.sh skills/skills-lock.json skills/jcode/handoff/SKILL.md; do
  [[ -f "$TEMPLATES/$f" ]] || die "missing template: $TEMPLATES/$f"
done
[[ -x "$REPO/scripts/setup-jcode.sh" ]] || die "missing $REPO/scripts/setup-jcode.sh"
[[ -x "$REPO/scripts/handoff-discord" ]] || die "missing $REPO/scripts/handoff-discord"
[[ -d "$TEMPLATES/skills/agents" && -d "$TEMPLATES/skills/jcode" ]] || die "missing vendored skills under $TEMPLATES/skills"
[[ -f "$REPO/scripts/systemd/jcode-graph-refresh.service" ]] || die "missing repo graph-refresh units"
log "ok (user $JUSER, home $HOME_REAL, repo $REPO)"

# ---------------------------------------------------------------------------------------------
step "2. jcode binary"
JCODE_BIN="$HOME_P/.local/bin/jcode"
if [[ -e "$JCODE_BIN" ]]; then
  log "found $(rel "$JCODE_BIN"); skipping install"
elif [[ "$SKIP_INSTALL" == true ]]; then
  notice "--skip-install: jcode is not installed. Install it as $JUSER before starting jcode-server."
elif [[ -n "$PREFIX" ]]; then
  log "prefix mode: the jcode installer is not run"
elif [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] would run as $JUSER: curl -fsSL https://jcode.sh/install | bash"
else
  runuser -u "$JUSER" -- env HOME="$HOME_REAL" bash -c 'set -o pipefail; curl -fsSL https://jcode.sh/install | bash'
  [[ -e "$JCODE_BIN" ]] || die "installer finished but $JCODE_BIN is missing"
  log "installed jcode for $JUSER"
fi

# ---------------------------------------------------------------------------------------------
step "2b. optional tools: uv, graphify, Chromium headless shell for scripts/shot.mjs, CLIProxyAPI binary"
UV_BIN="$HOME_P/.local/bin/uv"
GRAPHIFY_BIN="$HOME_P/.local/bin/graphify"
GRAPHIFY_SPEC='graphifyy[openai]==0.9.61'
PW_CACHE="$HOME_P/.cache/ms-playwright"
PW_VERSION="$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["packages"]["node_modules/playwright-core"]["version"])' "$REPO/web/package-lock.json")" \
  || die "cannot read the playwright-core version from web/package-lock.json"
as_user() { runuser -u "$JUSER" -- env HOME="$HOME_REAL" PATH="$HOME_REAL/.local/bin:$PATH" "$@"; }
if [[ "$SKIP_INSTALL" == true ]]; then
  log "--skip-install: uv, graphify and Chromium are not installed"
elif [[ "$DRY_RUN" == true || -n "$PREFIX" ]]; then
  log "dry-run or prefix: no optional tools are installed. A live run installs these as $JUSER when missing:"
  log "  uv: curl -LsSf https://astral.sh/uv/install.sh | sh"
  log "  graphify: uv tool install '$GRAPHIFY_SPEC'"
  log "  Chromium: npx -y playwright-core@$PW_VERSION install --with-deps chromium-headless-shell (as root, cache given to $JUSER)"
else
  if [[ -x "$UV_BIN" ]]; then
    log "found $(rel "$UV_BIN")"
  else
    as_user bash -c 'set -o pipefail; curl -LsSf https://astral.sh/uv/install.sh | sh'
    [[ -x "$UV_BIN" ]] || die "uv installer finished but $UV_BIN is missing"
    log "installed uv for $JUSER"
  fi
  if [[ -x "$GRAPHIFY_BIN" ]]; then
    log "found $(rel "$GRAPHIFY_BIN")"
  else
    as_user "$UV_BIN" tool install "$GRAPHIFY_SPEC"
    [[ -x "$GRAPHIFY_BIN" ]] || die "uv tool install finished but $GRAPHIFY_BIN is missing"
    log "installed graphify for $JUSER"
  fi
  # Runs as root because --with-deps installs the system libraries with apt. The cache is then given to the user.
  if compgen -G "$PW_CACHE/chromium_headless_shell-*" >/dev/null; then
    log "found a Chromium headless shell in $(rel "$PW_CACHE")"
  else
    ensure_user_dir "$PW_CACHE" 755
    (cd -- "$STAGE" && PLAYWRIGHT_BROWSERS_PATH="$PW_CACHE" npx -y "playwright-core@$PW_VERSION" install --with-deps chromium-headless-shell)
    chown -R -- "$JUSER:$JGROUP" "$PW_CACHE"
    log "installed the Chromium headless shell in $(rel "$PW_CACHE")"
  fi
fi

# CLIProxyAPI binary for the antigravity provider. Pinned, downloaded from the upstream release and
# checked against its checksums.txt. The OAuth login stays manual (step 8).
CLIPROXY_VERSION=7.3.16
CLIPROXY_BIN="$HOME_P/.local/bin/cliproxyapi-antigravity"
install_cliproxy() {
  local arch asset base dl="$STAGE/cliproxy" want got
  case "$(uname -m)" in
    aarch64|arm64) arch=aarch64 ;;
    x86_64) arch=amd64 ;;
    *) die "no CLIProxyAPI build for $(uname -m)" ;;
  esac
  asset="CLIProxyAPI_${CLIPROXY_VERSION}_linux_${arch}.tar.gz"
  base="https://github.com/router-for-me/CLIProxyAPI/releases/download/v${CLIPROXY_VERSION}"
  mkdir -p -- "$dl"
  curl -fsSL --proto '=https' --tlsv1.2 -o "$dl/checksums.txt" "$base/checksums.txt"
  curl -fsSL --proto '=https' --tlsv1.2 -o "$dl/$asset" "$base/$asset"
  want="$(awk -v f="$asset" '$2 == f { print $1 }' "$dl/checksums.txt")"
  [[ -n "$want" ]] || die "$asset is not listed in checksums.txt"
  got="$(sha256sum -- "$dl/$asset" | awk '{ print $1 }')"
  [[ "$got" == "$want" ]] || die "sha256 mismatch for $asset: expected $want, got $got"
  tar -xzf "$dl/$asset" -C "$dl" cli-proxy-api
  [[ -f "$dl/cli-proxy-api" ]] || die "$asset does not contain cli-proxy-api"
  put_file "$dl/cli-proxy-api" "$CLIPROXY_BIN" 755 user
}
if [[ -e "$CLIPROXY_BIN" ]]; then
  log "found $(rel "$CLIPROXY_BIN")"
elif [[ "$SKIP_INSTALL" == true ]]; then
  notice "--skip-install: $(rel "$CLIPROXY_BIN") is missing. Install CLIProxyAPI v$CLIPROXY_VERSION as $JUSER before starting the unit."
elif [[ "$DRY_RUN" == true || -n "$PREFIX" ]]; then
  log "dry-run or prefix: would download CLIProxyAPI v$CLIPROXY_VERSION, verify its sha256 and install $(rel "$CLIPROXY_BIN")"
else
  ensure_user_dir "$HOME_P/.local/bin" 755
  install_cliproxy
  log "installed CLIProxyAPI v$CLIPROXY_VERSION as $(rel "$CLIPROXY_BIN")"
fi

# ---------------------------------------------------------------------------------------------
step "2c. skills: vendored agents and jcode skills seeded when missing, then the npx restore"
SKILLS_SRC="$TEMPLATES/skills"
# Copies the vendored skill dir SRC to DEST only when DEST is missing. Returns 1 when DEST exists.
seed_skill_dir() {
  local src="${1%/}" dest="$2"
  if [[ -e "$dest" ]]; then return 1; fi
  if [[ "$DRY_RUN" != true ]]; then
    mkdir -- "$dest"
    cp -a -- "$src/." "$dest/"
    if [[ "$LIVE" == true ]]; then chown -R -- "$JUSER:$JGROUP" "$dest"; fi
  fi
  return 0
}
ensure_user_dir "$HOME_P/.agents/skills" 755
seeded=0; present=0
for src in "$SKILLS_SRC"/agents/*/; do
  [[ -d "$src" ]] || continue
  if seed_skill_dir "$src" "$HOME_P/.agents/skills/$(basename -- "$src")"; then
    seeded=$((seeded + 1))
  else
    present=$((present + 1))
  fi
done
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] would seed $seeded agents skills to $(rel "$HOME_P/.agents/skills") ($present already present)"
else
  log "agents skills: $seeded seeded, $present already present in $(rel "$HOME_P/.agents/skills")"
fi
# Claude Code reads the same skills through relative symlinks. Existing entries are never replaced.
ensure_user_dir "$HOME_P/.claude/skills" 755
linked=0; linked_ok=0
for src in "$SKILLS_SRC"/agents/*/; do
  [[ -d "$src" ]] || continue
  name="$(basename -- "$src")"
  link="$HOME_P/.claude/skills/$name"; target="../../.agents/skills/$name"
  if [[ -L "$link" && "$(readlink -- "$link")" == "$target" ]]; then
    linked_ok=$((linked_ok + 1))
  elif [[ -e "$link" || -L "$link" ]]; then
    notice "$(rel "$link") exists and is not the expected link; left alone"
  elif [[ "$DRY_RUN" == true ]]; then
    linked=$((linked + 1))
  else
    ln -s -- "$target" "$link"
    if [[ "$LIVE" == true ]]; then chown -h -- "$JUSER:$JGROUP" "$link"; fi
    linked=$((linked + 1))
  fi
done
log "claude skill links: $linked created, $linked_ok already correct"
# jcode skills, including /handoff, which tells the agent to run handoff-discord.
ensure_user_dir "$HOME_P/.jcode/skills" 755
jseeded=0; jpresent=0
for src in "$SKILLS_SRC"/jcode/*/; do
  [[ -d "$src" ]] || continue
  if seed_skill_dir "$src" "$HOME_P/.jcode/skills/$(basename -- "$src")"; then
    jseeded=$((jseeded + 1))
  else
    jpresent=$((jpresent + 1))
  fi
done
log "jcode skills: $jseeded seeded, $jpresent already present in $(rel "$HOME_P/.jcode/skills")"
LOCK_DEST="$HOME_P/skills-lock.json"
if [[ -e "$LOCK_DEST" ]]; then
  log "found $(rel "$LOCK_DEST")"
else
  put_file "$SKILLS_SRC/skills-lock.json" "$LOCK_DEST" 644 user
fi
# Network restore. Failures are NOTICEs and never abort the bootstrap.
TASTE_SKILLS=(brandkit industrial-brutalist-ui gpt-taste image-to-code imagegen-frontend-mobile imagegen-frontend-web minimalist-ui full-output-enforcement redesign-existing-projects high-end-visual-design stitch-design-taste design-taste-frontend design-taste-frontend-v1)
VERCEL_SKILLS=(web-design-guidelines)
skills_add() { # REPO NAME...
  local repo="$1"; shift
  as_user bash -c 'cd -- "$1" && npx -y skills add "$2" -g -y --copy -a universal -a claude-code -s "${@:3}"' \
    bash "$HOME_REAL" "$repo" "$@"
}
if [[ "$SKIP_INSTALL" == true ]]; then
  log "--skip-install: the npx skills restore is not run"
elif [[ "$DRY_RUN" == true || -n "$PREFIX" ]]; then
  log "dry-run or prefix: would run as $JUSER in $(rel "$HOME_REAL"): npx -y skills experimental_install"
  log "dry-run or prefix: would run npx skills add for ${#TASTE_SKILLS[@]} Leonxlnx/taste-skill skills and ${#VERCEL_SKILLS[@]} vercel-labs/agent-skills skill"
else
  as_user bash -c 'cd -- "$1" && npx -y skills experimental_install' bash "$HOME_REAL" \
    || notice "skills experimental_install failed; rerun: cd $HOME_REAL && npx -y skills experimental_install"
  skills_add Leonxlnx/taste-skill "${TASTE_SKILLS[@]}" \
    || notice "npx skills add (Leonxlnx/taste-skill) failed; rerun it as $JUSER from $HOME_REAL"
  skills_add vercel-labs/agent-skills "${VERCEL_SKILLS[@]}" \
    || notice "npx skills add (vercel-labs/agent-skills) failed; rerun it as $JUSER from $HOME_REAL"
  log "skills restore step done (any failure is a NOTICE above)"
fi

# ---------------------------------------------------------------------------------------------
step "3. jcode-load-env, bootstrap.env, systemd units and drop-ins, profile.d"
ensure_root_dir "$(pth /usr/local/sbin)"
ensure_root_dir "$(pth /etc/jcode)"
if [[ "$DRY_RUN" != true ]]; then
  chmod 750 -- "$(pth /etc/jcode)"
  if [[ "$LIVE" == true ]]; then chown "root:$JGROUP" -- "$(pth /etc/jcode)"; fi
  printf 'JCODE_SSM_REGION=%s\nJCODE_SSM_PREFIX=%s\nJCODE_TS_HOSTNAME=%s\nJCODE_USER=%s\n' \
    "$SSM_REGION" "$SSM_PREFIX" "$TS_HOSTNAME" "$JUSER" > "$STAGE/bootstrap.env"
fi
put_file "${STAGE:-/nonexistent}/bootstrap.env" "$(pth /etc/jcode/bootstrap.env)" 644 root
put_file "$TEMPLATES/jcode-load-env" "$(pth /usr/local/sbin/jcode-load-env)" 755 root
put_file "$TEMPLATES/jcode-env.service" "$(pth /etc/systemd/system/jcode-env.service)" 644 root
put_rendered "$TEMPLATES/jcode-server.service.tmpl" "$(pth /etc/systemd/system/jcode-server.service)" 644 root
ensure_root_dir "$(pth /etc/systemd/system/jcode-server.service.d)"
put_file "$TEMPLATES/jcode-server.service.d/restart-fast.conf" \
  "$(pth /etc/systemd/system/jcode-server.service.d/restart-fast.conf)" 644 root
put_file "$TEMPLATES/jcode-server.service.d/memory-low.conf" \
  "$(pth /etc/systemd/system/jcode-server.service.d/memory-low.conf)" 644 root
put_rendered "$TEMPLATES/jcode-update.service.tmpl" "$(pth /etc/systemd/system/jcode-update.service)" 644 root
put_file "$TEMPLATES/jcode-update.timer" "$(pth /etc/systemd/system/jcode-update.timer)" 644 root
put_rendered "$TEMPLATES/jcode-api-beta.service.tmpl" "$(pth /etc/systemd/system/jcode-api-beta.service)" 644 root
put_rendered "$TEMPLATES/jcode-cloud.service.tmpl" "$(pth /etc/systemd/system/jcode-cloud.service)" 644 root
# The graph-refresh units belong to the repo. Only the user, home and checkout paths are adjusted.
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] would install repo units jcode-graph-refresh.{service,timer} with user $JUSER"
else
  sed -e "s|/home/ubuntu/jcode-ui-v2|$REPO|g" -e "s|^User=ubuntu\$|User=$JUSER|" \
    -e "s|/home/ubuntu|$HOME_REAL|g" \
    "$REPO/scripts/systemd/jcode-graph-refresh.service" > "$STAGE/jcode-graph-refresh.service"
  cp -- "$REPO/scripts/systemd/jcode-graph-refresh.timer" "$STAGE/jcode-graph-refresh.timer"
fi
put_file "${STAGE:-/nonexistent}/jcode-graph-refresh.service" "$(pth /etc/systemd/system/jcode-graph-refresh.service)" 644 root
put_file "${STAGE:-/nonexistent}/jcode-graph-refresh.timer" "$(pth /etc/systemd/system/jcode-graph-refresh.timer)" 644 root
ensure_root_dir "$(pth /etc/profile.d)"
put_file "$TEMPLATES/profile-jcode.sh" "$(pth /etc/profile.d/jcode.sh)" 644 root

# ---------------------------------------------------------------------------------------------
step "4. turn-end hooks and handoff-discord in /usr/local/bin (symlinks to the repo copies; existing files are never overwritten)"
ensure_root_dir "$(pth /usr/local/bin)"
link_hook "$REPO/scripts/jcode-turn-end-all.sh" "$(pth /usr/local/bin/jcode-turn-end-all.sh)"
link_hook "$REPO/scripts/jcode-turn-end-handoff.sh" "$(pth /usr/local/bin/jcode-turn-end-handoff.sh)"
link_hook "$REPO/scripts/handoff-discord" "$(pth /usr/local/bin/handoff-discord)"

# ---------------------------------------------------------------------------------------------
step "5. ~/.jcode/config.toml (loopback gateway enforced by setup-jcode.sh)"
CFG="$HOME_P/.jcode/config.toml"
ensure_user_dir "$HOME_P/.jcode" 700
push_on=false
if [[ -n "${JCODE_APNS_KEY_PATH:-}" && -n "${JCODE_APNS_KEY_ID:-}" \
  && -n "${JCODE_APNS_TEAM_ID:-}" && -n "${JCODE_APNS_TOPIC:-}" ]]; then
  push_on=true
fi
if [[ -e "$CFG" && "$FORCE_CONFIG" != true ]]; then
  notice "$(rel "$CFG") exists; left unchanged (pass --force-config to replace it)"
elif [[ "$DRY_RUN" == true ]]; then
  if [[ -e "$CFG" ]]; then log "[dry-run] would back up $(rel "$CFG") and replace it"; fi
  log "[dry-run] would render config.toml (push table: $push_on) to $(rel "$CFG") (mode 600)"
else
  if [[ -e "$CFG" ]]; then
    bak="$CFG.bak-$(date +%Y%m%d%H%M%S)"
    cp -p -- "$CFG" "$bak"
    log "backed up existing config to $(rel "$bak")"
  fi
  if [[ "$LIVE" == true ]]; then
    discord_token="$(aws ssm get-parameter --region "$SSM_REGION" --name "$SSM_PREFIX/discord_bot_token" \
      --with-decryption --query 'Parameter.Value' --output text)"
    [[ -n "$discord_token" && "$discord_token" != None ]] || die "SSM $SSM_PREFIX/discord_bot_token is empty"
  else
    discord_token="$DUMMY_SECRET"
  fi
  export RV_DISCORD_BOT_TOKEN="$discord_token" RV_DISCORD_CHANNEL_ID="$DISCORD_CHANNEL_ID"
  python3 -I -c "$RENDER_PY" "$TEMPLATES/config.toml.tmpl" "$STAGE/config.toml"
  if [[ "$push_on" == true ]]; then
    export RV_APNS_KEY_PATH="$JCODE_APNS_KEY_PATH" RV_APNS_KEY_ID="$JCODE_APNS_KEY_ID" \
      RV_APNS_TEAM_ID="$JCODE_APNS_TEAM_ID" RV_APNS_TOPIC="$JCODE_APNS_TOPIC"
    python3 -I -c "$RENDER_PY" "$TEMPLATES/config-push.toml.tmpl" "$STAGE/config-push.toml"
    cat "$STAGE/config-push.toml" >> "$STAGE/config.toml"
    log "push table included (APNs key id from JCODE_APNS_KEY_ID)"
  else
    log "push table skipped (set JCODE_APNS_KEY_PATH, _KEY_ID, _TEAM_ID and _TOPIC to include it)"
  fi
  unset RV_DISCORD_BOT_TOKEN RV_DISCORD_CHANNEL_ID RV_APNS_KEY_PATH RV_APNS_KEY_ID RV_APNS_TEAM_ID RV_APNS_TOPIC
  unset discord_token
  put_file "$STAGE/config.toml" "$CFG" 600 user
fi

# MCP config and the Z.AI launcher. Existing files are kept unless --force-config is given.
ensure_user_dir "$HOME_P/.jcode/bin" 755
seed "$HOME_P/.jcode/mcp.json" put_file "$TEMPLATES/mcp.json" "$HOME_P/.jcode/mcp.json" 600 user
seed "$HOME_P/.jcode/mcp-optional.json" put_rendered "$TEMPLATES/mcp-optional.json.tmpl" \
  "$HOME_P/.jcode/mcp-optional.json" 600 user
seed "$HOME_P/.jcode/bin/zai-env.sh" put_file "$TEMPLATES/zai-env.sh" \
  "$HOME_P/.jcode/bin/zai-env.sh" 755 user

if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] would run scripts/setup-jcode.sh --config $(rel "$CFG")"
elif [[ "$LIVE" == true ]]; then
  runuser -u "$JUSER" -- env HOME="$HOME_REAL" "$REPO/scripts/setup-jcode.sh" --config "$CFG"
else
  "$REPO/scripts/setup-jcode.sh" --config "$CFG"
fi

# ---------------------------------------------------------------------------------------------
step "6. CLIProxyAPI config and brain backup (user units; the binary is installed in step 2b)"
CLI_DIR="$HOME_P/.local/share/cliproxyapi-antigravity"
CLI_CFG="$CLI_DIR/config.yaml"
ENV_FILE="$HOME_P/.config/jcode/provider-antigravity.env"
ensure_user_dir "$CLI_DIR" 700
ensure_user_dir "$CLI_DIR/auth" 700
ensure_user_dir "$HOME_P/.config/jcode" 700
ensure_user_dir "$HOME_P/.config/systemd" 755
ensure_user_dir "$HOME_P/.config/systemd/user" 755

if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] would reuse or generate the CLIProxyAPI api-key and write $(rel "$CLI_CFG") (mode 600)"
  log "[dry-run] would write JCODE_PROVIDER_ANTIGRAVITY_API_KEY to $(rel "$ENV_FILE") (mode 600)"
else
  # Key precedence: existing CLIProxyAPI config, then existing jcode env file, then a new random key.
  api_key=""
  if [[ -f "$CLI_CFG" ]]; then
    api_key="$(python3 -I -c "$YAML_KEY_PY" "$CLI_CFG" || true)"
  fi
  if [[ -z "$api_key" && -f "$ENV_FILE" ]]; then
    api_key="$(sed -n 's/^JCODE_PROVIDER_ANTIGRAVITY_API_KEY=//p' "$ENV_FILE" | head -n 1)"
  fi
  if [[ -z "$api_key" ]]; then
    if [[ -n "$PREFIX" ]]; then api_key="$DUMMY_SECRET"; else api_key="$(openssl rand -hex 32)"; fi
  fi

  if [[ -f "$CLI_CFG" ]]; then
    log "CLIProxyAPI config exists; left unchanged ($(rel "$CLI_CFG"))"
  else
    if [[ -n "$PREFIX" ]]; then mgmt_secret="$DUMMY_SECRET"; else mgmt_secret="$(openssl rand -hex 32)"; fi
    export RV_CLIPROXY_API_KEY="$api_key" RV_CLIPROXY_MGMT_SECRET="$mgmt_secret"
    put_rendered "$TEMPLATES/cliproxyapi-config.yaml.tmpl" "$CLI_CFG" 600 user
    unset RV_CLIPROXY_API_KEY RV_CLIPROXY_MGMT_SECRET
    unset mgmt_secret
  fi

  if [[ -f "$ENV_FILE" ]]; then
    existing_key="$(sed -n 's/^JCODE_PROVIDER_ANTIGRAVITY_API_KEY=//p' "$ENV_FILE" | head -n 1)"
    if [[ "$existing_key" == "$api_key" ]]; then
      log "unchanged $(rel "$ENV_FILE")"
    else
      notice "$(rel "$ENV_FILE") holds a different key from the CLIProxyAPI config; left unchanged"
    fi
    unset existing_key
  else
    printf 'JCODE_PROVIDER_ANTIGRAVITY_API_KEY=%s\n' "$api_key" > "$STAGE/provider-antigravity.env"
    put_file "$STAGE/provider-antigravity.env" "$ENV_FILE" 600 user
  fi
  unset api_key
fi
put_file "$TEMPLATES/cliproxyapi-antigravity.service" \
  "$HOME_P/.config/systemd/user/cliproxyapi-antigravity.service" 644 user
# Brain backup: nightly commit and push of ~/brain. The timer is enabled in step 7 once the repo is cloned.
ensure_user_dir "$HOME_P/.local/bin" 755
put_file "$TEMPLATES/brain-backup" "$HOME_P/.local/bin/brain-backup" 755 user
put_rendered "$TEMPLATES/brain-backup.service.tmpl" "$HOME_P/.config/systemd/user/brain-backup.service" 644 user
put_file "$TEMPLATES/brain-backup.timer" "$HOME_P/.config/systemd/user/brain-backup.timer" 644 user

# ---------------------------------------------------------------------------------------------
step "7. Enable services"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] would run: systemctl daemon-reload"
  log "[dry-run] would run: systemctl enable jcode-env.service jcode-server.service jcode-update.timer jcode-graph-refresh.timer jcode-api-beta.service jcode-cloud.service"
  log "[dry-run] would run: systemctl --machine=$JUSER@ --user enable brain-backup.timer (only if $(rel "$HOME_P/brain/.git") exists)"
  log "[dry-run] would run: loginctl enable-linger $JUSER"
  log "[dry-run] would run: systemctl --machine=$JUSER@ --user enable cliproxyapi-antigravity.service"
elif [[ "$LIVE" != true ]]; then
  log "skipped (prefix mode runs no system commands)"
else
  systemctl daemon-reload
  systemctl enable jcode-env.service jcode-server.service jcode-update.timer jcode-graph-refresh.timer \
    jcode-api-beta.service jcode-cloud.service
  loginctl enable-linger "$JUSER"
  systemctl --machine="$JUSER@" --user enable cliproxyapi-antigravity.service
  if [[ -d "$HOME_REAL/brain/.git" ]]; then
    systemctl --machine="$JUSER@" --user enable brain-backup.timer
    log "enabled brain-backup.timer for $JUSER"
  else
    notice "$HOME_REAL/brain/.git not found: clone the brain repo first, then run: systemctl --machine=$JUSER@ --user enable brain-backup.timer"
  fi
  log "enabled units and linger for $JUSER (services are not started)"
fi

# ---------------------------------------------------------------------------------------------
step "8. Manual next steps"
cat <<EOF
   1. jcode login as $JUSER: Claude (jcode login) and OpenAI (jcode login). Do not copy the old box's auth files.
   2. Antigravity login as $JUSER: cliproxyapi-antigravity --config $CLI_CFG --antigravity-login
      so auth/ is populated. Then start the unit with systemctl --machine=$JUSER@ --user start
      cliproxyapi-antigravity.service.
   3. Put the Tailscale auth key and the DeepSeek and Z.AI keys in SSM under $SSM_PREFIX/ (see jcode-load-env),
      then start jcode-env.service. It writes /etc/jcode/env and the provider env files.
   4. Deploy jcode-ui-v2: $REPO/scripts/deploy.sh (this builds on the box).
   5. Create the web user: $REPO/api/.venv/bin/python -m api.admin create-user <name> (run from $REPO/api).
   6. APNs: copy the .p8 key to $HOME_REAL/.jcode/ (mode 600) if the push table is used.
   7. Start: systemctl start jcode-env.service jcode-server.service, then run
      $REPO/scripts/setup-jcode.sh --check. The Discord hook needs the API on port 8081.
   8. Clone the brain repo to $HOME_REAL/brain (private GitHub repo sathursanp/brain). The nightly
      brain-backup timer needs this clone; it is enabled only when $HOME_REAL/brain/.git exists.
   9. Run $REPO/scripts/deploy.sh once before starting jcode-api-beta.service and jcode-cloud.service.
  10. Optional TLS front door: adapt $REPO/scripts/Caddyfile.example and install it with Caddy.
  11. Host-specific MCP servers are NOT installed here. Add windows-mcp (needs its own URL and bearer token) and
      unity (needs the local unity-mcp-bridge binary) to $HOME_REAL/.jcode/mcp-optional.json by hand.
  Steps 2b and 2c installed uv, graphify, Chromium, the CLIProxyAPI binary and the skills unless --skip-install was given.
  The Z.AI MCP servers need the header files that jcode-env writes (item 3).
EOF
if [[ "$DRY_RUN" == true ]]; then
  printf '\nDry run complete. Nothing was written.\n'
else
  printf '\nBootstrap complete.\n'
fi
