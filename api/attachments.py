from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import stat
import time
import unicodedata
import uuid
from contextlib import asynccontextmanager, contextmanager, suppress
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartException, MultiPartParser

try:
    from . import sessions
    from .models import MAX_ATTACHMENT_COUNT, MAX_IMAGE_BYTES, MAX_IMAGE_COUNT, MAX_TOTAL_IMAGE_BYTES, image_mime_type
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import sessions
    from models import MAX_ATTACHMENT_COUNT, MAX_IMAGE_BYTES, MAX_IMAGE_COUNT, MAX_TOTAL_IMAGE_BYTES, image_mime_type


@asynccontextmanager
async def lifespan(app):
    await run_in_threadpool(cleanup_pending)
    task = asyncio.create_task(_cleanup_loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


router = APIRouter(lifespan=lifespan)
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_MESSAGE_BYTES = 100 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024
CHUNK_BYTES = 64 * 1024
PENDING_TTL_SECONDS = 24 * 60 * 60
CLEANUP_INTERVAL_SECONDS = 60 * 60
PUBLIC_KEYS = ("id", "name", "size", "mime_type", "state")
ID_PATTERN = r"attachment_[a-f0-9]{32}"
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _root() -> Path:
    return Path(os.environ.get("JCODE_ATTACHMENTS_DIR", "/home/ubuntu/.jcode/attachments")).absolute()


def _validate_session(session_id: str) -> None:
    if len(session_id) > 256 or not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
        raise HTTPException(400, "Invalid session id")
    try:
        info = (Path(sessions.SESSIONS_DIR) / f"{session_id}.json").lstat()
    except FileNotFoundError as exc:
        raise HTTPException(404, "Session not found") from exc
    if not stat.S_ISREG(info.st_mode):
        raise HTTPException(403, "Unsafe session file")


@contextmanager
def _store(session_id: str | None = None, *, create: bool = False):
    # Open each directory relative to its parent, never following a symlink.
    root = _root()
    fd = os.open("/", DIR_FLAGS)
    try:
        parts = (*root.parts[1:], *((session_id,) if session_id else ()))
        for index, part in enumerate(parts):
            if part in {".", ".."}:
                raise HTTPException(403, "Unsafe attachment storage")
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            next_fd = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = next_fd
            if index >= len(root.parts) - 2:
                if os.fstat(fd).st_uid != os.geteuid():
                    raise HTTPException(403, "Unsafe attachment storage")
                os.fchmod(fd, 0o700)
        yield fd
    except OSError as exc:
        if isinstance(exc, FileNotFoundError):
            raise
        raise HTTPException(403, "Unsafe attachment storage") from exc
    finally:
        os.close(fd)


def _open_file(directory: int, name: str):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid():
        os.close(fd)
        raise HTTPException(403, "Unsafe attachment file")
    return os.fdopen(fd, "rb")


def _load_record(directory: int, attachment_id: str, session_id: str) -> dict:
    if not re.fullmatch(ID_PATTERN, attachment_id):
        raise HTTPException(400, "Invalid attachment id")
    try:
        with _open_file(directory, f"{attachment_id}.json") as source:
            record = json.loads(source.read(8192))
    except FileNotFoundError as exc:
        raise HTTPException(404, "Attachment not found") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(403, "Unsafe attachment metadata") from exc
    if not isinstance(record, dict) or record.get("id") != attachment_id or record.get("session_id") != session_id:
        raise HTTPException(404, "Attachment not found")
    if record.get("state") not in {"pending", "sent"} or not isinstance(record.get("size"), int) or not 0 <= record["size"] <= MAX_FILE_BYTES:
        raise HTTPException(403, "Unsafe attachment metadata")
    return record


def _save_record(directory: int, record: dict) -> None:
    temporary = f".meta-{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as target:
            json.dump(record, target, ensure_ascii=False)
        os.replace(temporary, f"{record['id']}.json", src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


def _public(record: dict) -> dict:
    return {key: record[key] for key in PUBLIC_KEYS}


def _safe_name(name: str | None) -> str:
    name = (name or "file").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if not unicodedata.category(char).startswith("C"))
    return name.strip(" .")[:180] or "file"


def _data_name(record: dict) -> str:
    suffix = Path(record["name"]).suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,16}", suffix):
        suffix = ".bin"
    return f"{record['id']}.file{suffix}"


def _open_blob(directory: int, record: dict):
    try:
        source = _open_file(directory, _data_name(record))
    except FileNotFoundError as exc:
        raise HTTPException(404, "Attachment not found") from exc
    except OSError as exc:
        raise HTTPException(403, "Unsafe attachment file") from exc
    if os.fstat(source.fileno()).st_size != record["size"]:
        source.close()
        raise HTTPException(403, "Attachment size does not match metadata")
    return source


class _UploadLimitError(MultiPartException):
    pass


class _BoundedMultipartParser(MultiPartParser):
    def __init__(self, headers, stream):
        super().__init__(headers, stream, max_files=1, max_fields=0)
        self.file_bytes = 0
        self.header_bytes = 0
        self.ended = False
        self.prefix = b""

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        self.file_bytes += end - start
        self.prefix += data[start:min(end, start + 12 - len(self.prefix))]
        declared = self._current_part.file.content_type if self._current_part.file else ""
        if (image_mime_type(self.prefix) or declared in {"image/jpeg", "image/png", "image/webp"}) and self.file_bytes > MAX_IMAGE_BYTES:
            raise _UploadLimitError("Image exceeds the 4 MiB limit")
        if self.file_bytes > MAX_FILE_BYTES:
            raise _UploadLimitError("File exceeds the 25 MiB limit")
        super().on_part_data(data, start, end)

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        self.header_bytes += end - start
        if self.header_bytes > 8192:
            raise _UploadLimitError("Multipart headers are too large")
        super().on_header_field(data, start, end)

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        self.header_bytes += end - start
        if self.header_bytes > 8192:
            raise _UploadLimitError("Multipart headers are too large")
        super().on_header_value(data, start, end)

    def on_headers_finished(self) -> None:
        super().on_headers_finished()
        if self._current_part.field_name != "file":
            raise MultiPartException("Expected one multipart file field named file")

    def on_end(self) -> None:
        self.ended = True


async def _bounded_body(request: Request):
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_FILE_BYTES + MULTIPART_OVERHEAD_BYTES:
            raise _UploadLimitError("Upload body exceeds the 25 MiB file limit")
        for offset in range(0, len(chunk), CHUNK_BYTES):
            yield chunk[offset:offset + CHUNK_BYTES]


def _persist_upload(session_id: str, upload) -> dict:
    attachment_id = f"attachment_{uuid.uuid4().hex}"
    mime_type = (upload.content_type or "application/octet-stream").split(";", 1)[0].strip().lower()
    if not re.fullmatch(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+", mime_type) or len(mime_type) > 127:
        mime_type = "application/octet-stream"
    prefix = upload.file.read(12)
    upload.file.seek(0)
    detected = image_mime_type(prefix)
    if mime_type in {"image/jpeg", "image/png", "image/webp"} and detected != mime_type:
        raise HTTPException(422, "Image signature does not match its supported MIME type")
    if detected:
        mime_type = detected
        if upload.size > MAX_IMAGE_BYTES:
            raise HTTPException(413, "Image exceeds the 4 MiB limit")
    record = {
        "id": attachment_id, "session_id": session_id,
        "name": _safe_name(upload.filename), "size": 0,
        "mime_type": mime_type, "state": "pending", "created_at": time.time(),
    }
    with _store(session_id, create=True) as directory:
        try:
            fd = os.open(_data_name(record), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            with os.fdopen(fd, "wb") as target:
                while chunk := upload.file.read(CHUNK_BYTES):
                    record["size"] += len(chunk)
                    if record["size"] > MAX_FILE_BYTES:
                        raise HTTPException(413, "File exceeds the 25 MiB limit")
                    target.write(chunk)
            _save_record(directory, record)
        except BaseException:
            with suppress(FileNotFoundError):
                os.unlink(_data_name(record), dir_fd=directory)
            raise
    return _public(record)


@router.post("/sessions/{session_id}/attachments", status_code=201)
async def upload_attachment(session_id: str, request: Request):
    _validate_session(session_id)
    content_type, options = parse_options_header(request.headers.get("content-type", ""))
    if content_type != b"multipart/form-data" or not options.get(b"boundary") or len(options[b"boundary"]) > 256:
        raise HTTPException(400, "Expected multipart/form-data with a valid boundary")
    length = request.headers.get("content-length")
    if length is not None:
        try:
            body_size = int(length)
        except ValueError as exc:
            raise HTTPException(400, "Invalid Content-Length") from exc
        if body_size < 0:
            raise HTTPException(400, "Invalid Content-Length")
        if body_size > MAX_FILE_BYTES + MULTIPART_OVERHEAD_BYTES:
            raise HTTPException(413, "Upload body exceeds the 25 MiB file limit")
    parser = _BoundedMultipartParser(request.headers, _bounded_body(request))
    try:
        form = await parser.parse()
        if not parser.ended or len(form) != 1 or "file" not in form:
            raise HTTPException(400, "Incomplete multipart file upload")
        return await run_in_threadpool(_persist_upload, session_id, form["file"])
    except _UploadLimitError as exc:
        raise HTTPException(413, exc.message) from exc
    except (MultiPartException, MultipartParseError) as exc:
        raise HTTPException(400, "Invalid multipart file upload") from exc
    finally:
        for file in parser._files_to_close_on_error:
            file.close()


@router.get("/sessions/{session_id}/attachments")
def list_attachments(session_id: str):
    _validate_session(session_id)
    records = []
    try:
        with _store(session_id) as directory:
            for name in sorted(os.listdir(directory)):
                if re.fullmatch(ID_PATTERN + r"\.json", name):
                    record = _load_record(directory, name[:-5], session_id)
                    if record["state"] == "sent":
                        records.append(_public(record))
    except FileNotFoundError:
        pass
    return {"attachments": records}


@router.get("/sessions/{session_id}/attachments/{attachment_id}/download")
def download_attachment(session_id: str, attachment_id: str):
    _validate_session(session_id)
    try:
        with _store(session_id) as directory:
            record = _load_record(directory, attachment_id, session_id)
            source = _open_blob(directory, record)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Attachment not found") from exc

    def chunks():
        try:
            while chunk := source.read(CHUNK_BYTES):
                yield chunk
        finally:
            source.close()

    return StreamingResponse(chunks(), media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(_safe_name(record["name"]), safe=""),
        "Content-Length": str(record["size"]), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    })


@router.get("/sessions/{session_id}/attachments/{attachment_id}/inline")
def inline_attachment(session_id: str, attachment_id: str):
    """Serve an image attachment for <img>/AsyncImage; other files keep the download route."""
    _validate_session(session_id)
    try:
        with _store(session_id) as directory:
            record = _load_record(directory, attachment_id, session_id)
            mime_type = str(record.get("mime_type") or "")
            if mime_type not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
                raise HTTPException(415, "Attachment is not an inline image")
            source = _open_blob(directory, record)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Attachment not found") from exc

    def chunks():
        try:
            while chunk := source.read(CHUNK_BYTES):
                yield chunk
        finally:
            source.close()

    return StreamingResponse(chunks(), media_type=mime_type, headers={
        "Content-Disposition": "inline", "Content-Length": str(record["size"]),
        "Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff",
    })


def _delete_record(directory: int, record: dict) -> None:
    # unlink never follows a symlink. Only generated ID names can be removed.
    with suppress(FileNotFoundError):
        os.unlink(_data_name(record), dir_fd=directory)
    os.unlink(f"{record['id']}.json", dir_fd=directory)


@router.delete("/sessions/{session_id}/attachments/{attachment_id}")
def delete_attachment(session_id: str, attachment_id: str, confirmed: bool = False):
    _validate_session(session_id)
    if not confirmed:
        raise HTTPException(400, "Attachment deletion requires confirmed=true")
    with sessions._get_session_dispatch_lock(session_id):
        try:
            with _store(session_id) as directory:
                record = _load_record(directory, attachment_id, session_id)
                _delete_record(directory, record)
        except FileNotFoundError as exc:
            raise HTTPException(404, "Attachment not found") from exc
    return {"ok": True}


def resolve_message(session_id: str, content: str, attachment_ids: list[str], images: list[tuple[str, str]]):
    _validate_session(session_id)
    if len(attachment_ids) + len(images) > MAX_ATTACHMENT_COUNT or len(set(attachment_ids)) != len(attachment_ids):
        raise HTTPException(422, "At most 10 unique attachments may be sent")
    image_bytes = sum(len(base64.b64decode(data)) for _, data in images)
    total_bytes = image_bytes
    combined_images = list(images)
    records, references = [], []
    try:
        with _store(session_id) as directory:
            for attachment_id in attachment_ids:
                record = _load_record(directory, attachment_id, session_id)
                if record["state"] == "pending" and record["created_at"] <= time.time() - PENDING_TTL_SECONDS:
                    raise HTTPException(410, "Pending attachment expired, upload it again")
                total_bytes += record["size"]
                if total_bytes > MAX_MESSAGE_BYTES:
                    raise HTTPException(422, "Combined attachments exceed the 100 MiB message limit")
                with _open_blob(directory, record) as source:
                    detected = image_mime_type(source.read(12))
                    if detected:
                        if record["size"] > MAX_IMAGE_BYTES:
                            raise HTTPException(422, "Image exceeds the 4 MiB limit")
                        image_bytes += record["size"]
                        if image_bytes > MAX_TOTAL_IMAGE_BYTES or len(combined_images) >= MAX_IMAGE_COUNT:
                            raise HTTPException(422, "Images exceed the 12 MiB or 8 image limit")
                        source.seek(0)
                        data = source.read(MAX_IMAGE_BYTES + 1)
                        if len(data) != record["size"]:
                            raise HTTPException(403, "Attachment changed during read")
                        combined_images.append((detected, base64.b64encode(data).decode("ascii")))
                    elif record["mime_type"] in {"image/jpeg", "image/png", "image/webp"}:
                        raise HTTPException(422, "Image signature does not match its supported MIME type")
                path = str(_root() / session_id / _data_name(record))
                references.append(f"- {json.dumps(record['name'], ensure_ascii=False)} ({record['size']} bytes, {record['mime_type']})\n  Path: {path}")
                records.append(record)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Attachment not found") from exc
    text = content + ("\n\n" if content else "") + "Attached files (private local paths):\n" + "\n".join(references)
    return text, combined_images, records


def mark_sent(session_id: str, records: list[dict]) -> None:
    with _store(session_id) as directory:
        for record in records:
            if record["state"] == "pending":
                _save_record(directory, {**record, "state": "sent"})


def cleanup_pending(*, now: float | None = None) -> int:
    cutoff = (time.time() if now is None else now) - PENDING_TTL_SECONDS
    removed = 0
    try:
        with _store() as root:
            session_ids = [name for name in os.listdir(root) if re.fullmatch(r"session_[A-Za-z0-9_-]+", name)]
        for session_id in session_ids:
            lock = sessions._get_session_dispatch_lock(session_id)
            if not lock.acquire(blocking=False):
                continue
            try:
                with _store(session_id) as directory:
                    for name in os.listdir(directory):
                        if not re.fullmatch(ID_PATTERN + r"\.json", name):
                            continue
                        try:
                            record = _load_record(directory, name[:-5], session_id)
                            if record["state"] == "pending" and record["created_at"] <= cutoff:
                                _delete_record(directory, record)
                                removed += 1
                        except (HTTPException, KeyError, TypeError):
                            continue
            except (FileNotFoundError, HTTPException):
                continue
            finally:
                lock.release()
    except FileNotFoundError:
        pass
    return removed


async def _cleanup_loop() -> None:
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        try:
            await run_in_threadpool(cleanup_pending)
        except Exception:
            logging.getLogger(__name__).exception("Pending attachment cleanup failed")
