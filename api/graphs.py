from __future__ import annotations

import fcntl
import json
import os
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings


GRAPHS_DIR = settings.graphs_dir
CACHE_CONTROL = "public, max-age=300"
PROJECTS = ("jcode", "jcode-cloud", "telemetry", "clipton", "clearbooks")
JOBS_DIR = Path("/home/ubuntu/.jcode/graph-refresh/jobs")
RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "graph_refresh.py"
router = APIRouter(prefix="/graphs")
# ponytail: five allowlisted projects, one serial worker slot, no queue framework.
_WORKER_LOCK = threading.Lock()


def graph_names(graphs_dir: str | None = None) -> set[str]:
    try:
        return {
            entry.name[:-5]
            for entry in os.scandir(graphs_dir or GRAPHS_DIR)
            if entry.is_file(follow_symlinks=False)
            and entry.name.endswith(".json")
            and entry.name[:-5] in PROJECTS
        }
    except OSError:
        return set()


def graph_path(name: str, graphs_dir: str | None = None) -> str | None:
    if name not in graph_names(graphs_dir):
        return None
    return os.path.join(graphs_dir or GRAPHS_DIR, f"{name}.json")


def read_graph(name: str, graphs_dir: str | None = None) -> dict | None:
    path = graph_path(name, graphs_dir)
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _project(name: str) -> None:
    if name not in PROJECTS:
        raise HTTPException(status_code=404, detail="Unknown graph")


@contextmanager
def _job_lock(directory: Path, name: str):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / f"{name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _save_job(directory: Path, job: dict) -> None:
    fd, temporary = tempfile.mkstemp(prefix=".job-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(job, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, directory / f"{job['name']}.json")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _read_job(directory: Path, name: str) -> dict | None:
    try:
        job = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if job.get("status") in {"queued", "running"}:
        try:
            os.kill(job["owner_pid"], 0)
        except (ProcessLookupError, KeyError):
            job.update(status="failed", error="Rebuild interrupted by API restart", finished_at=time.time())
            _save_job(directory, job)
    return job


def _public_job(job: dict | None) -> dict | None:
    return {key: value for key, value in job.items() if key != "owner_pid"} if job else None


def _run_refresh(name: str) -> int:
    # Never forward client paths, inherited credentials, or a shell command.
    return subprocess.run(
        ["/usr/bin/python3", str(RUNNER), "--project", name],
        env={"HOME": "/home/ubuntu", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=1850,
        check=False,
    ).returncode


def _perform_job(directory: Path, job: dict) -> None:
    with _WORKER_LOCK:
        with _job_lock(directory, job["name"]):
            job.update(status="running", started_at=time.time())
            _save_job(directory, job)
        try:
            code = _run_refresh(job["name"])
            error = None if code == 0 else f"Rebuild failed (exit {code}). Last published graph kept."
        except (OSError, subprocess.SubprocessError):
            error = "Rebuild could not complete. Last published graph kept."
        with _job_lock(directory, job["name"]):
            job.update(status="failed" if error else "succeeded", error=error, finished_at=time.time())
            _save_job(directory, job)


@router.get("")
def catalog():
    available = graph_names()
    return JSONResponse(
        {"projects": [{"name": name, "available": name in available} for name in PROJECTS]},
        headers={"Cache-Control": "no-store"},
    )


@router.get("/{name}/job")
def job_status(name: str):
    _project(name)
    with _job_lock(Path(JOBS_DIR), name):
        job = _read_job(Path(JOBS_DIR), name)
    return JSONResponse({"job": _public_job(job)}, headers={"Cache-Control": "no-store"})


@router.post("/{name}/rebuild", status_code=202)
def rebuild(name: str):
    _project(name)
    directory = Path(JOBS_DIR)
    with _job_lock(directory, name):
        job = _read_job(directory, name)
        if job and job["status"] in {"queued", "running"}:
            return JSONResponse({"job": _public_job(job)}, status_code=202, headers={"Cache-Control": "no-store"})
        job = {
            "id": uuid.uuid4().hex, "name": name, "status": "queued", "owner_pid": os.getpid(),
            "created_at": time.time(), "started_at": None, "finished_at": None, "error": None,
        }
        _save_job(directory, job)
    threading.Thread(target=_perform_job, args=(directory, dict(job)), daemon=True).start()
    return JSONResponse({"job": _public_job(job)}, status_code=202, headers={"Cache-Control": "no-store"})


@router.get("/{name}")
def get_graph(name: str, request: Request):
    _project(name)
    path = graph_path(name)
    if path is None:
        raise HTTPException(status_code=404, detail="Graph not published yet")
    return FileResponse(
        path, media_type="application/json",
        headers={"Cache-Control": "no-store" if request.query_params.get("refresh") == "1" else CACHE_CONTROL},
    )
