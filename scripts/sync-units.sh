#!/usr/bin/env bash
# Keeps the installed jcode-api-beta and jcode-cloud units in line with the repo templates in
# scripts/jcode-server/. Each template is rendered with the same @NAME@ placeholders that
# bootstrap-jcode.sh uses, then compared with the installed file. deploy.sh runs this before
# the backend restart. It never restarts services.
#
# Usage: scripts/sync-units.sh [--check] [--target-dir DIR] [--user NAME] [--repo PATH]
#
# Defaults: user = owner of the repo checkout, home from getent passwd, repo = the checkout
# this script lives in, target dir = /etc/systemd/system.
# --check exits 0 when every unit matches and 1 when any differs (diffs are printed, nothing
# is written). Otherwise a differing or missing unit is backed up (<unit>.bak-YYYYmmddHHMMSS)
# and replaced. sudo -n is used only when the target dir is not writable by the current user.
# With a target dir other than /etc/systemd/system, systemctl is never called.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd -- "$SCRIPT_DIR/.." && pwd)"
TARGET_DIR="/etc/systemd/system"
JUSER=""
check_only=false
UNITS=(jcode-api-beta.service jcode-cloud.service)

usage() {
  printf 'Usage: %s [--check] [--target-dir DIR] [--user NAME] [--repo PATH]\n' "$0" >&2
}

while (($#)); do
  case "$1" in
    --check) check_only=true ;;
    --target-dir)
      if (($# < 2)); then usage; exit 2; fi
      TARGET_DIR="${2%/}"
      shift
      ;;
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
    -h|--help) usage; exit 0 ;;
    *) usage; exit 2 ;;
  esac
  shift
done

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

TEMPLATES="$REPO/scripts/jcode-server"
[[ -d "$TEMPLATES" ]] || die "missing templates directory: $TEMPLATES"
[[ -d "$TARGET_DIR" ]] || die "target dir does not exist: $TARGET_DIR"
if [[ -z "$JUSER" ]]; then JUSER="$(stat -c %U -- "$REPO")"; fi
HOME_REAL="$(getent passwd -- "$JUSER" | cut -d: -f6)"
[[ -n "$HOME_REAL" ]] || die "user $JUSER does not exist"

# Values the templates read (RV_<NAME> -> @NAME@). Same helper as bootstrap-jcode.sh.
export RV_USER="$JUSER" RV_HOME="$HOME_REAL" RV_REPO="$REPO"

# Python helper, run with `python3 -I -c`. Fills @NAME@ from RV_NAME and escapes for a
# double-quoted systemd value. Fails if a placeholder has no value.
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

STAGE="$(mktemp -d)"
trap 'rm -rf -- "$STAGE"' EXIT

# Writes with sudo -n only when the target dir is not writable by this user.
PRIV=()
if [[ ! -w "$TARGET_DIR" ]]; then PRIV=(sudo -n); fi

differs=false
installed=false
for unit in "${UNITS[@]}"; do
  tmpl="$TEMPLATES/$unit.tmpl"
  [[ -f "$tmpl" ]] || die "missing template: $tmpl"
  rendered="$STAGE/$unit"
  python3 -I -c "$RENDER_PY" "$tmpl" "$rendered"

  dest="$TARGET_DIR/$unit"
  if [[ -f "$dest" ]] && cmp -s -- "$rendered" "$dest"; then
    printf 'unchanged %s\n' "$unit"
    continue
  fi

  if [[ -f "$dest" ]]; then
    old="$dest"
  else
    printf 'missing %s\n' "$unit"
    old=/dev/null
  fi
  diff -u --label "installed/$unit" --label "rendered/$unit" -- "$old" "$rendered" || true

  if [[ "$check_only" == true ]]; then
    printf 'differs %s\n' "$unit"
    differs=true
    continue
  fi

  if [[ -f "$dest" ]]; then
    bak="$dest.bak-$(date +%Y%m%d%H%M%S)"
    "${PRIV[@]}" cp -p -- "$dest" "$bak"
    printf 'backed up %s\n' "$bak"
  fi
  "${PRIV[@]}" install -m 644 -- "$rendered" "$dest"
  printf 'installed %s\n' "$unit"
  installed=true
done

if [[ "$check_only" == true ]]; then
  if [[ "$differs" == true ]]; then
    printf 'Units differ from the repo templates (run scripts/sync-units.sh to install).\n' >&2
    exit 1
  fi
  printf 'Units match the repo templates.\n'
  exit 0
fi

if [[ "$installed" == true && "$TARGET_DIR" == /etc/systemd/system ]]; then
  sudo -n systemctl daemon-reload
  printf 'Reloaded systemd units (services were not restarted).\n'
fi
