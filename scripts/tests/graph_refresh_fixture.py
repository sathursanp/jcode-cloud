#!/usr/bin/env python3
"""Real tiny Graphify fixture, normally run in the capped offline transient unit.

Pass --allow-uncapped for a local smoke check only. That does NOT certify the
memory or network sandbox. JSON reports observed settings, never fabricated caps.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import graph_refresh as runner


def cgroup_memory() -> tuple[int | None, int | None]:
    relative = next(line.split("::", 1)[1] for line in Path("/proc/self/cgroup").read_text().splitlines()
                    if "::" in line)
    directory = Path("/sys/fs/cgroup") / relative.lstrip("/")
    def observed(name: str) -> int | None:
        try:
            return int((directory / name).read_text().strip())
        except (OSError, ValueError):
            return None
    return observed("memory.max"), observed("memory.peak")


def exercise(root: Path) -> dict:
    executable = shutil.which("graphify", path=runner.graphify_environment(Path("/home/ubuntu"), root)["PATH"])
    if executable is None:
        raise RuntimeError("Real Graphify is required for this fixture")
    root.mkdir(parents=True, exist_ok=True)
    # A disposable fake checkout marker suffices for AST scanning, no Git writes.
    with tempfile.TemporaryDirectory(prefix="graph-refresh-fixture-", dir=root) as temporary:
        home = Path(temporary)
        repo = home / runner.PROJECTS["jcode-cloud"]
        source = repo / "src"
        source.mkdir(parents=True)
        (repo / ".git").mkdir()
        launcher = home / ".local/bin/graphify"
        launcher.parent.mkdir(parents=True)
        launcher.symlink_to(executable)
        stable = source / "stable.py"
        stable.write_text("def stable():\n    return 1\n", encoding="utf-8")
        script = Path(runner.__file__).resolve()
        environment = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
        target = home / ".jcode/graphs/jcode-cloud.json"
        sidecar = target.with_suffix(".json.sha256")
        state = runner.state_directory(home, repo)
        checks = []

        def refresh(expected: int = 0) -> subprocess.CompletedProcess:
            result = subprocess.run(
                ["/usr/bin/python3", str(script), "--project", "jcode-cloud"],
                env=environment, capture_output=True, text=True, timeout=35,
            )
            assert result.returncode == expected, result.stdout + result.stderr + (
                (state / "update.log").read_text() if (state / "update.log").exists() else ""
            )
            if expected == 0:
                assert hashlib.sha256(target.read_bytes()).hexdigest() == sidecar.read_text().split()[0]
                assert target.stat().st_mode & 0o777 == 0o644
                assert not (state / "pending").exists()
            return result

        def nodes(filename: str) -> list[dict]:
            return [node for node in runner.read_graph(target)["nodes"]
                    if str(node.get("source_file", "")).endswith(filename)]

        refresh()
        assert nodes("stable.py"), "Real AST scan produced no stable nodes"
        graph = runner.read_graph(target)
        original = next(node for node in graph["nodes"] if node.get("source_file", "").endswith("stable.py"))
        original.update(community=7, community_name="Existing stable label")
        runner.atomic_write(target, json.dumps(graph).encode(), 0o644)
        added = source / "added.py"
        added.write_text("def added():\n    return 2\n", encoding="utf-8")
        refresh()
        assert nodes("added.py"), "Added source was not published"
        checks.append("add")
        carried = next(node for node in nodes("stable.py") if node["id"] == original["id"])
        assert carried["community"] == 7 and carried["community_name"] == "Existing stable label"
        assert all(node["community_name"] == "src" for node in nodes("added.py"))
        checks.append("labels")

        added.write_text("def edited():\n    return 3\n", encoding="utf-8")
        prior_ids = {node["id"] for node in nodes("added.py")}
        refresh()
        assert {node["id"] for node in nodes("added.py")} != prior_ids
        checks.append("edit")
        added.unlink()
        refresh()
        assert not nodes("added.py"), "Deleted source left stale nodes"
        checks.append("delete")

        published, digest = target.read_bytes(), sidecar.read_bytes()
        # Inject a nonzero extractor process exit, not a mocked subprocess call.
        launcher.unlink()
        launcher.symlink_to("/usr/bin/false")
        refresh(expected=1)
        assert target.read_bytes() == published and sidecar.read_bytes() == digest
        assert (state / "pending").exists()
        launcher.unlink()
        launcher.symlink_to(executable)
        result = refresh()
        assert "status=catch-up" in result.stderr, "Stale pending work was not retried"
        checks.append("failure")

        lock = home / ".jcode/graph-refresh/runner.lock"
        with runner.runner_lock(lock, timeout=0):
            code = (
                "import sys; from pathlib import Path; "
                f"sys.path.insert(0, {str(script.parents[1])!r}); "
                "from scripts.graph_refresh import runner_lock; "
                f"context=runner_lock(Path({str(lock)!r}), timeout=0); context.__enter__()"
            )
            competitor = subprocess.run(["/usr/bin/python3", "-c", code], env=environment,
                                        capture_output=True, text=True, timeout=5)
            assert competitor.returncode != 0 and "TimeoutError" in competitor.stderr
            nightly = subprocess.run(["/usr/bin/python3", str(script), "--nightly"],
                                     env=environment, capture_output=True, text=True, timeout=5)
            assert nightly.returncode == 1 and "status=locked" in nightly.stderr
            assert target.read_bytes() == published
        with runner.runner_lock(lock, timeout=0):
            pass
        checks.append("locking")
        assert list((home / ".jcode/graphs").glob("*.json")) == [target], "Selected rebuild touched other projects"
    memory_max, memory_peak = cgroup_memory()
    interfaces = sorted(path.name for path in Path("/sys/class/net").iterdir())
    trace = root / "network.trace"
    if trace.exists():
        calls = trace.read_text()
        assert not any(call in calls for call in ("connect(", "sendto(", "recvfrom(", "AF_INET")), calls
    return {"checks": checks, "memory_max": memory_max, "memory_peak": memory_peak,
            "interfaces": interfaces, "trace": str(trace)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--allow-uncapped", action="store_true")
    args = parser.parse_args()
    evidence = exercise(args.root)
    if not args.allow_uncapped:
        assert evidence["memory_max"] == 1_073_741_824, evidence
        assert evidence["memory_peak"] is not None and evidence["memory_peak"] < evidence["memory_max"], evidence
        assert evidence["interfaces"] == ["lo"], evidence
    print(json.dumps(evidence, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
