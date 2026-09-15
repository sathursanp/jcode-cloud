from __future__ import annotations

import hashlib
import logging
import os
import posixpath
import re
import sqlite3
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, StrictStr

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


class PageWrite(BaseModel):
    content: StrictStr
    expected_revision: StrictStr | None = None


@dataclass(frozen=True)
class _Page:
    path: str
    file: Path
    content: str
    title: str
    tags: list[str]


def _root() -> Path:
    return Path(settings.brain_dir).expanduser().resolve()


def _decode_path(raw: str) -> str:
    decoded = raw
    for _ in range(3):
        next_value = unquote(decoded)
        if next_value == decoded:
            break
        decoded = next_value
    if not decoded or "\x00" in decoded:
        raise HTTPException(status_code=400, detail="Invalid brain page path")
    return decoded.replace("\\", "/")


def _safe_path(raw: str) -> tuple[Path, str]:
    decoded = _decode_path(raw)
    relative = PurePosixPath(decoded)
    if relative.is_absolute() or ".." in relative.parts:
        raise HTTPException(status_code=400, detail="Brain page path escapes brain_dir")

    root = _root()
    candidate = (root / Path(*relative.parts)).resolve()
    try:
        normalized = candidate.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Brain page path escapes brain_dir") from exc
    return candidate, normalized.as_posix()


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
    for file in root.rglob("*.md"):
        if not file.is_file():
            continue
        try:
            relative = file.resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        pages.append((relative, file))
    return sorted(pages)


def _load_pages() -> list[_Page]:
    pages: list[_Page] = []
    for relative, file in _iter_page_files():
        content = file.read_text(encoding="utf-8")
        pages.append(_Page(relative, file, content, _title(content, relative), _tags(content)))
    return pages


def _page_payload(page: _Page, *, include_size: bool) -> dict[str, object]:
    stat = page.file.stat()
    result: dict[str, object] = {
        "path": page.path,
        "mtime": int(stat.st_mtime),
        "revision": _content_revision(page.content),
        "tags": page.tags,
        "title": page.title,
    }
    if include_size:
        result["size"] = stat.st_size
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

    for relative, file in files.items():
        mtime_ns = file.stat().st_mtime_ns
        if relative in stored and mtime_ns <= stored[relative]:
            continue
        content = file.read_text(encoding="utf-8")
        connection.execute("DELETE FROM brain_fts WHERE path = ?", (relative,))
        connection.execute(
            "INSERT INTO brain_fts(path, content, tags) VALUES (?, ?, ?)",
            (relative, content, " ".join(_tags(content))),
        )
        connection.execute(
            "INSERT INTO brain_meta(path, mtime_ns) VALUES (?, ?) "
            "ON CONFLICT(path) DO UPDATE SET mtime_ns = excluded.mtime_ns",
            (relative, mtime_ns),
        )
    connection.commit()


def _run_git_update(root: Path, relative: str) -> None:
    commands = (
        ["git", "add", "--", relative],
        ["git", "commit", "-m", f"brain: update {relative}"],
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
    candidate, relative = _page_path(path, must_exist=True)
    content = candidate.read_text(encoding="utf-8")
    page = _Page(relative, candidate, content, _title(content, relative), _tags(content))
    return _page_payload(page, include_size=False)


@router.put("/pages/{path:path}")
def write_page(path: str, payload: PageWrite) -> dict[str, object]:
    if len(payload.content.encode("utf-8")) > MAX_CONTENT_BYTES:
        raise HTTPException(status_code=413, detail="Brain page exceeds 1 MB")
    candidate, relative = _page_path(path, must_exist=False)
    with _WRITE_LOCK:
        if payload.expected_revision is not None:
            current_revision = (
                _content_revision(candidate.read_text(encoding="utf-8")) if candidate.is_file() else None
            )
            if current_revision != payload.expected_revision:
                raise HTTPException(status_code=409, detail="Page changed since it was loaded. Reload before saving.")

        candidate.parent.mkdir(parents=True, exist_ok=True)
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=candidate.parent, prefix=f".{candidate.name}.", delete=False
            ) as handle:
                temporary = handle.name
                handle.write(payload.content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, candidate)
            temporary = None
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass

        content = candidate.read_text(encoding="utf-8")
        page = _Page(relative, candidate, content, _title(content, relative), _tags(content))
        result = _page_payload(page, include_size=False)

    _run_git_update(_root(), relative)
    return result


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
    return [{"path": path, "snippet": str(snippet)[:160]} for path, snippet in rows]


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
