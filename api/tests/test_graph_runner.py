from __future__ import annotations

import fcntl
import json
import os
import subprocess
from pathlib import Path

import pytest

from scripts import graph_refresh as runner


ROOT = Path(__file__).resolve().parents[2]


def test_compatible_labels_survive_and_new_groups_are_deterministic():
    previous = {"nodes": [
        {"id": "same", "source_file": "src/a.py", "type": "function", "community": 7, "community_name": "Auth"},
        {"id": "reused", "source_file": "old.py", "community": 9, "community_name": "Old"},
    ], "links": []}
    current = {"nodes": [
        {"id": "same", "source_file": "src/a.py", "type": "function"},
        {"id": "new", "source_file": "src/b.py"},
        {"id": "reused", "source_file": "other.py"},
        {"id": "external", "type": "external"},
    ], "links": []}
    runner.carry_labels(previous, current)
    assert current["nodes"][0]["community_name"] == "Auth"
    assert current["nodes"][0]["community"] == 7
    assert current["nodes"][1]["community_name"] == "src"
    assert current["nodes"][2]["community_name"] != "Old"
    once = json.dumps(current, sort_keys=True)
    runner.carry_labels(previous, current)
    assert json.dumps(current, sort_keys=True) == once


def test_exact_allowlist_and_credential_free_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-forward")
    monkeypatch.setenv("HTTPS_PROXY", "must-not-forward")
    assert set(runner.PROJECTS) == {"jcode", "jcode-cloud", "telemetry", "clipton", "clearbooks"}
    environment = runner.graphify_environment(tmp_path, tmp_path / "out")
    assert "OPENAI_API_KEY" not in environment
    assert "HTTPS_PROXY" not in environment
    assert environment["HOME"] == str(tmp_path)
    assert environment["GRAPHIFY_MAX_WORKERS"] == environment["GRAPHIFY_MAX_CONCURRENCY"] == "1"


def test_global_lock_prevents_overlapping_runs(tmp_path):
    with runner.runner_lock(tmp_path, timeout=0):
        with pytest.raises(TimeoutError):
            with runner.runner_lock(tmp_path, timeout=0):
                pytest.fail("Acquired a competing lock")
    with runner.runner_lock(tmp_path, timeout=0):
        pass


def test_tracked_units_are_offline_daily_toronto_and_fail_closed():
    unit = (ROOT / "scripts/systemd/jcode-graph-refresh.service").read_text()
    timer = (ROOT / "scripts/systemd/jcode-graph-refresh.timer").read_text()
    assert "MemoryMax=1G" in unit
    assert "PrivateNetwork=yes" in unit
    assert "--nightly" in unit and "--relabel" not in unit
    assert "network-online" not in unit
    assert "03:00:00 America/Toronto" in timer
    assert "Persistent=true" in timer


@pytest.mark.skipif(os.environ.get("JCODE_RUN_GRAPHIFY_FIXTURE") != "1", reason="Opt-in real capped Graphify fixture")
def test_real_graphify_add_edit_delete_failure_no_network_and_cap(tmp_path):
    fixture = ROOT / "scripts/tests/graph_refresh_fixture.py"
    trace = tmp_path / "network.trace"
    completed = subprocess.run([
        "sudo", "-n", "/usr/bin/systemd-run", "--quiet", "--wait", "--pipe", "--collect",
        "-p", "User=ubuntu", "-p", "MemoryMax=1G", "-p", "MemorySwapMax=0", "-p", "PrivateNetwork=yes",
        "-p", "RestrictAddressFamilies=AF_UNIX", "-p", "TimeoutStartSec=120",
        "/usr/bin/strace", "-f", "-e", "trace=network", "-o", str(trace),
        "/usr/bin/python3", str(fixture), str(tmp_path),
    ], capture_output=True, text=True, timeout=130, check=False)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    evidence = json.loads(completed.stdout.strip().splitlines()[-1])
    assert evidence["memory_max"] == 1_073_741_824
    assert evidence["memory_peak"] < evidence["memory_max"]
    assert evidence["interfaces"] == ["lo"]
    assert evidence["checks"] == ["add", "labels", "edit", "delete", "failure", "locking"]
    calls = trace.read_text()
    assert not any(call in calls for call in ("connect(", "sendto(", "recvfrom(", "AF_INET")), calls
    print(f"Real Graphify evidence: {evidence}; no network calls in {trace}")
