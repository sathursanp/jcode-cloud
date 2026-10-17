"""Users, per-device credentials and login rate limiting for the jcode API.

Only sha256 hashes of tokens are stored. Passwords use hashlib.scrypt.
Every function opens its own SQLite connection, so calls are thread-safe.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import secrets
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Iterator
from urllib.parse import urlsplit

try:
    from . import config
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import config


COOKIE_NAME = "jcode_session"
COOKIE_MAX_AGE_SECS = 30 * 24 * 3600
CREDENTIAL_KINDS = ("web", "device")

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1

RATE_LIMIT_FAILURES = 5
RATE_LIMIT_WINDOW_SECS = 15 * 60
LAST_USED_UPDATE_SECS = 60

LOOPBACK_HOSTS = {"127.0.0.1", "::1"}
BUILTIN_HOSTNAMES = {"127.0.0.1", "localhost", "::1", "jcode-cloud", "testserver"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('web', 'device')),
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


@dataclass(frozen=True)
class Principal:
    user_id: int
    username: str
    credential_id: int
    kind: str


def _db_path() -> str:
    return config.settings.auth_db


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open the auth database, create the schema, and commit on success."""
    path = _db_path()
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        with conn:
            yield conn
    finally:
        conn.close()


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, hash_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(hash_hex)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), hash_hex)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    # Verified against unknown usernames so failed logins take the same time.
    return hash_password("unused-password-for-timing")


# ---------------------------------------------------------------- users


def create_user(username: str, password: str) -> int:
    name = username.strip()
    if not name or not password:
        raise ValueError("username and password are required")
    with connect() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (name,)).fetchone():
            raise ValueError(f"user already exists: {name}")
        cursor = conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (name, hash_password(password), _iso(_now())),
        )
        return int(cursor.lastrowid)


def set_password(username: str, password: str) -> bool:
    if not password:
        raise ValueError("password is required")
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (hash_password(password), username.strip()),
        )
        return cursor.rowcount > 0


# ---------------------------------------------------------------- credentials


def login(username: str, password: str, kind: str, name: str) -> str | None:
    """Return a new raw token for valid credentials, otherwise None."""
    if kind not in CREDENTIAL_KINDS:
        raise ValueError(f"unknown credential kind: {kind}")
    with connect() as conn:
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE username = ?", (username.strip(),)
        ).fetchone()
        stored = row["password_hash"] if row is not None else _dummy_hash()
        password_ok = verify_password(password, stored)
        if row is None or not password_ok:
            return None
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO credentials (user_id, kind, name, token_hash, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (int(row["id"]), kind, name.strip() or kind, sha256_hex(token), _iso(_now())),
        )
        return token


def authenticate_token(token: str) -> Principal | None:
    if not token:
        return None
    now = _now()
    with connect() as conn:
        row = conn.execute(
            """
            SELECT c.id, c.user_id, c.kind, c.last_used_at, u.username
            FROM credentials c JOIN users u ON u.id = c.user_id
            WHERE c.token_hash = ? AND c.revoked_at IS NULL
            """,
            (sha256_hex(token),),
        ).fetchone()
        if row is None:
            return None
        last_used = row["last_used_at"]
        if last_used is None or now - _parse_iso(last_used) >= timedelta(
            seconds=LAST_USED_UPDATE_SECS
        ):
            conn.execute(
                "UPDATE credentials SET last_used_at = ? WHERE id = ?",
                (_iso(now), int(row["id"])),
            )
        return Principal(
            user_id=int(row["user_id"]),
            username=str(row["username"]),
            credential_id=int(row["id"]),
            kind=str(row["kind"]),
        )


def authenticate_request(
    headers: Mapping,
    cookies: Mapping,
    query: Mapping | None = None,
) -> Principal | None:
    """Authenticate by Bearer header, then session cookie, then ?access_token= (if query given).

    A present but invalid Authorization header is final and does not fall through to the cookie.
    """
    authorization = headers.get("authorization")
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() != "bearer":
            return None
        return authenticate_token(value.strip())
    cookie_token = cookies.get(COOKIE_NAME)
    if cookie_token:
        principal = authenticate_token(cookie_token)
        if principal is not None:
            return principal
    if query is not None:
        query_token = query.get("access_token")
        if query_token:
            return authenticate_token(query_token)
    return None


def revoke(credential_id: int, user_id: int | None = None) -> bool:
    """Revoke one credential. With user_id, only that user's credential is affected."""
    with connect() as conn:
        if user_id is None:
            cursor = conn.execute(
                "UPDATE credentials SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (_iso(_now()), int(credential_id)),
            )
        else:
            cursor = conn.execute(
                "UPDATE credentials SET revoked_at = ? "
                "WHERE id = ? AND user_id = ? AND revoked_at IS NULL",
                (_iso(_now()), int(credential_id), int(user_id)),
            )
        return cursor.rowcount > 0


def logout(token: str) -> bool:
    """Revoke the credential that owns this raw token."""
    if not token:
        return False
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE credentials SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
            (_iso(_now()), sha256_hex(token)),
        )
        return cursor.rowcount > 0


def list_credentials(user_id: int | None = None) -> list[dict]:
    """Active (non-revoked) credentials, newest first."""
    sql = """
        SELECT c.id, c.user_id, u.username, c.name, c.kind, c.created_at, c.last_used_at
        FROM credentials c JOIN users u ON u.id = c.user_id
        WHERE c.revoked_at IS NULL
    """
    params: tuple = ()
    if user_id is not None:
        sql += " AND c.user_id = ?"
        params = (int(user_id),)
    sql += " ORDER BY c.id DESC"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        {
            "id": int(row["id"]),
            "user_id": int(row["user_id"]),
            "username": row["username"],
            "name": row["name"],
            "kind": row["kind"],
            "created_at": row["created_at"],
            "last_used_at": row["last_used_at"],
        }
        for row in rows
    ]


# ---------------------------------------------------------------- rate limiting

_failures: dict[tuple[str, str], deque[float]] = {}
_failures_lock = threading.Lock()


def _rate_key(client_ip: str, username: str) -> tuple[str, str]:
    return (client_ip or "unknown", username.strip().lower())


def login_rate_limited(client_ip: str, username: str) -> bool:
    key = _rate_key(client_ip, username)
    cutoff = time.monotonic() - RATE_LIMIT_WINDOW_SECS
    with _failures_lock:
        attempts = _failures.get(key)
        if attempts is None:
            return False
        while attempts and attempts[0] < cutoff:
            attempts.popleft()
        if not attempts:
            _failures.pop(key, None)
            return False
        return len(attempts) >= RATE_LIMIT_FAILURES


def record_login_failure(client_ip: str, username: str) -> None:
    key = _rate_key(client_ip, username)
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECS
    with _failures_lock:
        attempts = _failures.setdefault(key, deque())
        while attempts and attempts[0] < cutoff:
            attempts.popleft()
        attempts.append(now)


def client_ip(request) -> str:
    """Peer address used for rate limiting.

    Requests from loopback come through Caddy on this host, which appends the address it
    saw as the last X-Forwarded-For entry. Earlier entries are client-supplied and ignored.
    """
    host = request.client.host if request.client else ""
    forwarded = request.headers.get("x-forwarded-for")
    if host in LOOPBACK_HOSTS and forwarded:
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    return host or "unknown"


def clear_login_failures(client_ip: str, username: str) -> None:
    with _failures_lock:
        _failures.pop(_rate_key(client_ip, username), None)


def _reset_rate_limits() -> None:
    with _failures_lock:
        _failures.clear()


# ---------------------------------------------------------------- host and origin allowlists


def is_allowed_hostname(hostname: str | None) -> bool:
    if not hostname:
        return False
    name = hostname.strip().strip("[]").rstrip(".").lower()
    if name in BUILTIN_HOSTNAMES or name in config.settings.allowed_hosts:
        return True
    if name.endswith(".ts.net") and name[:-7]:
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    return address.version == 4 and (
        address in ipaddress.ip_network("100.64.0.0/10")
        or address in ipaddress.ip_network("127.0.0.0/8")
    )


def host_header_hostname(host: str) -> str:
    value = host.strip()
    if value.startswith("["):
        closing = value.find("]")
        if closing >= 0:
            return value[1:closing]
    if value.count(":") == 1:
        return value.rsplit(":", 1)[0]
    return value


def request_host_allowed(headers: Mapping) -> bool:
    """Check Host and X-Forwarded-Host (every entry) against the allowlist."""
    host = headers.get("host")
    if host is not None and not is_allowed_hostname(host_header_hostname(host)):
        return False
    forwarded_host = headers.get("x-forwarded-host")
    if forwarded_host is not None and not all(
        is_allowed_hostname(host_header_hostname(entry)) for entry in forwarded_host.split(",")
    ):
        return False
    return True


def _origin_of(url: str) -> tuple[str, str | None]:
    """Return (scheme://netloc, hostname) for an Origin or Referer value; raises ValueError."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower(), parts.hostname


def allowed_origin(url: str) -> bool:
    try:
        origin, hostname = _origin_of(url)
    except ValueError:
        return False
    for entry in config.settings.public_origins:
        if "://" in entry:
            if origin == entry.rstrip("/"):
                return True
        elif hostname is not None and hostname.lower() == entry:
            return True
    return is_allowed_hostname(hostname)

