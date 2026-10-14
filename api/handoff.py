"""Discord handoff for jcode sessions, run inside the jcode API process.

A handoff owns one public Discord thread per session.  Messages posted in that
thread are delivered to the session in-process through
``sessions.perform_session_action``.  Messages beginning with ``!`` and empty
messages are not delivered, so they can talk to the bot without reaching the
session.

The turn-end hook posts replies through a loopback-only compatibility listener
(``/handoff/post`` on 127.0.0.1, default port 8090).  The Discord gateway runs
on one daemon thread.  Everything is stdlib only.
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
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

try:
    from . import config as _config
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import config as _config

LOG = logging.getLogger("jcode.handoff")
GATEWAY_INTENTS = 37377
MESSAGE_LIMIT = 2000
MAX_HTTP_BODY = 4 * 1024 * 1024
THREAD_NAME_LIMIT = 100
THREAD_LOOKUP_TIMEOUT = 3.0
RELAY_ATTEMPTS = 3
SESSION_ID_PATTERN = re.compile(r"session_[A-Za-z0-9_-]+")
GATEWAY_RESUME_QUERY = "v=10&encoding=json"


class HandoffError(RuntimeError):
    """A handoff failure that carries the HTTP status to report."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class DiscordError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        discord_message: str | None = None,
        timeout: bool = False,
    ):
        super().__init__(message)
        self.status = status
        self.discord_message = discord_message
        self.timeout = timeout


def _sessions_module():
    # Imported lazily: sessions imports this module at load time.
    try:
        from . import sessions
    except ImportError:  # pragma: no cover - supports `cd api` local imports
        import sessions
    return sessions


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
        "stream_url": base.handoff_stream_url,
        "stream_name": base.handoff_stream_name,
        "start_timeout": base.handoff_start_timeout,
        "network_timeout": base.handoff_network_timeout,
        "no_gateway": base.handoff_no_gateway,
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

    def request(self, method: str, path: str, payload: dict | None = None, timeout: float | None = None) -> dict:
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
            try:
                parsed = json.loads(raw.decode("utf-8")) if raw else {}
                if isinstance(parsed, dict) and parsed.get("message"):
                    discord_message = str(parsed["message"])
            except (UnicodeDecodeError, ValueError):
                discord_message = None
            raise DiscordError(
                "Discord HTTP %d" % response.status,
                status=response.status,
                discord_message=discord_message,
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

    def post_message(self, channel_id: str, content: str) -> dict:
        return self.request("POST", "/channels/%s/messages" % channel_id, {"content": content})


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
        self._place_names: dict[str, str] | None = None
        self._session_locks: dict[str, threading.Lock] = {}
        self._session_locks_guard = threading.Lock()
        self.gateway_thread: threading.Thread | None = None
        self._relay_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="handoff-relay")
        self._post_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="handoff-post")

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
            self._post_pool.submit(
                self._post_text,
                record["thread_id"],
                "Jcode handoff: %s\nSession: %s\n"
                "Reply here to send text to the session.\n"
                "Messages beginning with ! stay in Discord and are not injected." % (label or session_id, session_id),
            )
            return _start_result(record, already=False)

    def stop_handoff(self, session_id) -> dict:
        session_id = _validate_session_id(session_id)
        return {"ok": True, "stopped": self.state.remove(session_id)}

    def queue_post(self, session_id, text) -> None:
        """Queue a reply for the handoff thread.  Raises HandoffError if there is no handoff."""
        session_id = _validate_session_id(session_id)
        text = str(text or "")
        if not text.strip():
            raise HandoffError(400, "text is required")
        record = self.state.get(session_id)
        if record is None:
            raise HandoffError(404, "no active handoff")
        self._post_pool.submit(self._post_text, str(record.get("thread_id", "")), text)

    def _post_text(self, thread_id: str, text: str) -> bool:
        for chunk in split_discord_text(text):
            try:
                self.rest.post_message(thread_id, chunk)
            except DiscordError as exc:
                LOG.warning("handoff post to thread %s failed: %s", thread_id, exc)
                return False
        return True

    # Inbound relay ------------------------------------------------------

    def _relay(self, session_id: str, thread_id: str, message_id: str, text: str) -> None:
        last_reason = "unknown"
        for attempt in range(RELAY_ATTEMPTS):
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
                    return
                last_reason = str(result.get("detail") or "session rejected the message") if isinstance(result, dict) else "session rejected the message"
                LOG.warning("inbound relay failed (attempt %d): %s", attempt + 1, last_reason)
            if attempt < RELAY_ATTEMPTS - 1:
                time.sleep(self.relay_backoff * (attempt + 1))
        LOG.error("inbound relay gave up for %s: %s", session_id, last_reason)
        self._post_text(thread_id, "[handoff] Unable to deliver that message (%s)" % last_reason)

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

    def _handle_message_create(self, data: dict) -> None:
        if not isinstance(data, dict):
            return
        author = data.get("author") or {}
        if isinstance(author, dict) and author.get("bot"):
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
        record = None
        session_id = ""
        for candidate_session_id, candidate in self.state.snapshot().items():
            if str(candidate.get("thread_id", "")) == channel_id:
                session_id = candidate_session_id
                record = candidate
                break
        if record is None:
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
        self._resume_url = _resume_url(str(data.get("resume_gateway_url") or ""), self.gateway_url)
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
                    stream_url = str(self.settings.get("stream_url") or "")
                    if stream_url:
                        # Discord shows a presence with a stream URL as STREAMING.
                        client.send_json({
                            "op": 3,
                            "d": {
                                "activities": [{
                                    "name": str(self.settings.get("stream_name") or "jcode"),
                                    "type": 1,
                                    "url": stream_url,
                                }],
                                "status": "online",
                                "afk": False,
                                "since": None,
                            },
                        })
                elif event_name == "RESUMED":
                    self._set_gateway_connected(True)
                    LOG.info("gateway RESUMED")
                elif event_name == "MESSAGE_CREATE":
                    self._handle_message_create(data)
        return client

    def stop(self) -> None:
        self.stop_event.set()
        with self._gateway_socket_lock:
            client = self._gateway_socket
        if client is not None:
            client.close()
        self._set_gateway_connected(False)

    def shutdown(self) -> None:
        self.stop()
        self._relay_pool.shutdown(wait=False, cancel_futures=True)
        self._post_pool.shutdown(wait=False, cancel_futures=True)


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
                self.bridge.queue_post(body.get("session_id"), body.get("text", ""))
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
