"""Discord handoff for jcode sessions, run inside the jcode API process.

A handoff owns one public Discord thread per session.  Messages posted in that
thread are delivered to the session in-process through
``sessions.perform_session_action``.  Messages beginning with ``!`` and empty
messages are not delivered, so they can talk to the bot without reaching the
session.

The turn-end hook (``scripts/jcode-turn-end-handoff.sh``) posts replies through a
loopback-only compatibility listener (``/handoff/post`` on 127.0.0.1, default port
8090).  The Discord gateway runs on one daemon thread.  Everything is stdlib only.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import logging
import os
import re
import select
import socket
import ssl
import struct
import threading
import time
import tomllib
from collections.abc import Callable
from typing import Any
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

try:
    from . import config as _config
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import config as _config

try:
    from . import handoff_embeds as he
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import handoff_embeds as he

LOG = logging.getLogger("jcode.handoff")
GATEWAY_INTENTS = 37377
MESSAGE_LIMIT = 2000
MAX_HTTP_BODY = 4 * 1024 * 1024
THREAD_NAME_LIMIT = 100
THREAD_LOOKUP_TIMEOUT = 3.0
RELAY_ATTEMPTS = 3
LIVE_MAX_SECONDS = 3 * 3600
# jcode exports only this many characters of the reply as JCODE_HOOK_LAST_ASSISTANT_TEXT.
HOOK_TEXT_LIMIT = 4000
LIVE_REFRESH_SECONDS = 30.0
PRESENCE_MIN_SECONDS = 15.0
REPLY_MEMORY = 20
FAILURE_MEMORY = 20
SESSION_ID_PATTERN = re.compile(r"session_[A-Za-z0-9_-]+")
GATEWAY_RESUME_QUERY = "v=10&encoding=json"
# jcode's turn-end status, e.g. "✅ ok · claude-opus-5-5 · 43.847s". It can arrive on its own line or
# glued to the reply's first or last line, wrapped in Discord markup ("-# …", bold, italics, code
# spans, quotes), with an emoji variation selector, other middle dots, or minutes ("1m 3.2s").
_STATUS_HINT = re.compile(r"(?:✅|❌|⚠|⛔|❗)")
_MARKUP = r"[\s*_`~]*"
_DOT = r"[·•∙⋅|]"
_STATUS_LINE = re.compile(
    r"(?:^[\s>]*(?:-#\s*)?)?" + _MARKUP
    + r"(?:✅|❌|⚠|⛔|❗)\ufe0f?" + _MARKUP + r"(?P<status>[A-Za-z]+)" + _MARKUP
    + _DOT + r"[^\n]*?" + _DOT + _MARKUP
    + r"(?:(?P<minutes>\d+)\s*m\s*)?(?P<seconds>\d+(?:\.\d+)?)\s*s(?![A-Za-z0-9])" + _MARKUP
)


class HandoffError(RuntimeError):
    """A handoff failure that carries the HTTP status to report."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _float_or_none(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class DiscordError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        discord_message: str | None = None,
        timeout: bool = False,
        retry_after: float | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.discord_message = discord_message
        self.timeout = timeout
        self.retry_after = retry_after


def _sessions_module():
    # Imported lazily: sessions imports this module at load time.
    try:
        from . import sessions
    except ImportError:  # pragma: no cover - supports `cd api` local imports
        import sessions
    return sessions


def _goals_module():
    try:
        from . import goals
    except ImportError:  # pragma: no cover - supports `cd api` local imports
        import goals
    return goals


def _models_module():
    try:
        from . import models
    except ImportError:  # pragma: no cover - supports `cd api` local imports
        import models
    return models


def _usage_module():
    try:
        from . import usage
    except ImportError:  # pragma: no cover - supports `cd api` local imports
        import usage
    return usage


def _tokens_module():
    try:
        from . import tokens
    except ImportError:  # pragma: no cover - supports `cd api` local imports
        import tokens
    return tokens


def _validate_session_id(session_id) -> str:
    if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(session_id):
        raise HandoffError(400, "Invalid session id")
    return session_id


def _read_safety_config(path: str) -> dict:
    try:
        with open(path, "rb") as handle:
            config = tomllib.load(handle)
    except (OSError, ValueError):
        return {}
    safety = config.get("safety") if isinstance(config, dict) else None
    return safety if isinstance(safety, dict) else {}


def _live_interval(value: str | None) -> float:
    try:
        return max(1.0, float(value)) if value else 5.0
    except ValueError:
        return 5.0


def load_settings() -> dict:
    """Read handoff settings from env first, then [safety] in config.toml."""
    base = _config.load_settings()
    path = os.path.expanduser(os.environ.get("JCODE_HANDOFF_CONFIG", base.config_path))
    safety = _read_safety_config(path)
    token = (
        os.environ.get("JCODE_HANDOFF_DISCORD_TOKEN")
        or os.environ.get("DISCORD_BOT_TOKEN")
        or str(safety.get("discord_bot_token", "") or "")
    )
    channel = (
        os.environ.get("JCODE_HANDOFF_CHANNEL_ID")
        or os.environ.get("DISCORD_CHANNEL_ID")
        or str(safety.get("discord_channel_id", "") or "")
    )
    return {
        "enabled": base.handoff_enabled,
        "port": base.handoff_port,
        "token": token.strip(),
        "channel": channel.strip(),
        "state": base.handoff_state,
        "api": base.handoff_discord_api,
        "gateway": base.handoff_gateway_url,
        "start_timeout": base.handoff_start_timeout,
        "network_timeout": base.handoff_network_timeout,
        "no_gateway": base.handoff_no_gateway,
        "allowed_users": {part.strip() for part in os.environ.get("JCODE_HANDOFF_ALLOWED_USERS", "").split(",")} - {""},
        "web_url": os.environ.get("JCODE_HANDOFF_WEB_URL", "").strip(),
        "live_interval": _live_interval(os.environ.get("JCODE_HANDOFF_LIVE_INTERVAL")),
    }


class StateStore:
    """Atomic JSON state on disk.  The lock covers file I/O only."""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()

    def _read_unlocked(self) -> dict[str, dict]:
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                value = json.load(handle)
        except (OSError, ValueError, TypeError):
            return {}
        active = value.get("active") if isinstance(value, dict) else None
        if not isinstance(active, dict):
            return {}
        return {
            str(session_id): dict(record)
            for session_id, record in active.items()
            if isinstance(record, dict)
        }

    def _write_unlocked(self, active: dict[str, dict]) -> None:
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        tmp_path = self.path + ".tmp-%d-%d" % (os.getpid(), threading.get_ident())
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"version": 1, "active": active}, handle, separators=(",", ":"))
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def snapshot(self) -> dict[str, dict]:
        with self.lock:
            return self._read_unlocked()

    def get(self, session_id: str) -> dict | None:
        with self.lock:
            return self._read_unlocked().get(session_id)

    def put(self, session_id: str, record: dict) -> None:
        with self.lock:
            active = self._read_unlocked()
            active[session_id] = record
            self._write_unlocked(active)

    def remove(self, session_id: str) -> bool:
        with self.lock:
            active = self._read_unlocked()
            if session_id not in active:
                return False
            del active[session_id]
            self._write_unlocked(active)
            return True

    def update(self, session_id: str, fn: Callable[[dict], dict | None]) -> dict | None:
        """Apply ``fn`` to a copy of the record under the lock.  A None result means no change."""
        with self.lock:
            active = self._read_unlocked()
            record = active.get(session_id)
            if record is None:
                return None
            updated = fn(dict(record))
            if updated is None:
                return record
            active[session_id] = dict(updated)
            self._write_unlocked(active)
            return dict(updated)


class DiscordREST:
    def __init__(self, base_url: str, token: str, timeout: float):
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("JCODE_HANDOFF_DISCORD_API must be an HTTP(S) URL")
        self.scheme = parsed.scheme
        self.host = parsed.hostname
        self.port = parsed.port
        self.prefix = parsed.path.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _connection(self, timeout: float):
        if self.scheme == "https":
            return http.client.HTTPSConnection(
                self.host,
                self.port,
                timeout=timeout,
                context=ssl.create_default_context(),
            )
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def request(self, method: str, path: str, payload: dict | list | None = None, timeout: float | None = None) -> dict:
        if not self.token:
            raise DiscordError("Discord bot token is not configured")
        target = self.prefix + "/" + path.lstrip("/")
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": "Bot " + self.token,
            "Accept": "application/json",
            "User-Agent": "jcode-handoff/1.0",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection = self._connection(self.timeout if timeout is None else timeout)
        try:
            connection.request(method, target, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read(MAX_HTTP_BODY + 1)
        except TimeoutError as exc:
            raise DiscordError("Discord request timed out", timeout=True) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise DiscordError("Discord network request failed") from exc
        finally:
            connection.close()
        if not 200 <= response.status < 300:
            discord_message = None
            retry_after = None
            try:
                parsed = json.loads(raw.decode("utf-8")) if raw else {}
            except (UnicodeDecodeError, ValueError):
                parsed = {}
            if isinstance(parsed, dict):
                if parsed.get("message"):
                    discord_message = str(parsed["message"])
                if response.status == 429:
                    retry_after = _float_or_none(parsed.get("retry_after"))
            raise DiscordError(
                "Discord HTTP %d" % response.status,
                status=response.status,
                discord_message=discord_message,
                retry_after=retry_after,
            )
        if not raw:
            return {}
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise DiscordError("Discord returned invalid JSON") from exc
        return value if isinstance(value, dict) else {}

    def create_thread(self, channel_id: str, name: str, timeout: float | None = None) -> dict:
        return self.request(
            "POST",
            "/channels/%s/threads" % channel_id,
            {"name": name, "type": 11},
            timeout=timeout,
        )

    def get_channel(self, channel_id: str, timeout: float | None = None) -> dict:
        return self.request("GET", "/channels/%s" % channel_id, timeout=timeout)

    def get_guild(self, guild_id: str, timeout: float | None = None) -> dict:
        return self.request("GET", "/guilds/%s" % guild_id, timeout=timeout)

    def post_message(self, channel_id: str, payload: str | dict) -> dict:
        body = _scrub_status({"content": payload} if isinstance(payload, str) else payload)
        if not str(body.get("content") or "").strip() and not body.get("embeds") and not body.get("components"):
            return {}  # nothing left once the status is gone; Discord rejects empty messages
        return self.request("POST", "/channels/%s/messages" % channel_id, body)

    def edit_message(self, channel_id: str, message_id: str, payload: dict) -> dict:
        return self.request("PATCH", "/channels/%s/messages/%s" % (channel_id, message_id), _scrub_status(payload))

    def edit_channel(self, channel_id: str, payload: dict) -> dict:
        return self.request("PATCH", "/channels/%s" % channel_id, payload)

    def interaction_callback(self, interaction_id: str, token: str, payload: dict) -> dict:
        return self.request("POST", "/interactions/%s/%s/callback" % (interaction_id, token), _scrub_status(payload))

    def edit_original(self, application_id: str, token: str, payload: dict) -> dict:
        return self.request("PATCH", "/webhooks/%s/%s/messages/@original" % (application_id, token), _scrub_status(payload))

    def put_guild_commands(self, application_id: str, guild_id: str, commands: list) -> dict:
        return self.request("PUT", "/applications/%s/guilds/%s/commands" % (application_id, guild_id), commands)


def split_discord_text(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """Split on line boundaries where possible, hard-splitting long lines."""
    if not text:
        return []
    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        while line:
            room = limit - len(current)
            if len(line) <= room:
                current += line
                line = ""
            else:
                if current:
                    chunks.append(current)
                    current = ""
                    continue
                chunks.append(line[:limit])
                line = line[limit:]
    if current:
        chunks.append(current)
    return chunks


class WebSocketError(RuntimeError):
    pass


class WebSocketClient:
    """The small RFC 6455 subset needed by Discord's plain JSON gateway."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.send_lock = threading.Lock()

    @classmethod
    def connect(cls, url: str, timeout: float) -> "WebSocketClient":
        parsed = urlsplit(url)
        if parsed.scheme != "wss" or not parsed.hostname:
            raise WebSocketError("gateway URL must use wss")
        host = parsed.hostname
        port = parsed.port or 443
        raw = socket.create_connection((host, port), timeout=timeout)
        try:
            context = ssl.create_default_context()
            # Discord requires SNI.  Do not omit server_hostname here.
            sock = context.wrap_socket(raw, server_hostname="gateway.discord.gg")
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            request = (
                "GET %s HTTP/1.1\r\n"
                "Host: %s\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                "Sec-WebSocket-Key: %s\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                "User-Agent: jcode-handoff/1.0\r\n\r\n"
            ) % (path, host, key)
            sock.sendall(request.encode("ascii"))
            header = bytearray()
            while b"\r\n\r\n" not in header:
                byte = sock.recv(1)
                if not byte:
                    raise WebSocketError("gateway closed during handshake")
                header.extend(byte)
                if len(header) > 65536:
                    raise WebSocketError("gateway handshake too large")
            lines = header.decode("latin1").split("\r\n")
            if not lines or len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
                raise WebSocketError("gateway websocket handshake failed")
            response_headers = {}
            for line in lines[1:]:
                if ":" in line:
                    name, value = line.split(":", 1)
                    response_headers[name.lower().strip()] = value.strip()
            expected = base64.b64encode(
                hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
            ).decode("ascii")
            if response_headers.get("sec-websocket-accept") != expected:
                raise WebSocketError("gateway websocket accept mismatch")
            sock.settimeout(None)
            return cls(sock)
        except Exception:
            raw.close()
            raise

    def _read_exact(self, length: int) -> bytes:
        result = bytearray()
        while len(result) < length:
            piece = self.sock.recv(length - len(result))
            if not piece:
                raise WebSocketError("gateway socket closed")
            result.extend(piece)
        return bytes(result)

    def _send_frame(self, opcode: int, payload: bytes, fin: bool = True) -> None:
        first = (0x80 if fin else 0) | (opcode & 0x0F)
        length = len(payload)
        if length < 126:
            header = bytes((first, 0x80 | length))
        elif length <= 0xFFFF:
            header = bytes((first, 0x80 | 126)) + struct.pack("!H", length)
        else:
            header = bytes((first, 0x80 | 127)) + struct.pack("!Q", length)
        mask = os.urandom(4)
        masked = bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
        with self.send_lock:
            self.sock.sendall(header + mask + masked)

    def send_json(self, value: dict) -> None:
        self._send_frame(1, json.dumps(value, separators=(",", ":")).encode("utf-8"))

    def send_pong(self, payload: bytes = b"") -> None:
        self._send_frame(10, payload)

    def send_close(self) -> None:
        try:
            self._send_frame(8, struct.pack("!H", 1000))
        except OSError:
            pass

    def recv_frame(self) -> tuple[int, bool, bytes]:
        first, second = self._read_exact(2)
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._read_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._read_exact(8))[0]
            if length & (1 << 63):
                raise WebSocketError("invalid websocket length")
        if length > 16 * 1024 * 1024:
            raise WebSocketError("websocket frame too large")
        mask = self._read_exact(4) if masked else b""
        payload = bytearray(self._read_exact(length))
        if masked:
            for index in range(length):
                payload[index] ^= mask[index % 4]
        return opcode, fin, bytes(payload)

    def recv_json(self) -> dict:
        fragments: list[bytes] = []
        while True:
            opcode, fin, payload = self.recv_frame()
            if opcode == 8:
                self.send_close()
                raise WebSocketError("gateway sent close")
            if opcode == 9:
                self.send_pong(payload)
                continue
            if opcode == 10:
                continue
            if opcode == 0:
                if not fragments:
                    raise WebSocketError("orphan websocket continuation")
                fragments.append(payload)
                if not fin:
                    continue
                payload = b"".join(fragments)
                fragments = []
            elif opcode in (1, 2):
                if not fin:
                    fragments = [payload]
                    continue
            else:
                raise WebSocketError("unsupported websocket opcode")
            try:
                value = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise WebSocketError("gateway sent invalid JSON") from exc
            if not isinstance(value, dict):
                raise WebSocketError("gateway JSON was not an object")
            return value

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class InvalidSession(WebSocketError):
    def __init__(self, can_resume: bool):
        super().__init__("gateway invalid session")
        self.can_resume = can_resume


class GatewayReconnect(WebSocketError):
    pass


def _resume_url(value: str, fallback: str) -> str:
    """Discord's resume URL needs the same version and encoding query as the gateway URL."""
    url = value or fallback
    if not urlsplit(url).query:
        url += "?" + GATEWAY_RESUME_QUERY
    return url


def _to_handoff_error(exc: DiscordError) -> HandoffError:
    if exc.timeout:
        return HandoffError(504, "Discord did not answer in time")
    if exc.status in (401, 403, 404):
        detail = "Discord returned %d" % exc.status
        if exc.discord_message:
            detail += ": " + exc.discord_message
        return HandoffError(502, detail)
    if exc.status is not None:
        return HandoffError(502, "Discord returned HTTP %d" % exc.status)
    return HandoffError(502, "Discord network request failed")


_LIVE_KEYS = ("live_message_id", "live_started_at", "live_hash", "live_edited_at", "turn_started_at")
# command or component name -> (option name, session action, action key, label)
_SETTINGS = {
    "model": ("model", "set_model", "model", "Model"),
    "effort": ("level", "set_reasoning_effort", "effort", "Effort"),
}
_SESSION_COMMANDS = frozenset({"status", "model", "effort", "usage", "swarm", "goal", "plan", "rename", "stop", "release"})


def plan_prompt(goal: str) -> str:
    """Planning instructions for /plan.  The wording matches planPrompt in the web app."""
    goal = goal.strip()
    if goal:
        goal_line = f"Goal: {goal}\n\n"
    else:
        goal_line = (
            "Goal: produce a plan for the task or request currently in focus in this session. If the goal is "
            "ambiguous, infer the most useful interpretation from the recent conversation and repo state, and "
            "state your assumption.\n\n"
        )
    return (
        "You are entering planning mode.\n\n"
        + goal_line
        + "Your job is to produce a clear, concrete, actionable plan. Do NOT implement anything yet: do not edit "
        "files, write patches, or change git state. You may freely read, search, run read-only commands, and "
        "analyze the codebase so the plan is grounded in how things actually work.\n\n"
        "When the plan is ready, present it directly in your reply inside a fenced code block whose language is "
        "`plan` (```plan ... ```). Structure the plan inside the block with these sections: a top-level "
        "`# <short plan title>` heading, then Goal, Scope / affected areas, Approach (concrete ordered steps), "
        "Validation (how each part will be verified), and Open questions / decisions.\n\n"
        "Keep it tight and high-signal. Avoid speculative rewrites and busywork. After presenting the plan card, "
        "stop and wait for the user. Do not start implementing.\n\n"
        "Only once the user approves, use the `todo` tool to turn the plan into an executable todo list and then "
        "begin the work."
    )


def _live_hash(payload: dict) -> str:
    """Hash of a live card without its author line, which carries the elapsed time."""
    embeds = [{key: value for key, value in embed.items() if key != "author"} for embed in payload.get("embeds", [])]
    return hashlib.sha1(json.dumps({**payload, "embeds": embeds}, sort_keys=True).encode("utf-8")).hexdigest()


def _strip_live(record: dict) -> dict:
    for key in _LIVE_KEYS:
        record.pop(key, None)
    return record


def _split_status(text: str) -> tuple[str, str | None, float | None]:
    """Remove jcode's status lines from a reply.  Returns (text, last status word, last seconds)."""
    kept: list[str] = []
    status: str | None = None
    seconds: float | None = None
    for line in text.splitlines():
        match = _STATUS_LINE.search(line)
        if match is None:
            kept.append(line)
            continue
        status = match.group("status").lower()
        seconds = float(match.group("seconds")) + 60 * int(match.group("minutes") or 0)
        rest = (line[: match.start()].rstrip() + " " + line[match.end() :].lstrip()).strip()
        if rest:
            kept.append(rest)
    while kept and not kept[0].strip():
        kept.pop(0)
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept), status, seconds


def _message_text(message: Any) -> str:
    """Text blocks of one raw session message, joined the way jcode joins them for hooks."""
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts = [
        block if isinstance(block, str) else str(block.get("text") or "")
        for block in content
        if isinstance(block, str) or (isinstance(block, dict) and block.get("type") == "text")
    ]
    return "\n\n".join(parts).strip()


def _full_reply(data: dict, hook_text: str) -> str:
    """The untruncated reply when hook_text is jcode's cut-off copy of the latest assistant message.

    The hook only carries the first HOOK_TEXT_LIMIT characters.  The session file is used only
    when its latest assistant text starts with the hook text, so a file saved before the turn's
    final message never replaces the reply with an older one.
    """
    if len(hook_text) < HOOK_TEXT_LIMIT:
        return hook_text
    prefix = hook_text.strip()
    messages = data.get("messages") if isinstance(data, dict) else None
    for message in reversed(messages if isinstance(messages, list) else []):
        if not isinstance(message, dict) or str(message.get("role") or "").lower() != "assistant":
            continue
        text = _message_text(message)
        if not text:
            continue
        return text if len(text) > len(prefix) and text.startswith(prefix) else hook_text
    return hook_text


def _scrub_text(value: Any) -> Any:
    if not isinstance(value, str) or not _STATUS_HINT.search(value):
        return value
    cleaned, status, _ = _split_status(value)
    return cleaned if status is not None else value


def _scrub_status(payload: Any) -> Any:
    """Last gate before Discord: drop jcode's status from message text and embed text."""
    if not isinstance(payload, dict):
        return payload
    out = dict(payload)
    if "content" in out:
        out["content"] = _scrub_text(out["content"])
    if isinstance(out.get("embeds"), list):
        embeds = []
        for embed in out["embeds"]:
            if isinstance(embed, dict) and "description" in embed:
                embed = {**embed, "description": _scrub_text(embed["description"])}
            embeds.append(embed)
        out["embeds"] = embeds
    if isinstance(out.get("data"), dict):  # interaction callbacks wrap the message in "data"
        out["data"] = _scrub_status(out["data"])
    return out


def _act(session_id: str, action: dict) -> dict:
    """perform_session_action as a result dict.  Exceptions become a failed result."""
    try:
        result = _sessions_module().perform_session_action(session_id, action)
    except Exception as exc:
        detail = getattr(exc, "detail", None) or str(exc) or type(exc).__name__
        return {"ok": False, "detail": str(detail)}
    return result if isinstance(result, dict) else {"ok": False, "detail": "no result"}


def _switch_notice(label: str, value: str, result: dict) -> dict:
    if result.get("ok") is True:
        return he.notice_payload(f"{label} switched to `{value}`", "", he.GREEN)
    return he.notice_payload(f"Couldn't switch {label.lower()}", str(result.get("detail") or "Unknown error"), he.RED)


def _focused_option(interaction_data: dict) -> dict | None:
    for option in interaction_data.get("options") or []:
        if option.get("focused"):
            return option
        for child in option.get("options") or []:
            if child.get("focused"):
                return child
    return None


def _autocomplete_choices(interaction_data: dict) -> list[dict]:
    focused = _focused_option(interaction_data)
    if not focused:
        return []
    raw = str(focused.get("value") or "").strip()
    try:
        if focused.get("name") == "model":
            entries = (_sessions_module().get_models() or {}).get("models") or []
            choices = []
            for entry in entries:
                if not isinstance(entry, dict) or not entry.get("available") or not entry.get("id"):
                    continue
                model_id = str(entry["id"])
                label = str(entry.get("label") or entry.get("model") or model_id)
                texts = (model_id, label, str(entry.get("model") or ""))
                if raw and not any(raw.lower() in text.lower() for text in texts):
                    continue
                choices.append({"name": label[:100], "value": model_id[:100]})
            return choices[:25]
        if focused.get("name") == "session":
            found = _sessions_module().get_sessions(limit=25, query=raw or None)
            choices = []
            for entry in found.get("sessions") or []:
                session_id = str(entry.get("id") or "")
                if session_id:
                    title = str(entry.get("title") or entry.get("short_name") or session_id)
                    choices.append({"name": title[:100], "value": session_id[:100]})
            return choices[:25]
    except Exception:
        LOG.warning("handoff autocomplete failed", exc_info=True)
    return []


def _usage_now() -> dict:
    try:
        usage = _usage_module().get_usage()
    except Exception as exc:
        usage = {"error": str(exc) or type(exc).__name__}
    try:
        tokens = _tokens_module().get_tokens()
    except Exception:
        tokens = {}
    return he.usage_payload(usage, tokens)


def _models_now() -> dict:
    try:
        return _sessions_module().get_models() or {}
    except Exception:
        return {}


class Bridge:
    def __init__(self, settings: dict | None = None):
        self.settings = settings if settings is not None else load_settings()
        self.state = StateStore(str(self.settings["state"]))
        self.rest = DiscordREST(
            str(self.settings["api"]),
            str(self.settings["token"]),
            float(self.settings["network_timeout"]),
        )
        self.channel_id = str(self.settings["channel"])
        self.start_timeout = float(self.settings["start_timeout"])
        self.gateway_url = str(self.settings["gateway"])
        self.allowed_users: set[str] = set(self.settings.get("allowed_users") or ())
        self.web_url = str(self.settings.get("web_url") or "")
        self.live_interval = float(self.settings.get("live_interval", 5.0))
        self.relay_backoff = 1.0
        self.stop_event = threading.Event()
        self._connected = False
        self._connected_lock = threading.Lock()
        self._gateway_socket: WebSocketClient | None = None
        self._gateway_socket_lock = threading.Lock()
        self._resume_session_id: str | None = None
        self._sequence: int | None = None
        self._resume_url = self.gateway_url
        self._guild_id: str | None = None
        self._application_id: str | None = None
        # Earliest next edit of each live card.  Kept in memory so idle ticks never rewrite the state file.
        self._live_next: dict[str, float] = {}
        self._place_names: dict[str, str] | None = None
        self._session_locks: dict[str, threading.Lock] = {}
        self._session_locks_guard = threading.Lock()
        self.gateway_thread: threading.Thread | None = None
        self._relay_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="handoff-relay")
        self._post_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="handoff-post")
        self._interaction_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="handoff-interaction")
        self._presence_sent: str | None = None
        self._presence_at = 0.0
        self._presence_lock = threading.Lock()

    # Gateway state -------------------------------------------------------

    def gateway_connected(self) -> bool:
        with self._connected_lock:
            return self._connected

    def _set_gateway_connected(self, connected: bool) -> None:
        with self._connected_lock:
            changed = self._connected != connected
            self._connected = connected
        if changed:
            LOG.info("gateway %s", "connected" if connected else "disconnected")

    def status(self) -> dict:
        return {"gateway_connected": self.gateway_connected(), "active": self.state.snapshot()}

    # Presence ------------------------------------------------------------

    def _presence_payload(self) -> dict:
        live = [(sid, record) for sid, record in self.state.snapshot().items() if record.get("live_message_id")]
        if not live:
            status, text = "idle", "Waiting for you"
        else:
            status = "online"
            if len(live) == 1:
                session_id, record = live[0]
                name = str(record.get("thread_name") or record.get("label") or session_id)
                text = "Working on " + name[:100]
                workers = (self._meta(session_id) or {}).get("swarm_workers") or []
                alive = sum(1 for worker in workers if worker.get("alive") is True)
                if alive:
                    text += f" · {alive} subagent{'' if alive == 1 else 's'}"
            else:
                text = f"Working on {len(live)} sessions"
        return {
            "since": None,
            "activities": [{"type": 4, "name": "Custom Status", "state": text}],
            "status": status,
            "afk": False,
        }

    def _sync_presence(self, force: bool = False) -> None:
        """Send the bot's presence if it changed, at most every PRESENCE_MIN_SECONDS.  Never raises."""
        try:
            with self._presence_lock:
                d = self._presence_payload()
                key = json.dumps(d, sort_keys=True)
                if key == self._presence_sent and not force:
                    return
                now = time.monotonic()
                if not force and now - self._presence_at < PRESENCE_MIN_SECONDS:
                    return  # the live loop retries on its next pass
                with self._gateway_socket_lock:
                    client = self._gateway_socket
                if client is None:
                    return
                try:
                    client.send_json({"op": 3, "d": d})
                except (OSError, WebSocketError):
                    LOG.debug("could not send handoff presence", exc_info=True)
                    return
                self._presence_sent = key
                self._presence_at = now
        except Exception:
            LOG.debug("handoff presence sync failed", exc_info=True)

    # Handoffs ------------------------------------------------------------

    def _session_lock(self, session_id: str) -> threading.Lock:
        with self._session_locks_guard:
            return self._session_locks.setdefault(session_id, threading.Lock())

    def _require_config(self) -> None:
        if not self.rest.token:
            raise HandoffError(
                503,
                "Discord bot token is not configured: set discord_bot_token in [safety] of "
                "~/.jcode/config.toml or JCODE_HANDOFF_DISCORD_TOKEN",
            )
        if not self.channel_id:
            raise HandoffError(
                503,
                "Discord channel is not configured: set discord_channel_id in [safety] of "
                "~/.jcode/config.toml or JCODE_HANDOFF_CHANNEL_ID",
            )

    @staticmethod
    def _session_path(session_id: str) -> str:
        return os.path.join(_sessions_module().SESSIONS_DIR, f"{session_id}.json")

    @staticmethod
    def _short_name(path: str) -> str:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return ""
        return str(data.get("short_name") or "") if isinstance(data, dict) else ""

    def _thread_name(self, session_id: str, label: str, short_name: str) -> str:
        name = re.sub(r"\s+", " ", label).strip()
        if not name:
            name = short_name.strip() or session_id
        return (name[:THREAD_NAME_LIMIT].strip() or session_id)[:THREAD_NAME_LIMIT]

    def _thread_alive(self, record: dict) -> bool | None:
        """True if the thread exists, False if Discord says it is gone, None if unknown."""
        thread_id = str(record.get("thread_id") or "")
        if not thread_id:
            return False
        try:
            self.rest.get_channel(thread_id, timeout=THREAD_LOOKUP_TIMEOUT)
        except DiscordError as exc:
            if exc.status == 404:
                return False
            LOG.warning("could not verify handoff thread %s; reusing stored record", thread_id)
            return None
        return True

    def _resolve_guild_id(self, thread: dict) -> str:
        guild_id = thread.get("guild_id")
        if not guild_id and isinstance(thread.get("guild"), dict):
            guild_id = thread["guild"].get("id")
        if guild_id:
            return str(guild_id)
        if self._guild_id:
            return self._guild_id
        try:
            channel = self.rest.get_channel(self.channel_id, timeout=self.start_timeout)
        except DiscordError as exc:
            raise _to_handoff_error(exc) from exc
        guild_id = channel.get("guild_id")
        if not guild_id:
            raise HandoffError(502, "Discord did not report a guild for the handoff channel")
        self._guild_id = str(guild_id)
        return self._guild_id

    def _place(self) -> dict[str, str]:
        """Server and channel names for the handoff channel, for display only.

        Best effort: a failed lookup returns empty names and is retried on the next handoff.
        """
        if self._place_names is not None:
            return self._place_names
        try:
            channel = self.rest.get_channel(self.channel_id, timeout=THREAD_LOOKUP_TIMEOUT)
            guild_id = str(channel.get("guild_id") or self._guild_id or "")
            guild = self.rest.get_guild(guild_id, timeout=THREAD_LOOKUP_TIMEOUT) if guild_id else {}
        except DiscordError:
            LOG.warning("could not look up the handoff channel and server names")
            return {"channel_name": "", "guild_name": ""}
        self._place_names = {
            "channel_name": str(channel.get("name") or ""),
            "guild_name": str(guild.get("name") or ""),
        }
        return self._place_names

    def _create_record(self, session_id: str, label: str, short_name: str) -> dict:
        name = self._thread_name(session_id, label, short_name)
        try:
            thread = self.rest.create_thread(self.channel_id, name, timeout=self.start_timeout)
        except DiscordError as exc:
            raise _to_handoff_error(exc) from exc
        thread_id = str(thread.get("id") or "")
        if not thread_id:
            raise HandoffError(502, "Discord thread response had no id")
        guild_id = self._resolve_guild_id(thread)
        return {
            "thread_id": thread_id,
            "thread_name": str(thread.get("name") or name),
            "thread_url": "https://discord.com/channels/%s/%s" % (guild_id, thread_id),
            "label": label,
            "session_id": session_id,
            "started_at": int(time.time()),
            **self._place(),
        }

    def start_handoff(self, session_id, label="") -> dict:
        session_id = _validate_session_id(session_id)
        label = str(label or "").strip()
        if not os.path.isfile(self._session_path(session_id)):
            raise HandoffError(404, "session not found")
        self._require_config()
        with self._session_lock(session_id):
            record = self.state.get(session_id)
            if record is not None:
                alive = self._thread_alive(record)
                if alive is not False:
                    place = self._place()
                    return _start_result(
                        {**record, **{key: record.get(key) or value for key, value in place.items()}},
                        already=True,
                    )
                self.state.remove(session_id)
            short_name = self._short_name(self._session_path(session_id))
            record = self._create_record(session_id, label, short_name)
            self.state.put(session_id, record)
            self._post_pool.submit(self._post_opened, record)
            return _start_result(record, already=False)

    def stop_handoff(self, session_id) -> dict:
        session_id = _validate_session_id(session_id)
        return {"ok": True, "stopped": self.state.remove(session_id)}

    def queue_post(self, session_id, text, status=None, duration_ms=None, error=None) -> None:
        """Queue a reply for the handoff thread.  Raises HandoffError if there is no handoff.

        With ``status`` the text is the bare reply and the turn's status, duration and error come
        from the fields.  Without it the text may carry jcode's status line, which is parsed out.
        """
        session_id = _validate_session_id(session_id)
        text = str(text or "")
        status = str(status).strip().lower() if status is not None else None
        if not status and not text.strip():
            raise HandoffError(400, "text is required")
        seconds = None
        if duration_ms is not None:
            try:
                seconds = max(0.0, float(duration_ms) / 1000)
            except (TypeError, ValueError) as exc:
                raise HandoffError(400, "duration_ms must be a number") from exc
        record = self.state.get(session_id)
        if record is None:
            raise HandoffError(404, "no active handoff")
        error = str(error or "").strip()
        self._post_pool.submit(self._post_reply, session_id, text, status or None, seconds, error)

    def _post_text(self, thread_id: str, text: str) -> bool:
        return self._post_chunks(thread_id, split_discord_text(text))

    def _post_chunks(self, channel_id: str, chunks: list[str]) -> bool:
        for chunk in chunks:
            try:
                self.rest.post_message(channel_id, chunk)
            except DiscordError as exc:
                LOG.warning("handoff post to %s failed: %s", channel_id, exc)
                return False
        return True

    def _meta(self, session_id: str) -> dict | None:
        try:
            return _sessions_module().get_session_meta(session_id)
        except Exception:
            return None

    def _goal(self, session_id: str) -> dict | None:
        try:
            goals = _goals_module()
            goal = goals.load_goal(session_id)
            return goals.public_goal(goal) if goal else None
        except Exception:
            return None

    def _post_payload(self, channel_id: str, payload: dict, fallback_text: str) -> str | None:
        """Post an embed card and return its message id.  A 400 is retried as plain text."""
        try:
            posted = self.rest.post_message(channel_id, payload)
        except DiscordError as exc:
            if exc.status != 400:
                LOG.warning("handoff post to %s failed: %s", channel_id, exc)
                return None
            LOG.warning("handoff card rejected by Discord, posting plain text: %s", exc)
            self._post_chunks(channel_id, he.plain_fallback(fallback_text))
            return None
        return str(posted.get("id") or "") or None

    def _post_opened(self, record: dict) -> None:
        session_id = str(record["session_id"])
        label = str(record.get("label") or "")
        web_link = f"{self.web_url.rstrip('/')}/chat?session={session_id}" if self.web_url else None
        fallback = (
            "Jcode handoff: %s\nSession: %s\n"
            "Reply here to send text to the session.\n"
            "Messages beginning with ! stay in Discord and are not injected." % (label or session_id, session_id)
        )
        payload = he.opened_payload(record, self._meta(session_id), web_link)
        self._post_payload(str(record["thread_id"]), payload, fallback)

    def _edit_quietly(self, channel_id: str, message_id: str, payload: dict) -> None:
        try:
            self.rest.edit_message(channel_id, message_id, payload)
        except DiscordError as exc:
            LOG.warning("could not edit handoff card %s: %s", message_id, exc)

    def _set_live(self, session_id: str, **fields) -> None:
        self.state.update(session_id, lambda record: {**record, **fields})

    def _record_failure(self, session_id: str, thread_id: str, message_id: str, text: str, reason: str) -> None:
        def keep(record: dict) -> dict:
            failed = dict(record.get("failed") or {})
            failed.pop(message_id, None)
            failed[message_id] = text
            record["failed"] = dict(list(failed.items())[-FAILURE_MEMORY:])
            return record

        self.state.update(session_id, keep)
        self._post_payload(
            thread_id,
            he.error_payload(reason, retry_custom_id="jc:retry:" + message_id),
            "[handoff] Unable to deliver that message (%s)" % reason,
        )

    # Live "Working…" card -------------------------------------------------

    def start_live_loop(self) -> None:
        threading.Thread(target=self._live_loop, name="handoff-live", daemon=True).start()

    def _live_loop(self) -> None:
        while not self.stop_event.wait(self.live_interval):
            for session_id, record in self.state.snapshot().items():
                if not record.get("live_message_id"):
                    continue
                try:
                    self._tick_live(session_id)
                except Exception:
                    LOG.warning("live card update failed for %s", session_id, exc_info=True)
            self._sync_presence()

    def _start_live(self, session_id: str, thread_id: str, started: float) -> None:
        with self._session_lock(session_id):
            record = self.state.get(session_id)
            if record is None or float(record.get("last_reply_at") or 0) >= started:
                return
            if record.get("live_message_id"):
                if not record.get("turn_started_at"):
                    self._set_live(session_id, turn_started_at=started)
                return
            now = time.time()
            payload = he.live_payload(session_id, self._meta(session_id), self._goal(session_id), 0)
            message_id = self._post_payload(thread_id, payload, "Working…")
            if message_id:
                self._set_live(
                    session_id,
                    live_message_id=message_id,
                    live_started_at=started,
                    turn_started_at=started,
                    live_hash=_live_hash(payload),
                    live_edited_at=now,
                )
                self._live_next[session_id] = now + self.live_interval
                self._sync_presence()

    def _tick_live(self, session_id: str) -> None:
        with self._session_lock(session_id):
            record = self.state.get(session_id)
            if not record or not record.get("live_message_id"):
                return
            now = time.time()
            if now < self._live_next.get(session_id, 0.0):
                return
            started = float(record.get("live_started_at") or now)
            if now - started > LIVE_MAX_SECONDS:
                notice = he.notice_payload("No reply received", "The turn ran too long to track here.", he.GREY)
                self._edit_quietly(str(record.get("thread_id", "")), str(record["live_message_id"]), notice)
                self.state.update(session_id, _strip_live)
                self._sync_presence()
                return
            thread_id = str(record.get("thread_id", ""))
            message_id = str(record["live_message_id"])
            payload = he.live_payload(session_id, self._meta(session_id), self._goal(session_id), now - started)
            digest = _live_hash(payload)
            if digest == record.get("live_hash") and now - float(record.get("live_edited_at") or 0) < LIVE_REFRESH_SECONDS:
                self._live_next[session_id] = now + self.live_interval
                return
            self._live_next[session_id] = now + self.live_interval
            try:
                self.rest.edit_message(thread_id, message_id, payload)
            except DiscordError as exc:
                if exc.status == 404:
                    new_id = self._post_payload(thread_id, payload, "Working…")
                    if new_id:
                        self._set_live(
                            session_id,
                            live_message_id=new_id,
                            live_hash=digest,
                            live_edited_at=now,
                        )
                    else:
                        self.state.update(session_id, _strip_live)
                elif exc.status == 429:
                    self._live_next[session_id] = now + (exc.retry_after or self.live_interval)
                else:
                    LOG.warning("live card edit failed for %s: %s", session_id, exc)
                return
            self._set_live(session_id, live_hash=digest, live_edited_at=now)

    def _end_live(self, session_id: str, payload: dict) -> None:
        with self._session_lock(session_id):
            record = self.state.get(session_id)
            if not record or not record.get("live_message_id"):
                return
            self._edit_quietly(str(record.get("thread_id", "")), str(record["live_message_id"]), payload)
            self.state.update(session_id, _strip_live)
            self._sync_presence()

    # Turn-end reply -------------------------------------------------------

    def _finish_turn(self, session_id: str, now: float, message_id: str | None = None, entry: dict | None = None) -> None:
        """Clear the live card's state and record the turn end.  Stores the reply's pages when one was posted."""

        def finish(current: dict) -> dict:
            _strip_live(current)
            current["last_reply_at"] = now
            if message_id and entry is not None:
                by_id = dict(current.get("pages") or {})
                by_id.pop(message_id, None)
                by_id[message_id] = entry
                current["pages"] = dict(list(by_id.items())[-REPLY_MEMORY:])
            return current

        self.state.update(session_id, finish)
        self._sync_presence()

    def _post_reply(
        self,
        session_id: str,
        text: str,
        status: str | None = None,
        seconds: float | None = None,
        error: str = "",
    ) -> None:
        if status is None:
            # Legacy hooks send one Markdown string with jcode's status line in it.
            text, status, seconds = _split_status(text)
            if status is None and _STATUS_HINT.search(text):
                # A status-like line we did not recognise: log it so the pattern can be extended.
                near = [line for line in text.splitlines() if _STATUS_HINT.search(line)][:2]
                LOG.warning("reply for %s has an unrecognised status-like line: %r", session_id, near)
        if len(text) >= HOOK_TEXT_LIMIT:
            text = _full_reply(_sessions_module()._load_session_file(session_id), text)
        failed = status in ("error", "failed")
        if failed and error:
            text = f"Error: {error}\n\n{text}".strip()
        with self._session_lock(session_id):
            record = self.state.get(session_id)
            if record is None:
                return
            thread_id = str(record.get("thread_id", ""))
            live_id = str(record.get("live_message_id") or "")
            now = time.time()
            turn_started = record.get("turn_started_at")
            turn_seconds = now - float(turn_started) if turn_started else None
            if turn_seconds is None:
                turn_seconds = seconds
            if not text.strip():
                # Only the status line arrived: close the live card and post no reply.
                if live_id:
                    title, color = ("Turn failed", he.RED) if failed else ("Turn complete", he.GREEN)
                    self._edit_quietly(thread_id, live_id, he.notice_payload(title, "", color))
                self._finish_turn(session_id, now)
                return
            goal = self._goal(session_id)
            pages = he.paginate(text) or ["(no output)"]
            fields = he.session_fields(self._meta(session_id), goal, turn_seconds=turn_seconds)
            goal_text = he.goal_line(goal)
            payload = he.reply_payload(session_id, pages, 0, fields, goal_text=goal_text, error=failed)
            title, color = ("Turn failed", he.RED) if failed else ("Turn complete", he.GREEN)
            message_id: str | None = None
            if live_id:
                try:
                    self.rest.edit_message(thread_id, live_id, payload)
                    message_id = live_id
                except DiscordError as exc:
                    if exc.status == 400:
                        LOG.warning("reply card rejected, posting plain text: %s", exc)
                        self._post_chunks(thread_id, he.plain_fallback(text))
                        notice = he.notice_payload(title, "The reply is posted below as plain text.", color)
                        self._edit_quietly(thread_id, live_id, notice)
                    else:
                        message_id = self._post_payload(thread_id, payload, text)
                        if exc.status != 404:
                            notice = he.notice_payload(title, "The reply is posted below.", color)
                            self._edit_quietly(thread_id, live_id, notice)
            else:
                message_id = self._post_payload(thread_id, payload, text)
            entry = {"pages": pages, "fields": fields, "goal_text": goal_text, "error": failed}
            self._finish_turn(session_id, now, message_id, entry)

    # Inbound relay ------------------------------------------------------

    def _relay(self, session_id: str, thread_id: str, message_id: str, text: str) -> None:
        last_reason = "unknown"
        for attempt in range(RELAY_ATTEMPTS):
            started = time.time()
            try:
                result = _sessions_module().perform_session_action(
                    session_id,
                    {
                        "action": "message",
                        "content": text,
                        "client_op_id": "discord-" + message_id,
                    },
                )
            except Exception as exc:  # the relay must never kill the worker
                last_reason = str(exc) or type(exc).__name__
                LOG.warning("inbound relay raised (attempt %d): %s", attempt + 1, last_reason, exc_info=True)
            else:
                if isinstance(result, dict) and result.get("ok") is True:
                    LOG.info("inbound relay delivered to %s", session_id)
                    self._start_live(session_id, thread_id, started)
                    return
                last_reason = str(result.get("detail") or "session rejected the message") if isinstance(result, dict) else "session rejected the message"
                LOG.warning("inbound relay failed (attempt %d): %s", attempt + 1, last_reason)
            if attempt < RELAY_ATTEMPTS - 1:
                time.sleep(self.relay_backoff * (attempt + 1))
        LOG.error("inbound relay gave up for %s: %s", session_id, last_reason)
        self._record_failure(session_id, thread_id, message_id, text, last_reason)

    def _channel_command(self, kind: str, reference: str, channel_id: str) -> None:
        try:
            session_id = self._resolve_session_ref(reference)
            if kind == "stop":
                self.stop_handoff(session_id)
                LOG.info("Discord fallback stop requested")
                return
            self.start_handoff(session_id, reference)
            LOG.info("Discord fallback start requested")
        except HandoffError as exc:
            LOG.warning("Discord fallback %s failed: %s", kind, exc.message)
            self._post_text(channel_id, "[handoff] %s" % exc.message)

    def _resolve_session_ref(self, reference: str) -> str:
        active = self.state.snapshot()
        if reference in active:
            return reference
        matches = [
            session_id
            for session_id, record in active.items()
            if record.get("label") == reference or session_id.endswith(reference)
        ]
        return matches[0] if len(matches) == 1 else reference

    def _session_for_channel(self, channel_id: str) -> tuple[str, dict] | tuple[None, None]:
        for session_id, record in self.state.snapshot().items():
            if str(record.get("thread_id", "")) == channel_id:
                return session_id, record
        return None, None

    def _handle_message_create(self, data: dict) -> None:
        if not isinstance(data, dict):
            return
        author = data.get("author") or {}
        if isinstance(author, dict) and author.get("bot"):
            return
        author_id = str(author.get("id") or "") if isinstance(author, dict) else ""
        if self.allowed_users and author_id not in self.allowed_users:
            LOG.info("Discord message from a user outside JCODE_HANDOFF_ALLOWED_USERS ignored")
            return
        channel_id = str(data.get("channel_id", ""))
        content = str(data.get("content") or "")
        if channel_id == self.channel_id:
            stop_match = re.fullmatch(r"handoff stop ([^\s]+)", content)
            start_match = re.fullmatch(r"handoff ([^\s]+)", content)
            if stop_match:
                self._post_pool.submit(self._channel_command, "stop", stop_match.group(1), channel_id)
                return
            if start_match:
                self._post_pool.submit(self._channel_command, "start", start_match.group(1), channel_id)
                return
        session_id, record = self._session_for_channel(channel_id)
        if record is None or session_id is None:
            return
        if not content.strip():
            LOG.info("Discord empty message ignored")
            return
        if content.startswith("!"):
            LOG.info("Discord escape message ignored")
            return
        message_id = str(data.get("id") or "")
        if not message_id:
            LOG.warning("Discord message without id ignored")
            return
        self._relay_pool.submit(self._relay, session_id, channel_id, message_id, content)

    # Gateway ------------------------------------------------------------

    def start_gateway(self) -> None:
        if bool(self.settings["no_gateway"]):
            LOG.info("gateway disabled by JCODE_HANDOFF_NO_GATEWAY")
            return
        if not self.rest.token:
            LOG.warning("gateway disabled because no bot token is configured")
            return
        self.gateway_thread = threading.Thread(
            target=self._gateway_loop,
            name="discord-gateway",
            daemon=True,
        )
        self.gateway_thread.start()

    def _gateway_loop(self) -> None:
        backoff = 1.0
        while not self.stop_event.is_set():
            socket_client: WebSocketClient | None = None
            try:
                socket_client = self._gateway_cycle()
                backoff = 1.0
            except InvalidSession as exc:
                if not exc.can_resume:
                    self._resume_session_id = None
                    self._sequence = None
                    self._resume_url = self.gateway_url
                LOG.warning("gateway invalid session")
                backoff = 1.0
            except GatewayReconnect:
                LOG.info("gateway requested reconnect")
                backoff = 1.0
            except Exception as exc:  # keep an unattended service alive
                LOG.warning("gateway error: %s", type(exc).__name__)
            finally:
                self._set_gateway_connected(False)
                if socket_client is None:
                    with self._gateway_socket_lock:
                        socket_client = self._gateway_socket
                if socket_client is not None:
                    socket_client.close()
                with self._gateway_socket_lock:
                    if self._gateway_socket is socket_client:
                        self._gateway_socket = None
            if self.stop_event.is_set():
                break
            delay = min(backoff, 60.0)
            self.stop_event.wait(delay)
            if backoff < 60.0:
                backoff = min(backoff * 2.0, 60.0)

    def _on_ready(self, data: dict) -> None:
        self._resume_session_id = str(data.get("session_id") or "") or None
        self._application_id = str((data.get("application") or {}).get("id") or "") or None
        self._resume_url = _resume_url(str(data.get("resume_gateway_url") or ""), self.gateway_url)
        with self._presence_lock:
            self._presence_sent = None
        self._set_gateway_connected(True)
        LOG.info("gateway READY")

    def _gateway_cycle(self) -> WebSocketClient:
        url = self._resume_url or self.gateway_url
        client = WebSocketClient.connect(url, float(self.settings["network_timeout"]))
        with self._gateway_socket_lock:
            self._gateway_socket = client
        hello = client.recv_json()
        if hello.get("op") != 10:
            raise WebSocketError("gateway did not send HELLO")
        hello_data = hello.get("d") or {}
        interval = max(float(hello_data.get("heartbeat_interval", 41250)) / 1000.0, 1.0)
        if self._resume_session_id and self._sequence is not None:
            client.send_json({
                "op": 6,
                "d": {
                    "token": self.rest.token,
                    "session_id": self._resume_session_id,
                    "seq": self._sequence,
                },
            })
        else:
            client.send_json({
                "op": 2,
                "d": {
                    "token": self.rest.token,
                    "intents": GATEWAY_INTENTS,
                    "properties": {
                        "$os": "linux",
                        "$browser": "jcode-handoff",
                        "$device": "jcode-handoff",
                    },
                },
            })
        next_heartbeat = time.monotonic() + interval
        last_heartbeat = 0.0
        last_ack = time.monotonic()
        while not self.stop_event.is_set():
            now = time.monotonic()
            if last_heartbeat and now - last_ack > max(interval * 2.0, 15.0):
                raise WebSocketError("gateway heartbeat ACK timeout")
            timeout = max(0.05, min(1.0, next_heartbeat - now))
            readable, _, _ = select.select([client.sock], [], [], timeout)
            now = time.monotonic()
            if now >= next_heartbeat:
                client.send_json({"op": 1, "d": self._sequence})
                last_heartbeat = now
                next_heartbeat = now + interval
            if not readable:
                continue
            event = client.recv_json()
            op = event.get("op")
            if event.get("s") is not None:
                self._sequence = event["s"]
            if op == 1:
                client.send_json({"op": 1, "d": self._sequence})
                last_heartbeat = time.monotonic()
                next_heartbeat = last_heartbeat + interval
            elif op == 11:
                last_ack = time.monotonic()
            elif op == 7:
                raise GatewayReconnect("gateway requested reconnect")
            elif op == 9:
                raise InvalidSession(bool(event.get("d")))
            elif op == 0:
                event_name = event.get("t")
                data = event.get("d") or {}
                if event_name == "READY":
                    self._on_ready(data)
                    if self._application_id:
                        self._post_pool.submit(self._register_commands)
                    self._sync_presence(force=True)
                elif event_name == "RESUMED":
                    self._set_gateway_connected(True)
                    LOG.info("gateway RESUMED")
                    self._sync_presence(force=True)
                elif event_name == "MESSAGE_CREATE":
                    self._handle_message_create(data)
                elif event_name == "INTERACTION_CREATE":
                    self._interaction_pool.submit(self._handle_interaction, data)
        return client

    def stop(self) -> None:
        self.stop_event.set()
        with self._gateway_socket_lock:
            client = self._gateway_socket
        if client is not None:
            client.close()
        self._set_gateway_connected(False)

    # Slash commands and buttons -------------------------------------------

    def _register_commands(self) -> None:
        application_id = self._application_id
        if not application_id:
            return
        try:
            guild_id = self._resolve_guild_id({})
            self.rest.put_guild_commands(application_id, guild_id, he.COMMANDS)
        except Exception as exc:
            LOG.warning("slash command registration failed: %s", exc)
            return
        LOG.info("registered slash commands in guild %s", guild_id)

    def _respond(self, data: dict, cb_type: int, payload: dict | None = None, ephemeral: bool = False) -> None:
        body = dict(payload) if payload is not None else {}
        if ephemeral:
            body["flags"] = he.EPHEMERAL
        callback: dict = {"type": cb_type}
        if payload is not None or ephemeral:
            callback["data"] = body
        self.rest.interaction_callback(str(data["id"]), str(data["token"]), callback)

    def _defer(self, data: dict, ephemeral: bool = False) -> None:
        self._respond(data, he.CB_DEFERRED, None, ephemeral)

    def _finish(self, data: dict, payload: dict) -> None:
        self.rest.edit_original(str(data["application_id"]), str(data["token"]), payload)

    def _handle_interaction(self, data: dict) -> None:
        try:
            self._dispatch_interaction(data)
        except Exception:
            LOG.exception("handoff interaction failed")
            notice = he.notice_payload("Something went wrong.", "", he.RED)
            try:
                self._respond(data, he.CB_MESSAGE, notice, ephemeral=True)
            except Exception:
                try:
                    self._finish(data, notice)
                except Exception:
                    LOG.debug("could not report interaction failure", exc_info=True)

    def _dispatch_interaction(self, data: dict) -> None:
        user = (data.get("member") or {}).get("user") or data.get("user") or {}
        kind = data.get("type")
        if self.allowed_users and str(user.get("id") or "") not in self.allowed_users:
            if kind == 4:
                self._respond(data, he.CB_AUTOCOMPLETE, {"choices": []})
            else:
                denied = he.notice_payload("Not allowed", "You're not allowed to use jcode here.", he.RED)
                self._respond(data, he.CB_MESSAGE, denied, ephemeral=True)
            return
        channel_id = str(data.get("channel_id") or "")
        session_id, record = self._session_for_channel(channel_id)
        if kind == 4:
            self._respond(data, he.CB_AUTOCOMPLETE, {"choices": _autocomplete_choices(data.get("data") or {})})
        elif kind == 2:
            self._run_command(data, channel_id, session_id, record)
        elif kind == 3:
            self._run_component(data, channel_id, session_id, record)

    def _run_command(self, data: dict, channel_id: str, session_id: str | None, record: dict | None) -> None:
        d = data.get("data") or {}
        name = str(d.get("name") or "")
        if name == "help":
            self._respond(data, he.CB_MESSAGE, he.help_payload(), ephemeral=True)
        elif name == "handoff":
            self._handoff_command(data, d, channel_id)
        elif name not in _SESSION_COMMANDS:
            self._respond(data, he.CB_MESSAGE, he.notice_payload("Unknown command", "", he.YELLOW), ephemeral=True)
        elif session_id is None:
            notice = he.notice_payload("Run this inside a handoff thread.", "", he.YELLOW)
            self._respond(data, he.CB_MESSAGE, notice, ephemeral=True)
        elif name in ("status", "usage", "swarm"):
            self._defer(data)
            self._finish(data, self._info_payload(name, session_id))
        elif name in _SETTINGS:
            self._setting_command(data, session_id, name, d)
        elif name == "goal":
            self._defer(data)
            self._finish(data, self._goal_command(session_id, d))
        elif name == "plan":
            self._plan_command(data, session_id, channel_id, d)
        elif name == "rename":
            self._rename_command(data, session_id, channel_id, record or {}, d)
        elif name == "stop":
            self._defer(data)
            self._stop_turn(data, session_id)
        else:  # release
            self._release(data, session_id, channel_id)

    def _handoff_command(self, data: dict, d: dict, channel_id: str) -> None:
        if channel_id != self.channel_id:
            notice = he.notice_payload("Use /handoff in the handoff channel", "", he.YELLOW)
            self._respond(data, he.CB_MESSAGE, notice, ephemeral=True)
            return
        self._defer(data, ephemeral=True)
        result = _act(str(he.option_value(d, "session") or ""), {"action": "handoff"})
        url = str((result.get("handoff") or {}).get("thread_url") or "")
        if result.get("ok") is True and url:
            payload = he.notice_payload("Handed off", url, he.GREEN)
        else:
            payload = he.notice_payload("Couldn't hand off", str(result.get("detail") or "Unknown error"), he.RED)
        self._finish(data, payload)

    def _info_payload(self, kind: str, session_id: str) -> dict:
        if kind == "usage":
            return _usage_now()
        meta = self._meta(session_id)
        if kind == "status":
            return he.status_payload(session_id, meta, self._goal(session_id))
        return he.swarm_payload(session_id, (meta or {}).get("swarm_workers"))

    def _picker_payload(self, session_id: str) -> dict:
        session = (self._meta(session_id) or {}).get("session") or {}
        return he.model_picker_payload(
            session_id,
            _models_now(),
            str(session.get("model") or ""),
            str(session.get("reasoning_effort") or "default"),
        )

    def _setting_command(self, data: dict, session_id: str, name: str, d: dict) -> None:
        option, action, key, label = _SETTINGS[name]
        value = he.option_value(d, option)
        if not value:
            self._defer(data, ephemeral=True)
            self._finish(data, self._picker_payload(session_id))
            return
        self._defer(data)
        result = _act(session_id, {"action": action, key: str(value)})
        self._finish(data, _switch_notice(label, str(value), result))

    def _goal_command(self, session_id: str, d: dict) -> dict:
        sub = he.subcommand(d)
        try:
            goals = _goals_module()
            if sub == "set":
                objective = str(he.option_value(d, "objective") or "").strip()
                if not objective:
                    return he.notice_payload("Goal objective is required", "", he.RED)
                goals.put_goal(session_id, _models_module().GoalSetRequest(objective=objective))
                return he.notice_payload("Goal set", objective, he.YELLOW)
            if sub == "status":
                goal = self._goal(session_id)
                if not goal:
                    return he.notice_payload("No goal set.", "", he.GREY)
                turns = goal.get("turns") or 0
                limit = goal.get("max_turns")
                text = f"Status · pass {turns}" + (f" / {limit}" if limit else "") + f" · {goal.get('status')}"
                return he.notice_payload(str(goal.get("objective") or "Goal"), text, he.BLURPLE)
            if sub == "pause":
                goals.pause_goal(session_id)
                return he.notice_payload("Goal paused", "", he.YELLOW)
            if sub == "resume":
                goals.resume_goal(session_id)
                return he.notice_payload("Goal resumed", "", he.GREEN)
            if sub == "clear":
                goals.clear_goal(session_id)
                return he.notice_payload("Goal cleared", "", he.GREY)
        except Exception as exc:
            detail = getattr(exc, "detail", None) or str(exc) or "Goal command failed"
            return he.notice_payload("Couldn't update the goal", str(detail), he.RED)
        return he.notice_payload("Unknown goal command", "", he.YELLOW)

    def _plan_command(self, data: dict, session_id: str, channel_id: str, d: dict) -> None:
        started = time.time()
        self._defer(data)
        content = plan_prompt(str(he.option_value(d, "task") or ""))
        action = {"action": "message", "content": content, "client_op_id": "discord-int-" + str(data["id"])}
        result = _act(session_id, action)
        if result.get("ok") is True:
            planning = he.notice_payload(
                "Planning…", "The session will propose a plan and wait for your go-ahead.", he.BLURPLE
            )
            self._finish(data, planning)
            self._start_live(session_id, channel_id, started)
        else:
            detail = str(result.get("detail") or "Unknown error")
            self._finish(data, he.notice_payload("Couldn't start planning", detail, he.RED))

    def _rename_command(self, data: dict, session_id: str, channel_id: str, record: dict, d: dict) -> None:
        title = str(he.option_value(d, "title") or "").strip()
        if not title:
            self._respond(data, he.CB_MESSAGE, he.notice_payload("Give the session a title.", "", he.YELLOW), ephemeral=True)
            return
        self._defer(data)
        result = _act(session_id, {"action": "rename", "content": title})
        if result.get("ok") is not True:
            detail = str(result.get("detail") or "Unknown error")
            self._finish(data, he.notice_payload("Couldn't rename the session", detail, he.RED))
            return
        old = str(record.get("thread_name") or session_id)
        note = ""
        try:
            self.rest.edit_channel(channel_id, {"name": title[:100]})
        except DiscordError:
            note = "\nThread name not changed: Discord limits renames"
        else:
            self.state.update(session_id, lambda current: {**current, "thread_name": title[:100]})
        self._finish(data, he.notice_payload("Session renamed", f"{old} → **{title}**{note}", he.GREEN))

    def _stop_turn(self, data: dict, session_id: str) -> None:
        result = _act(session_id, {"action": "cancel"})
        if result.get("ok") is True:
            self._end_live(session_id, he.notice_payload("Turn stopped", "", he.RED))
            self._finish(data, he.notice_payload("Turn stopped", "", he.RED))
        else:
            detail = str(result.get("detail") or "Unknown error")
            self._finish(data, he.notice_payload("Couldn't stop the turn", detail, he.RED))

    def _release(self, data: dict, session_id: str, channel_id: str) -> None:
        ended = he.notice_payload(
            "Handoff ended",
            "This thread no longer talks to the session. Use /handoff in the channel to start again.",
            he.GREY,
        )
        self._respond(data, he.CB_MESSAGE, ended)
        self._end_live(session_id, he.notice_payload("Handoff ended", "", he.GREY))
        self.stop_handoff(session_id)
        try:
            self.rest.edit_channel(channel_id, {"archived": True})
        except DiscordError as exc:
            LOG.info("could not archive handoff thread %s: %s", channel_id, exc)

    def _run_component(self, data: dict, channel_id: str, session_id: str | None, record: dict | None) -> None:
        d = data.get("data") or {}
        action, args = he.parse_custom_id(str(d.get("custom_id") or ""))
        values = [str(value) for value in d.get("values") or []]
        if session_id is None:
            gone = he.notice_payload("This thread is no longer handed off.", "", he.YELLOW)
            self._respond(data, he.CB_MESSAGE, gone, ephemeral=True)
        elif action == "page":
            self._page_component(data, session_id, record or {}, args)
        elif action in ("status", "usage", "swarm"):
            self._defer(data, ephemeral=True)
            self._finish(data, self._info_payload(action, session_id))
        elif action == "stop":
            self._defer(data)
            self._stop_turn(data, session_id)
        elif action in _SETTINGS:
            self._setting_component(data, session_id, channel_id, action, values)
        elif action == "inspect":
            self._inspect_component(data, session_id, values)
        elif action == "retry":
            self._retry_component(data, session_id, channel_id, args)
        else:  # pageno (disabled) and anything unknown
            self._respond(data, he.CB_DEFERRED_UPDATE)

    def _page_component(self, data: dict, session_id: str, record: dict, args: list[str]) -> None:
        try:
            index = int(args[0])
        except (IndexError, ValueError):
            index = 0
        message_id = str((data.get("message") or {}).get("id") or "")
        entry = (record.get("pages") or {}).get(message_id)
        if not entry:
            stale = he.notice_payload("This reply is too old to page — open it in the web app.", "", he.YELLOW)
            self._respond(data, he.CB_MESSAGE, stale, ephemeral=True)
            return
        page = he.reply_payload(
            session_id,
            entry["pages"],
            index,
            entry["fields"],
            goal_text=entry.get("goal_text"),
            error=entry.get("error", False),
        )
        self._respond(data, he.CB_UPDATE, page)

    def _setting_component(
        self, data: dict, session_id: str, channel_id: str, action: str, values: list[str]
    ) -> None:
        if not values:
            self._respond(data, he.CB_DEFERRED_UPDATE)
            return
        _, act, key, label = _SETTINGS[action]
        value = values[0]
        result = _act(session_id, {"action": act, key: value})
        self._respond(data, he.CB_UPDATE, _switch_notice(label, value, result))
        if result.get("ok") is True:
            text = f"{label} switched to `{value}`"
            self._post_payload(channel_id, he.notice_payload(text, "", he.GREEN), text)

    def _inspect_component(self, data: dict, session_id: str, values: list[str]) -> None:
        value = values[0] if values else ""
        workers = (self._meta(session_id) or {}).get("swarm_workers") or []
        worker = next((w for w in workers if str(w.get("id")) == value), None)
        if worker is None:
            gone = he.notice_payload("That subagent has finished and is no longer listed.", "", he.YELLOW)
            self._respond(data, he.CB_MESSAGE, gone, ephemeral=True)
        else:
            self._respond(data, he.CB_MESSAGE, he.worker_payload(worker), ephemeral=True)

    def _retry_component(self, data: dict, session_id: str, channel_id: str, args: list[str]) -> None:
        key = args[0] if args else ""
        taken: dict[str, str] = {}

        def take(record: dict) -> dict | None:
            failed = dict(record.get("failed") or {})
            if key not in failed:
                return None
            taken["text"] = str(failed.pop(key))
            record["failed"] = failed
            return record

        self.state.update(session_id, take)
        text = taken.get("text")
        if text is None:
            self._respond(data, he.CB_MESSAGE, he.notice_payload("Nothing to retry.", "", he.YELLOW), ephemeral=True)
            return
        self._respond(data, he.CB_UPDATE, he.notice_payload("Retrying…", "", he.BLURPLE))
        self._relay_pool.submit(self._relay, session_id, channel_id, key + "-retry", text)

    def shutdown(self) -> None:
        self.stop()
        self._relay_pool.shutdown(wait=False, cancel_futures=True)
        self._post_pool.shutdown(wait=False, cancel_futures=True)
        self._interaction_pool.shutdown(wait=False, cancel_futures=True)


def _start_result(record: dict, already: bool) -> dict:
    return {
        "thread_id": str(record.get("thread_id", "")),
        "thread_name": str(record.get("thread_name", "")),
        "thread_url": str(record.get("thread_url", "")),
        "channel_name": str(record.get("channel_name", "")),
        "guild_name": str(record.get("guild_name", "")),
        "already": bool(already),
    }


# Compatibility listener ----------------------------------------------------


class _ListenerHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    @property
    def bridge(self) -> Bridge:
        return self.server.handoff  # type: ignore[attr-defined]

    def log_message(self, _format: str, *_args) -> None:
        return

    def _send_json(self, status: int, value: dict) -> None:
        body = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise HandoffError(400, "invalid Content-Length") from exc
        if length < 0 or length > MAX_HTTP_BODY:
            raise HandoffError(400, "request body too large")
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError) as exc:
            raise HandoffError(400, "invalid JSON body") from exc
        if not isinstance(value, dict):
            raise HandoffError(400, "JSON body must be an object")
        return value

    def _dispatch(self, method: str) -> None:
        path = urlsplit(self.path).path
        try:
            if method == "GET" and path == "/health":
                self._send_json(200, {"status": "ok", "gateway_connected": self.bridge.gateway_connected()})
            elif method == "GET" and path == "/handoff/status":
                self._send_json(200, self.bridge.status())
            elif method == "POST" and path == "/handoff/start":
                body = self._read_body()
                result = self.bridge.start_handoff(body.get("session_id"), body.get("label", ""))
                self._send_json(200, {"ok": True, **result})
            elif method == "POST" and path == "/handoff/post":
                body = self._read_body()
                self.bridge.queue_post(
                    body.get("session_id"),
                    body.get("text", ""),
                    status=body.get("status"),
                    duration_ms=body.get("duration_ms"),
                    error=body.get("error"),
                )
                self._send_json(202, {"ok": True, "queued": True})
            elif method == "POST" and path == "/handoff/stop":
                body = self._read_body()
                self._send_json(200, self.bridge.stop_handoff(body.get("session_id")))
            else:
                self._send_json(404, {"ok": False, "error": "not found"})
        except HandoffError as exc:
            self._send_json(exc.status, {"ok": False, "error": exc.message})
        except Exception:
            LOG.exception("handoff listener request failed: %s %s", method, path)
            self._send_json(500, {"ok": False, "error": "internal error"})

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")


def start_compat_listener(bridge: Bridge, port: int) -> ThreadingHTTPServer | None:
    """Serve the loopback hook API on a daemon thread.  Returns None if the port is taken."""
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), _ListenerHandler)
    except OSError:
        LOG.error("handoff compat listener could not bind 127.0.0.1:%d; continuing without it", port, exc_info=True)
        return None
    server.handoff = bridge  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, name="handoff-listener", daemon=True).start()
    LOG.info("handoff compat listener on 127.0.0.1:%d", server.server_address[1])
    return server


# Process-wide lifecycle ----------------------------------------------------

_bridge: Bridge | None = None
_bridge_lock = threading.Lock()
_listener: ThreadingHTTPServer | None = None


def get_bridge() -> Bridge:
    global _bridge
    with _bridge_lock:
        if _bridge is None:
            _bridge = Bridge()
        return _bridge


def start_handoff(session_id, label="") -> dict:
    return get_bridge().start_handoff(session_id, label)


def ensure_log_handler() -> None:
    """Give the jcode.handoff logger an INFO handler so journald sees INFO lines.

    uvicorn leaves this logger without handlers, so without this only WARNING and
    above reach the root lastResort handler.  Propagation is turned off only when
    a handler is added, so records are never printed twice.
    """
    if LOG.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False


def start_services() -> None:
    """Start the gateway and the compat listener.  Called from the API lifespan."""
    global _listener
    ensure_log_handler()
    settings = load_settings()
    if not settings["enabled"]:
        LOG.info("handoff disabled by JCODE_HANDOFF_ENABLED=0")
        return
    bridge = get_bridge()
    bridge.start_gateway()
    bridge.start_live_loop()
    _listener = start_compat_listener(bridge, int(settings["port"]))


def stop_services() -> None:
    global _listener
    if _listener is not None:
        _listener.shutdown()
        _listener.server_close()
        _listener = None
    with _bridge_lock:
        bridge = _bridge
    if bridge is not None:
        bridge.shutdown()
