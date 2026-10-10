#!/usr/bin/env python3
"""Serial, AST-only graph refresh. Published graphs are never Graphify work files."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

PROJECTS = {
    "jcode": Path("repos/jcode"),
    "jcode-cloud": Path("jcode-ui-v2"),
    "telemetry": Path("repos/telemetry-platform"),
    "clipton": Path("repos/Clipton"),
    "clearbooks": Path("repos/ClearBooks"),
}


def carry_labels(previous: dict, current: dict) -> None:
    prior = {
        (node.get("id"), node.get("source_file")): node
        for node in previous.get("nodes", [])
        if isinstance(node, dict) and node.get("source_file")
    }
    for node in current.get("nodes", []):
        if not isinstance(node, dict) or not node.get("source_file"):
            continue
        old = prior.get((node.get("id"), node["source_file"]), {})
        directory = str(PurePosixPath(node["source_file"].replace("\\", "/")).parent)
        name = directory if directory != "." else "root"
        node["community_name"] = old.get("community_name") or name
        node["community"] = old.get(
            "community", int(hashlib.sha256(name.encode()).hexdigest()[:12], 16)
        )


def graphify_environment(home: Path, out: Path) -> dict[str, str]:
    return {
        "HOME": str(home),
        "PATH": f"{home}/.local/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "GRAPHIFY_OUT": str(out),
        "GRAPHIFY_MAX_WORKERS": "1",
        "GRAPHIFY_MAX_CONCURRENCY": "1",
    }


@contextmanager
def runner_lock(path: Path, timeout: float = 0):
    path = Path(path)
    lock_path = path / "lock" if path.is_dir() else path
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    with lock_path.open("a") as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Graph refresh lock busy: {lock_path}") from None
                time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def atomic_write(path: Path, payload: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            os.fchmod(handle.fileno(), mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def state_directory(home: Path, repo: Path) -> Path:
    key = hashlib.sha256(str(repo.resolve()).encode()).hexdigest()
    return home / ".jcode/graph-refresh" / key


def read_graph(path: Path) -> dict:
    graph = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list):
        raise ValueError(f"Invalid graph nodes: {path}")
    edges = graph.get("links", graph.get("edges"))
    if not isinstance(edges, list) or not all(isinstance(edge, dict) for edge in edges):
        raise ValueError(f"Invalid graph edges: {path}")
    for node in graph["nodes"]:
        if not isinstance(node, dict) or not isinstance(node.get("id"), (str, int)):
            raise ValueError(f"Invalid graph node: {path}")
        if node.get("source_file") is not None and not isinstance(node["source_file"], str):
            raise ValueError(f"Invalid graph source: {path}")
    return graph


def log(home: Path, message: str) -> None:
    print(message, file=sys.stderr, flush=True)
    try:
        path = home / ".jcode/graph-refresh.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{int(time.time())} {message}\n")
    except OSError:
        pass  # Logging must not turn a successful atomic publication into failure.


def refresh_project(name: str, home: Path) -> None:
    """Caller holds the global runner lock. Pending survives every failed attempt."""
    repo = (home / PROJECTS[name]).resolve()
    state = state_directory(home, repo)
    state.mkdir(parents=True, exist_ok=True)
    with runner_lock(state / "lock", timeout=0):
        pending = state / "pending"
        if pending.exists():
            log(home, f"project={name} status=catch-up")
        atomic_write(pending, f"{time.time_ns()}\n".encode())
        if not repo.is_dir() or not (repo / ".git").exists():
            raise ValueError(f"Missing project checkout: {repo}")
        out = home / ".jcode/graphify-work" / name / "graphify-out"
        target = home / ".jcode/graphs" / f"{name}.json"
        out.mkdir(parents=True, exist_ok=True)
        # Always discard a failed work graph and seed from the published baseline.
        previous = read_graph(target) if target.exists() else {"nodes": [], "links": []}
        atomic_write(out / "graph.json", json.dumps(previous).encode())
        atomic_write(out / ".graphify_root", f"{repo}\n".encode())
        atomic_write(out / ".graphify_build.json", json.dumps({
            "excludes": ["docs", "node_modules", "target", ".git", "vendor", "graphify-out"]
        }).encode())
        environment = graphify_environment(home, out)
        executable = shutil.which("graphify", path=environment["PATH"])
        if executable is None:
            raise FileNotFoundError("Graphify is not installed")
        # No shell, inherited environment, label command, or semantic extraction.
        # --force permits intentional deletion, not extraction failure.
        with (state / "update.log").open("wb") as output:
            completed = subprocess.run(
                ["/usr/bin/timeout", "--signal=TERM", "--kill-after=5s", "295s",
                 executable, "update", str(repo), "--no-cluster", "--force"],
                cwd=repo, env=environment, stdout=output, stderr=subprocess.STDOUT,
                timeout=310, check=False,
            )
        if completed.returncode:
            raise RuntimeError(f"Graphify exited {completed.returncode}, see {state / 'update.log'}")
        current = read_graph(out / "graph.json")
        carry_labels(previous, current)
        payload = (json.dumps(current, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        sidecar = target.with_suffix(".json.sha256")
        digest = f"{hashlib.sha256(payload).hexdigest()}  {target}\n".encode()
        previous_digest = sidecar.read_bytes() if sidecar.exists() else None
        # Replace the sidecar first so sidecar write failure cannot advance the
        # published graph. Roll it back if the atomic graph replacement fails.
        atomic_write(sidecar, digest, 0o644)
        try:
            atomic_write(target, payload, 0o644)
        except BaseException:
            if previous_digest is None:
                sidecar.unlink(missing_ok=True)
            else:
                atomic_write(sidecar, previous_digest, 0o644)
            raise
        try:
            atomic_write(state / "last-refresh", f"{int(time.time())}\n".encode())
            pending.unlink(missing_ok=True)
        except OSError as error:
            log(home, f"project={name} status=published pending=kept reason={error}")
        log(home, f"project={name} status=updated target={target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--project", choices=PROJECTS)
    selection.add_argument("--nightly", action="store_true")
    args = parser.parse_args(argv)
    home = Path.home()
    names = [args.project] if args.project else list(PROJECTS)
    # ponytail: five projects share one serial slot, no queue service necessary.
    # Retry stale pending work first nightly. Selected rebuilds never touch another
    # project. The persistent timer catches missed firings after downtime.
    names.sort(key=lambda name: not (state_directory(home, home / PROJECTS[name]) / "pending").exists())
    failed = False
    try:
        with runner_lock(home / ".jcode/graph-refresh/runner.lock", timeout=1500 if args.project else 0):
            for name in names:
                try:
                    refresh_project(name, home)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    failed = True
                    log(home, f"project={name} status=failed pending=kept reason={error}")
    except (OSError, TimeoutError) as error:
        log(home, f"status=locked reason={error}")
        return 1
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
