from __future__ import annotations

import hashlib
import errno
import fcntl
import json
import logging
import os
import posixpath
import re
import sqlite3
import stat
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, StrictBool, StrictStr

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/brain")
INDEX_PATH = "/home/ubuntu/.jcode/brain-index.sqlite3"
MAX_CONTENT_BYTES = 1_048_576
H1_RE = re.compile(r"(?m)^\s*#\s+(.+?)\s*$")
TAG_RE = re.compile(r"(?<![#\w])#([A-Za-z0-9][A-Za-z0-9_/-]*)")
WIKILINK_RE = re.compile(r"\[\[([^\]|]+?)(?:\|([^\]]+))?\]\]")
_WRITE_LOCK = threading.Lock()
FOLDER_MARKER = ".brain-folder"
FOLDER_MARKER_CONTENT = b"Brain managed empty folder.\n"
PROTECTED_FILES = {"index.md", "context.md", "agents.md", "settings.md", "docs/token-baseline.md"}


class PageWrite(BaseModel):
    content: StrictStr
    expected_revision: StrictStr | None = None


class RevisionWrite(BaseModel):
    expected_revision: StrictStr


class PermanentDelete(RevisionWrite):
    confirmed: StrictBool = False


@dataclass(frozen=True)
class _Page:
    path: str
    file: Path
    content: str
    title: str
    tags: list[str]
    metadata: os.stat_result | None = None


def _root() -> Path:
    return Path(settings.brain_dir).expanduser().resolve()


def _decode_path(raw: str) -> str:
    decoded = raw
    for _ in range(3):
        next_value = unquote(decoded)
        if next_value == decoded:
            break
        decoded = next_value
    if not decoded or any(ord(char) < 32 for char in decoded) or "%" in decoded:
        raise HTTPException(status_code=400, detail="Invalid brain page path")
    return decoded.replace("\\", "/")


def _safe_path(raw: str) -> tuple[Path, str]:
    decoded = _decode_path(raw)
    relative = PurePosixPath(decoded)
    if relative.is_absolute() or any(part.startswith(".") or ":" in part for part in relative.parts):
        raise HTTPException(status_code=400, detail="Brain page path escapes brain_dir")

    root = _root()
    if not relative.parts:
        raise HTTPException(status_code=400, detail="Invalid brain path")
    candidate = root
    for part in relative.parts:
        candidate = candidate / part
        try:
            metadata = candidate.lstat()
        except FileNotFoundError:
            continue
        except NotADirectoryError as exc:
            raise HTTPException(status_code=400, detail="Brain links and non-directory parents are not allowed") from exc
        if stat.S_ISLNK(metadata.st_mode) or (stat.S_ISREG(metadata.st_mode) and metadata.st_nlink != 1):
            raise HTTPException(status_code=400, detail="Brain links are not allowed")
    return candidate, relative.as_posix()


def _protected(relative: str) -> bool:
    lowered = relative.casefold()
    return not relative or lowered in PROTECTED_FILES or lowered.split("/", 1)[0] in {"rules", "agents"}


def _allow_delete(relative: str) -> None:
    if _protected(relative):
        raise HTTPException(status_code=403, detail="Protected Brain paths cannot be deleted. Editing is allowed.")


def _filesystem_error(exc: OSError) -> HTTPException:
    if exc.errno == errno.ENOENT:
        return HTTPException(status_code=404, detail="Brain path not found")
    if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
        return HTTPException(status_code=400, detail="Brain links and non-directory parents are not allowed")
    if exc.errno in {errno.EEXIST, errno.ENOTEMPTY, errno.EISDIR}:
        return HTTPException(status_code=409, detail="Brain path already exists or folder is not empty")
    logger.warning("Brain filesystem operation failed: %s", exc)
    return HTTPException(status_code=500, detail="Brain filesystem operation failed. Refresh before retrying.")


@contextmanager
def _directory_fd(relative: str = "", *, create: bool = False):
    """Pin each directory so a replaced ancestor cannot redirect a filesystem operation."""
    descriptors: list[int] = []
    try:
        descriptors.append(os.open(_root(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW))
        for part in relative.split("/") if relative else []:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=descriptors[-1])
                except FileExistsError:
                    pass
            descriptors.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptors[-1]))
        yield descriptors[-1]
    except OSError as exc:
        raise _filesystem_error(exc) from exc
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


@contextmanager
def _mutation():
    # ponytail: one root lock serializes revision checks and mutations, split only if throughput matters.
    with _WRITE_LOCK, _directory_fd() as root_fd:
        descriptor = os.open(".brain-write.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600, dir_fd=root_fd)
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise HTTPException(status_code=400, detail="Invalid Brain write lock")
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)


def _read_bytes_at(directory: int, name: str) -> tuple[bytes, os.stat_result]:
    try:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(descriptor, "rb") as handle:
            metadata = os.fstat(handle.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise HTTPException(status_code=400, detail="Brain links and special files are not allowed")
            if metadata.st_size > MAX_CONTENT_BYTES:
                raise HTTPException(status_code=413, detail="Brain page exceeds 1 MB")
            return handle.read(MAX_CONTENT_BYTES + 1), metadata
    except OSError as exc:
        raise _filesystem_error(exc) from exc


def _read_page(relative: str) -> _Page:
    with _directory_fd(posixpath.dirname(relative)) as directory:
        data, metadata = _read_bytes_at(directory, posixpath.basename(relative))
    try:
        content = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="Brain pages must be UTF-8 Markdown") from exc
    return _Page(relative, _root() / relative, content, _title(content, relative), _tags(content), metadata)


def _atomic_write(directory: int, name: str, content: bytes, *, exclusive: bool = False) -> None:
    temporary = f".brain-{uuid.uuid4().hex}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if exclusive:
            os.link(temporary, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
        else:
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


def _page_path(raw: str, *, must_exist: bool) -> tuple[Path, str]:
    candidate, relative = _safe_path(raw)
    if not relative.endswith(".md"):
        raise HTTPException(status_code=404, detail="Brain page not found")
    if must_exist and (not candidate.is_file()):
        raise HTTPException(status_code=404, detail="Brain page not found")
    return candidate, relative


def _clean_tag(value: str) -> str:
    return value.strip().strip("[],'\"").lstrip("#").strip()


def _frontmatter_tags(content: str) -> list[str]:
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    end = next((index for index, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
    if end is None:
        return []

    tags: list[str] = []
    in_tags = False
    for line in lines[1:end]:
        match = re.match(r"^\s*tags\s*:\s*(.*)$", line, re.IGNORECASE)
        if match:
            in_tags = True
            raw = match.group(1).strip()
            if raw:
                tags.extend(_clean_tag(item) for item in raw.strip("[]").split(","))
            continue
        if in_tags and (list_match := re.match(r"^\s*-\s+(.*)$", line)):
            tags.append(_clean_tag(list_match.group(1)))
        elif line.strip() and not line.startswith((" ", "\t")):
            in_tags = False
    return [tag for tag in tags if tag]


def _tags(content: str) -> list[str]:
    values = _frontmatter_tags(content) + [match.group(1) for match in TAG_RE.finditer(content)]
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        tag = _clean_tag(value)
        if tag and tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def _title(content: str, path: str) -> str:
    match = H1_RE.search(content)
    return (match.group(1).strip().rstrip("#").strip() if match else Path(path).name) or Path(path).name


def _content_revision(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _iter_page_files() -> list[tuple[str, Path]]:
    root = _root()
    if not root.is_dir():
        return []
    pages: list[tuple[str, Path]] = []
    for directory, folders, names in os.walk(root, followlinks=False):
        folders[:] = [name for name in folders if not name.startswith(".") and not (Path(directory) / name).is_symlink()]
        for name in names:
            if name.startswith(".") or not name.endswith(".md"):
                continue
            file = Path(directory) / name
            try:
                _, relative = _safe_path(file.relative_to(root).as_posix())
                if file.is_file():
                    pages.append((relative, file))
            except (HTTPException, OSError):
                continue
    return sorted(pages)


def _load_pages() -> list[_Page]:
    pages: list[_Page] = []
    for relative, file in _iter_page_files():
        try:
            pages.append(_read_page(relative))
        except HTTPException:
            continue
    return pages


def _page_payload(page: _Page, *, include_size: bool) -> dict[str, object]:
    metadata = page.metadata or page.file.stat()
    result: dict[str, object] = {
        "path": page.path,
        "mtime": int(metadata.st_mtime),
        "revision": _content_revision(page.content),
        "tags": page.tags,
        "title": page.title,
    }
    if include_size:
        result["size"] = metadata.st_size
    else:
        result["content"] = page.content
    return result


def _compact_snippet(content: str, start: int, end: int, limit: int = 160) -> str:
    left = max(0, start - limit // 2)
    right = min(len(content), max(end, start + 1) + limit // 2)
    snippet = " ".join(content[left:right].split())
    if left:
        snippet = "…" + snippet
    if right < len(content):
        snippet += "…"
    return snippet[:limit]


def _trim_snippet(s: str, limit: int = 160) -> str:
    """Cut a search snippet to ``limit`` chars without splitting a <mark>/</mark> tag."""
    trimmed = s[:limit]
    if trimmed.endswith(("<mark>", "</mark>")):
        return trimmed
    return re.sub(r"</?m?a?r?k?$", "", trimmed)


def _page_index() -> tuple[list[_Page], dict[str, _Page], dict[str, list[_Page]]]:
    pages = _load_pages()
    by_path = {page.path: page for page in pages}
    by_basename: dict[str, list[_Page]] = {}
    for page in pages:
        by_basename.setdefault(Path(page.path).stem, []).append(page)
    return pages, by_path, by_basename


def _resolve_link(source: str, target: str, by_path: dict[str, _Page], by_basename: dict[str, list[_Page]]) -> str | None:
    target = unquote(target.split("#", 1)[0].strip()).replace("\\", "/")
    while target.startswith("./"):
        target = target[2:]
    target = target.lstrip("/")
    if not target:
        return None

    candidates: list[str] = []
    parent = posixpath.dirname(source)
    if "/" in target:
        candidates.extend((target, posixpath.join(parent, target)))
    else:
        candidates.extend((posixpath.join(parent, target), target))
    for candidate in candidates:
        normalized = posixpath.normpath(candidate)
        if not normalized.endswith(".md"):
            normalized += ".md"
        if normalized in by_path:
            return normalized

    basename = Path(target).stem
    matches = by_basename.get(basename, [])
    return matches[0].path if len(matches) == 1 else None


def _index_connection() -> sqlite3.Connection:
    path = Path(INDEX_PATH).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE IF NOT EXISTS brain_meta (path TEXT PRIMARY KEY, mtime_ns INTEGER NOT NULL)")
    connection.execute("CREATE VIRTUAL TABLE IF NOT EXISTS brain_fts USING fts5(path, content, tags)")
    return connection


def _sync_index(connection: sqlite3.Connection) -> None:
    files = {relative: file for relative, file in _iter_page_files()}
    stored = dict(connection.execute("SELECT path, mtime_ns FROM brain_meta"))
    for relative in sorted(set(stored) - set(files)):
        connection.execute("DELETE FROM brain_fts WHERE path = ?", (relative,))
        connection.execute("DELETE FROM brain_meta WHERE path = ?", (relative,))

    for relative in files:
        try:
            page = _read_page(relative)
        except HTTPException:
            connection.execute("DELETE FROM brain_fts WHERE path = ?", (relative,))
            connection.execute("DELETE FROM brain_meta WHERE path = ?", (relative,))
            continue
        mtime_ns = page.metadata.st_mtime_ns
        if relative in stored and mtime_ns == stored[relative]:
            continue
        connection.execute("DELETE FROM brain_fts WHERE path = ?", (relative,))
        connection.execute(
            "INSERT INTO brain_fts(path, content, tags) VALUES (?, ?, ?)",
            (relative, page.content, " ".join(page.tags)),
        )
        connection.execute(
            "INSERT INTO brain_meta(path, mtime_ns) VALUES (?, ?) "
            "ON CONFLICT(path) DO UPDATE SET mtime_ns = excluded.mtime_ns",
            (relative, mtime_ns),
        )
    connection.commit()


def _run_git_update(root: Path, relative: str | list[str]) -> None:
    # --literal-pathspecs stops names like "*.md" or "[a].md" from matching sibling pages.
    # --only with explicit pathspecs keeps unrelated staged work out of the brain commit.
    paths = [relative] if isinstance(relative, str) else relative
    commands = (
        ["git", "--literal-pathspecs", "add", "--all", "--", *paths],
        ["git", "--literal-pathspecs", "commit", "--only", "-m", f"brain: update {paths[0]}", "--", *paths],
    )
    for command in commands:
        try:
            result = subprocess.run(
                command,
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("brain git command failed for %s: %s", relative, exc)
            continue
        if result.returncode != 0:
            logger.warning("brain git command failed for %s: %s", relative, result.stderr.strip())


@router.get("/pages")
def list_pages() -> list[dict[str, object]]:
    return [_page_payload(page, include_size=True) for page in _load_pages()]


@router.get("/pages/{path:path}")
def read_page(path: str) -> dict[str, object]:
    _, relative = _page_path(path, must_exist=True)
    return _page_payload(_read_page(relative), include_size=False)


def _save_page(path: str, payload: PageWrite, *, exclusive: bool) -> dict[str, object]:
    try:
        encoded = payload.content.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise HTTPException(status_code=400, detail="Brain pages must be UTF-8 Markdown") from exc
    if len(encoded) > MAX_CONTENT_BYTES:
        raise HTTPException(status_code=413, detail="Brain page exceeds 1 MB")
    with _mutation():
        _, relative = _page_path(path, must_exist=False)
        with _directory_fd(posixpath.dirname(relative), create=not exclusive) as directory:
            if payload.expected_revision is not None and not exclusive:
                try:
                    current_revision = _content_revision(_read_page(relative).content)
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise
                    current_revision = None
                if current_revision != payload.expected_revision:
                    raise HTTPException(status_code=409, detail="Page changed since it was loaded. Reload before saving.")
            _atomic_write(directory, posixpath.basename(relative), encoded, exclusive=exclusive)
        result = _page_payload(_read_page(relative), include_size=False)
        _run_git_update(_root(), relative)
        return result


@router.put("/pages/{path:path}")
def write_page(path: str, payload: PageWrite) -> dict[str, object]:
    return _save_page(path, payload, exclusive=False)


@router.post("/pages/{path:path}", status_code=201)
def create_page(path: str, payload: PageWrite) -> dict[str, object]:
    return _save_page(path, payload, exclusive=True)


def _folder_payload(relative: str, *, children: bool = False) -> dict[str, object]:
    with _directory_fd(relative) as directory:
        metadata = os.fstat(directory)
        entries = []
        nodes = []
        managed_marker = False
        for name in sorted(os.listdir(directory)):
            entry = os.stat(name, dir_fd=directory, follow_symlinks=False)
            entries.append((name, entry.st_ino, entry.st_mode, entry.st_nlink, entry.st_size, entry.st_mtime_ns))
            if name == FOLDER_MARKER:
                try:
                    managed_marker = _read_bytes_at(directory, name)[0] == FOLDER_MARKER_CONTENT
                except HTTPException:
                    pass
            if not children or name.startswith("."):
                continue
            child_path = posixpath.join(relative, name)
            try:
                _safe_path(child_path)
                if stat.S_ISDIR(entry.st_mode):
                    nodes.append(_folder_payload(child_path, children=True))
                elif stat.S_ISREG(entry.st_mode) and name.endswith(".md"):
                    node = _page_payload(_read_page(child_path), include_size=True)
                    node.update(kind="page", name=name, protected=_protected(child_path))
                    nodes.append(node)
            except HTTPException:
                continue
        revision = hashlib.sha256(json.dumps((metadata.st_ino, metadata.st_mtime_ns, entries)).encode()).hexdigest()
        return {
            "path": relative, "kind": "folder", "name": posixpath.basename(relative) or "Brain",
            "title": posixpath.basename(relative) or "Brain", "revision": revision,
            "protected": _protected(relative), "empty": not entries or (len(entries) == 1 and managed_marker),
            "children": sorted(nodes, key=lambda node: (node["kind"] != "folder", node["path"])),
        }


@router.get("/tree")
def tree() -> dict[str, object]:
    return _folder_payload("", children=True)


@router.post("/folders/{path:path}", status_code=201)
def create_folder(path: str) -> dict[str, object]:
    with _mutation():
        _, relative = _safe_path(path)
        with _directory_fd(posixpath.dirname(relative)) as parent:
            os.mkdir(posixpath.basename(relative), mode=0o700, dir_fd=parent)
            with _directory_fd(relative) as directory:
                _atomic_write(directory, FOLDER_MARKER, FOLDER_MARKER_CONTENT, exclusive=True)
        result = _folder_payload(relative)
        _run_git_update(_root(), posixpath.join(relative, FOLDER_MARKER))
        return result


@router.delete("/folders/{path:path}")
def delete_folder(path: str, payload: RevisionWrite) -> dict[str, object]:
    with _mutation():
        _, relative = _safe_path(path)
        _allow_delete(relative)
        folder = _folder_payload(relative)
        if folder["revision"] != payload.expected_revision:
            raise HTTPException(status_code=409, detail="Folder changed since it was loaded. Refresh before deleting.")
        if not folder["empty"]:
            raise HTTPException(status_code=409, detail="Only empty Brain folders can be deleted.")
        managed = False
        with _directory_fd(relative) as directory:
            if FOLDER_MARKER in os.listdir(directory):
                os.unlink(FOLDER_MARKER, dir_fd=directory)
                managed = True
        with _directory_fd(posixpath.dirname(relative)) as parent:
            os.rmdir(posixpath.basename(relative), dir_fd=parent)
        if managed:
            _run_git_update(_root(), posixpath.join(relative, FOLDER_MARKER))
        return {"path": relative, "deleted": True}


def _trash_path(item_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", item_id):
        raise HTTPException(status_code=400, detail="Invalid Brain trash identifier")
    return f".trash/{item_id}"


def _trash_record(item_id: str) -> tuple[dict[str, object], bytes]:
    relative = _trash_path(item_id)
    with _directory_fd(relative) as directory:
        metadata_bytes, _ = _read_bytes_at(directory, "metadata.json")
        content, metadata = _read_bytes_at(directory, "page.md")
    try:
        record = json.loads(metadata_bytes)
        _, original_path = _page_path(record["original_path"], must_exist=False)
        title = _title(content.decode("utf-8"), original_path)
        deleted_at = record["deleted_at"]
        if not isinstance(deleted_at, (int, float)):
            raise ValueError("Invalid deletion time")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid Brain trash metadata") from exc
    return {
        "id": item_id, "path": original_path, "original_path": original_path,
        "revision": hashlib.sha256(metadata_bytes + content).hexdigest(),
        "deleted_at": deleted_at, "title": title, "size": metadata.st_size,
    }, content


@router.delete("/pages/{path:path}")
def delete_page(path: str, payload: RevisionWrite) -> dict[str, object]:
    with _mutation():
        _, relative = _page_path(path, must_exist=True)
        _allow_delete(relative)
        if _content_revision(_read_page(relative).content) != payload.expected_revision:
            raise HTTPException(status_code=409, detail="Page changed since it was loaded. Reload before deleting.")
        item_id = uuid.uuid4().hex
        trash_path = _trash_path(item_id)
        with _directory_fd(".trash", create=True) as trash:
            os.mkdir(item_id, mode=0o700, dir_fd=trash)
        with _directory_fd(trash_path) as destination:
            metadata = json.dumps({"original_path": relative, "deleted_at": time.time()}).encode()
            _atomic_write(destination, "metadata.json", metadata, exclusive=True)
            with _directory_fd(posixpath.dirname(relative)) as source:
                os.rename(posixpath.basename(relative), "page.md", src_dir_fd=source, dst_dir_fd=destination)
                os.fsync(source)
            os.fsync(destination)
        result, _ = _trash_record(item_id)
        _run_git_update(_root(), [relative, f"{trash_path}/metadata.json", f"{trash_path}/page.md"])
        return result


@router.get("/trash")
def list_trash() -> list[dict[str, object]]:
    try:
        with _directory_fd(".trash") as directory:
            identifiers = os.listdir(directory)
    except HTTPException as exc:
        if exc.status_code == 404:
            return []
        raise
    result = []
    for item_id in identifiers:
        try:
            result.append(_trash_record(item_id)[0])
        except HTTPException:
            continue
    return sorted(result, key=lambda item: (item["deleted_at"], item["id"]), reverse=True)


def _remove_trash(item_id: str) -> None:
    with _directory_fd(_trash_path(item_id)) as directory:
        os.unlink("page.md", dir_fd=directory)
        os.unlink("metadata.json", dir_fd=directory)
        os.fsync(directory)
    with _directory_fd(".trash") as parent:
        os.rmdir(item_id, dir_fd=parent)
        os.fsync(parent)


@router.post("/trash/{item_id}/restore")
def restore_page(item_id: str, payload: RevisionWrite) -> dict[str, object]:
    with _mutation():
        record, content = _trash_record(item_id)
        if record["revision"] != payload.expected_revision:
            raise HTTPException(status_code=409, detail="Trash entry changed. Refresh before restoring.")
        relative = record["original_path"]
        with _directory_fd(posixpath.dirname(relative), create=True) as directory:
            _atomic_write(directory, posixpath.basename(relative), content, exclusive=True)
        _remove_trash(item_id)
        trash_path = _trash_path(item_id)
        result = _page_payload(_read_page(relative), include_size=False)
        _run_git_update(_root(), [relative, f"{trash_path}/metadata.json", f"{trash_path}/page.md"])
        return result


@router.delete("/trash/{item_id}")
def permanently_delete_page(item_id: str, payload: PermanentDelete) -> dict[str, object]:
    if not payload.confirmed:
        raise HTTPException(status_code=400, detail="Confirm permanent deletion explicitly.")
    with _mutation():
        record, _ = _trash_record(item_id)
        if record["revision"] != payload.expected_revision:
            raise HTTPException(status_code=409, detail="Trash entry changed. Refresh before deleting permanently.")
        _remove_trash(item_id)
        trash_path = _trash_path(item_id)
        _run_git_update(_root(), [f"{trash_path}/metadata.json", f"{trash_path}/page.md"])
        return {"id": item_id, "deleted": True}


@router.get("/search")
def search_pages(q: str = Query("")) -> list[dict[str, str]]:
    query = q.strip()
    if not query:
        return []
    connection = _index_connection()
    try:
        _sync_index(connection)
        rows = connection.execute(
            "SELECT path, snippet(brain_fts, 1, '<mark>', '</mark>', '…', 32) "
            "FROM brain_fts WHERE brain_fts MATCH ? ORDER BY rank LIMIT 20",
            (query,),
        ).fetchall()
    except sqlite3.OperationalError as exc:
        logger.warning("brain search query failed: %s", exc)
        return []
    finally:
        connection.close()
    return [{"path": path, "snippet": _trim_snippet(str(snippet))} for path, snippet in rows]


@router.get("/backlinks/{path:path}")
def backlinks(path: str) -> list[dict[str, str]]:
    _page_path(path, must_exist=True)
    target = _safe_path(path)[1]
    pages, by_path, by_basename = _page_index()
    result: list[dict[str, str]] = []
    for page in pages:
        for match in WIKILINK_RE.finditer(page.content):
            if _resolve_link(page.path, match.group(1), by_path, by_basename) == target:
                result.append({"path": page.path, "snippet": _compact_snippet(page.content, match.start(), match.end())})
                break
    return result


@router.get("/graph")
def graph() -> dict[str, list[dict[str, str]]]:
    pages, by_path, by_basename = _page_index()
    nodes = [{"id": page.path[:-3], "label": page.title} for page in pages]
    links: set[tuple[str, str]] = set()
    for page in pages:
        source = page.path[:-3]
        for match in WIKILINK_RE.finditer(page.content):
            target = _resolve_link(page.path, match.group(1), by_path, by_basename)
            if target:
                links.add((source, target[:-3]))
    return {
        "nodes": nodes,
        "links": [{"source": source, "target": target} for source, target in sorted(links)],
    }
