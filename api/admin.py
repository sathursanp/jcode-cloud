"""Admin CLI for the jcode API auth store.

Run from the repository root:
    python -m api.admin create-user USER [--password-stdin]
    python -m api.admin set-password USER [--password-stdin]
    python -m api.admin set-caps [--daily N|none] [--monthly N|none]
    python -m api.admin list-devices
    python -m api.admin revoke ID
    python -m api.admin usage
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from collections.abc import Sequence

try:
    from . import accounting, auth
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import accounting
    import auth


MIN_PASSWORD_LENGTH = 8


def _read_password(args: argparse.Namespace) -> str:
    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Repeat password: "):
            raise ValueError("passwords do not match")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    return password


def _parse_cap(value: str | None) -> int | None | str:
    """Return the cap, None for 'none', or the untouched sentinel string when omitted."""
    if value is None:
        return "unchanged"
    if value.strip().lower() == "none":
        return None
    try:
        number = int(value)
    except ValueError as exc:
        raise ValueError(f"cap must be a whole number or 'none': {value}") from exc
    if number < 0:
        raise ValueError("cap must not be negative")
    return number


def _cmd_create_user(args: argparse.Namespace) -> int:
    password = _read_password(args)
    user_id = auth.create_user(args.username, password)
    print(f"created user {args.username.strip()} (id {user_id})")
    return 0


def _cmd_set_password(args: argparse.Namespace) -> int:
    password = _read_password(args)
    if not auth.set_password(args.username, password):
        print(f"no such user: {args.username.strip()}", file=sys.stderr)
        return 1
    print(f"password updated for {args.username.strip()}")
    return 0


def _cmd_set_caps(args: argparse.Namespace) -> int:
    current = accounting.get_caps()
    daily = _parse_cap(args.daily)
    monthly = _parse_cap(args.monthly)
    new_daily = current["daily_tokens"] if daily == "unchanged" else daily
    new_monthly = current["monthly_tokens"] if monthly == "unchanged" else monthly
    accounting.set_caps(new_daily, new_monthly)
    print(json.dumps(accounting.get_caps(), indent=2))
    return 0


def _cmd_list_devices(_args: argparse.Namespace) -> int:
    for item in auth.list_credentials():
        print(
            "\t".join(
                [
                    str(item["id"]),
                    item["username"],
                    item["kind"],
                    item["name"],
                    item["created_at"],
                    item["last_used_at"] or "-",
                ]
            )
        )
    return 0


def _cmd_revoke(args: argparse.Namespace) -> int:
    if not auth.revoke(args.id):
        print(f"no active credential with id {args.id}", file=sys.stderr)
        return 1
    print(f"revoked credential {args.id}")
    return 0


def _cmd_usage(_args: argparse.Namespace) -> int:
    print(
        json.dumps(
            {"usage": accounting.usage_summary(), "caps": accounting.get_caps()},
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m api.admin", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-user", help="create the login user")
    create.add_argument("username")
    create.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    create.set_defaults(func=_cmd_create_user)

    password = commands.add_parser("set-password", help="change a user's password")
    password.add_argument("username")
    password.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    password.set_defaults(func=_cmd_set_password)

    caps = commands.add_parser("set-caps", help="set daily and monthly token caps")
    caps.add_argument("--daily", help="tokens per UTC day, or 'none' for unlimited")
    caps.add_argument("--monthly", help="tokens per UTC month, or 'none' for unlimited")
    caps.set_defaults(func=_cmd_set_caps)

    devices = commands.add_parser("list-devices", help="list active credentials")
    devices.set_defaults(func=_cmd_list_devices)

    revoke = commands.add_parser("revoke", help="revoke a credential by id")
    revoke.add_argument("id", type=int)
    revoke.set_defaults(func=_cmd_revoke)

    usage = commands.add_parser("usage", help="show token usage and caps")
    usage.set_defaults(func=_cmd_usage)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, EOFError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
