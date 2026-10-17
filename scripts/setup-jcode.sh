#!/usr/bin/env bash
# Configure the jcode agent server for the jcode-cloud deployment: the gateway must
# listen on loopback only (gateway.bind_addr = "127.0.0.1", port N, enabled = true).
# Only the [gateway] table is edited; every other line of the config is left untouched.
#
# Modes:
#   (default)  apply the setting. Already-correct config is reported and left alone.
#              Otherwise: back up the config, write a temp file in the same directory,
#              validate it with tomllib, swap it in atomically, and re-validate.
#   --check    read-only. Exit 0 only if the config matches AND the listener (if any)
#              is 127.0.0.1 only; exit 1 otherwise.
#   --restart  after applying, restart jcode-server.service (this stops agent turns in
#              progress), wait for /health, and confirm the listener is loopback only.
#              Skips the restart when nothing changed and the listener is already fine.
set -euo pipefail

PORT=7643
CONFIG="${JCODE_CONFIG:-$HOME/.jcode/config.toml}"
check_only=false
restart=false
CHANGED=false
BACKUP=""
CFG_STATE=""

# Python helper, run with `python3 -I -c`. Subcommands:
#   status PATH PORT      exit 0 if gateway matches, 1 if not, 3 if unreadable
#   validate PATH PORT    exit 0 if gateway matches, 1 otherwise (message on stderr)
#   edit PATH PORT        print the edited config text to stdout
read -r -d '' PY <<'PYEOF' || true
import re
import sys
import tomllib

GATEWAY_HEADER = re.compile(r"^\s*\[gateway\]\s*(#.*)?$")
ANY_TABLE = re.compile(r"^\s*\[")
KEY_LINE = re.compile(r"^\s*[A-Za-z0-9_\-\"']+\s*=")
VALUE_RE = r"(\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^#\s]+)"


def desired(port):
    return [("enabled", "true"), ("port", str(port)), ("bind_addr", '"127.0.0.1"')]


def check_values(data, port):
    gw = data.get("gateway")
    if not isinstance(gw, dict):
        return False, "[gateway] table missing"
    desc = "bind_addr=%r port=%r enabled=%r" % (
        gw.get("bind_addr"), gw.get("port"), gw.get("enabled"))
    ok = (gw.get("bind_addr") == "127.0.0.1"
          and type(gw.get("port")) is int and gw.get("port") == port
          and gw.get("enabled") is True)
    return ok, desc


def load(path):
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def cmd_status(path, port):
    try:
        data = load(path)
    except (OSError, ValueError) as exc:
        print("cannot parse %s: %s" % (path, exc), file=sys.stderr)
        return 3
    ok, desc = check_values(data, port)
    print(desc)
    return 0 if ok else 1


def cmd_validate(path, port):
    try:
        data = load(path)
    except (OSError, ValueError) as exc:
        print("validation failed: %s" % exc, file=sys.stderr)
        return 1
    ok, desc = check_values(data, port)
    if not ok:
        print("validation failed: %s" % desc, file=sys.stderr)
        return 1
    return 0


def edit(text, port):
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    gw_idx = next((i for i, line in enumerate(lines)
                   if GATEWAY_HEADER.match(line.rstrip("\r\n"))), None)
    if gw_idx is None:
        out = text
        if out and not out.endswith("\n"):
            out += "\n"
        if out:
            out += "\n"
        return out + "[gateway]\n" + "".join("%s = %s\n" % kv for kv in desired(port))

    end = next((i for i in range(gw_idx + 1, len(lines)) if ANY_TABLE.match(lines[i])),
               len(lines))
    missing = []
    for key, val in desired(port):
        pat = re.compile(r"^(\s*" + key + r"\s*=\s*)" + VALUE_RE + r"(\s*(?:#.*)?)$")
        hit = None
        for i in range(gw_idx + 1, end):
            m = pat.match(lines[i].rstrip("\r\n"))
            if m:
                hit = (i, m)
                break
        if hit is None:
            missing.append((key, val))
            continue
        i, m = hit
        if m.group(2) != val:
            eol = lines[i][len(lines[i].rstrip("\r\n")):]
            lines[i] = m.group(1) + val + m.group(3) + eol

    if missing:
        last = gw_idx
        for i in range(gw_idx + 1, end):
            if KEY_LINE.match(lines[i]):
                last = i
        if not lines[last].endswith("\n"):
            lines[last] += "\n"
        lines[last + 1:last + 1] = ["%s = %s\n" % kv for kv in missing]
    return "".join(lines)


def main(argv):
    if len(argv) < 3:
        return 2
    cmd, path, port = argv[0], argv[1], int(argv[2])
    if cmd == "status":
        return cmd_status(path, port)
    if cmd == "validate":
        return cmd_validate(path, port)
    if cmd == "edit":
        with open(path, encoding="utf-8", newline="") as fh:
            text = fh.read()
        sys.stdout.buffer.write(edit(text, port).encode("utf-8"))
        return 0
    return 2


sys.exit(main(sys.argv[1:]))
PYEOF

usage() {
  printf 'Usage: %s [--check] [--restart] [--config PATH] [--port N]\n' "$0" >&2
}

while (($#)); do
  case "$1" in
    --check) check_only=true ;;
    --restart) restart=true ;;
    --config)
      if (($# < 2)); then usage; exit 2; fi
      CONFIG="$2"
      shift
      ;;
    --port)
      if (($# < 2)); then usage; exit 2; fi
      PORT="$2"
      shift
      ;;
    *) usage; exit 2 ;;
  esac
  shift
done

if [[ ! "$PORT" =~ ^[0-9]+$ ]] || ((10#$PORT < 1 || 10#$PORT > 65535)); then
  printf 'Invalid port: %s\n' "$PORT" >&2
  usage
  exit 2
fi
PORT=$((10#$PORT))

if [[ "$check_only" == true && "$restart" == true ]]; then
  printf -- '--check and --restart cannot be combined.\n' >&2
  usage
  exit 2
fi

if [[ ! -f "$CONFIG" ]]; then
  printf 'Config not found: %s\n' "$CONFIG" >&2
  exit 1
fi
if ! command -v ss >/dev/null 2>&1; then
  printf 'ss (iproute2) is required.\n' >&2
  exit 1
fi

# Sets CFG_STATE; returns 0 if the gateway matches, 1 if not, other codes on read errors.
config_state() {
  local rc=0
  CFG_STATE=$(python3 -I -c "$PY" status "$CONFIG" "$PORT" 2>&1) || rc=$?
  return "$rc"
}

# Prints the local addresses listening on PORT, one per line (empty if none).
listeners() {
  ss -ltnH "( sport = :$PORT )" | awk '{print $4}'
}

# Returns 0 if the given listener list is empty or contains only 127.0.0.1:PORT.
loopback_only() {
  local addrs="$1" addr
  while IFS= read -r addr; do
    [[ -z "$addr" ]] && continue
    [[ "$addr" == "127.0.0.1:$PORT" ]] || return 1
  done <<<"$addrs"
  return 0
}

apply_config() {
  local rc=0 dir base mode tmp stamp bak n restore
  config_state || rc=$?
  if ((rc == 0)); then
    printf 'Already configured (%s): %s is unchanged.\n' "127.0.0.1:$PORT" "$CONFIG"
    return 0
  elif ((rc != 1)); then
    printf 'Cannot read %s: %s\n' "$CONFIG" "$CFG_STATE" >&2
    exit 1
  fi
  printf 'Current gateway: %s\n' "$CFG_STATE"
  printf 'Setting gateway: bind_addr="127.0.0.1" port=%s enabled=true\n' "$PORT"

  dir=$(dirname -- "$CONFIG")
  base=$(basename -- "$CONFIG")
  mode=$(stat -c %a -- "$CONFIG")
  tmp=$(mktemp -- "$dir/.$base.tmp.XXXXXX")

  if ! python3 -I -c "$PY" edit "$CONFIG" "$PORT" >"$tmp"; then
    rm -f -- "$tmp"
    printf 'Failed to edit %s; original left unchanged.\n' "$CONFIG" >&2
    exit 1
  fi
  chmod "$mode" -- "$tmp"
  if ! python3 -I -c "$PY" validate "$tmp" "$PORT"; then
    rm -f -- "$tmp"
    printf 'New config failed validation; original left unchanged.\n' >&2
    exit 1
  fi

  stamp=$(date +%Y%m%d%H%M%S)
  bak="$CONFIG.bak-$stamp"
  n=1
  while [[ -e "$bak" ]]; do
    bak="$CONFIG.bak-$stamp.$n"
    n=$((n + 1))
  done
  cp -p -- "$CONFIG" "$bak"

  mv -f -- "$tmp" "$CONFIG"
  if ! python3 -I -c "$PY" validate "$CONFIG" "$PORT"; then
    restore=$(mktemp -- "$dir/.$base.restore.XXXXXX")
    cp -p -- "$bak" "$restore"
    mv -f -- "$restore" "$CONFIG"
    printf 'Validation of %s failed; restored the original from %s.\n' "$CONFIG" "$bak" >&2
    exit 1
  fi

  CHANGED=true
  BACKUP="$bak"
  printf 'Updated %s (backup: %s).\n' "$CONFIG" "$BACKUP"
}

run_check() {
  local rc=0 ok=true addrs
  config_state || rc=$?
  if ((rc == 0)); then
    printf 'Config OK: %s\n' "$CFG_STATE"
  elif ((rc == 1)); then
    printf 'Config MISMATCH: %s (want bind_addr="127.0.0.1" port=%s enabled=true)\n' "$CFG_STATE" "$PORT"
    ok=false
  else
    printf 'Cannot read %s: %s\n' "$CONFIG" "$CFG_STATE" >&2
    exit 1
  fi

  addrs=$(listeners)
  if [[ -z "$addrs" ]]; then
    printf 'Listener on port %s: none\n' "$PORT"
  else
    printf 'Listener on port %s: %s\n' "$PORT" "${addrs//$'\n'/ }"
  fi
  if ! loopback_only "$addrs"; then
    printf 'Listener is NOT loopback-only; restart jcode-server after applying the config.\n'
    ok=false
  fi

  if [[ "$ok" == true ]]; then
    printf 'CHECK PASSED: config matches and listener is loopback only.\n'
    exit 0
  fi
  printf 'CHECK FAILED.\n' >&2
  exit 1
}

restart_service() {
  local attempt healthy=false addrs
  printf 'Warning: restarting jcode-server.service stops agent turns in progress.\n' >&2
  if ! sudo -n systemctl restart jcode-server.service; then
    printf 'Restart failed: sudo -n systemctl restart jcode-server.service\n' >&2
    exit 1
  fi

  for attempt in {1..60}; do
    if curl -fsS -m 3 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
      printf 'Health check passed: http://127.0.0.1:%s/health\n' "$PORT"
      healthy=true
      break
    fi
    printf 'Waiting for health check (%d/60)...\n' "$attempt"
    sleep 1
  done
  if [[ "$healthy" != true ]]; then
    printf 'Health check did not pass within 60s: http://127.0.0.1:%s/health\n' "$PORT" >&2
    exit 1
  fi

  addrs=$(listeners)
  if ! grep -qx "127.0.0.1:$PORT" <<<"$addrs" || ! loopback_only "$addrs"; then
    printf 'Expected only 127.0.0.1:%s to be listening; found: %s\n' "$PORT" "${addrs//$'\n'/ }" >&2
    exit 1
  fi
  printf 'Listener verified: 127.0.0.1:%s only.\n' "$PORT"
}

if [[ "$check_only" == true ]]; then
  run_check
fi

apply_config

if [[ "$restart" != true ]]; then
  if [[ "$CHANGED" == true ]]; then
    printf 'jcode-server must be restarted for this to take effect: rerun with --restart, or run sudo systemctl restart jcode-server.service\n'
  fi
  exit 0
fi

if [[ "$CHANGED" != true ]] && loopback_only "$(listeners)"; then
  printf 'Nothing to restart: config unchanged and listener is loopback only (or absent).\n'
  exit 0
fi
restart_service
