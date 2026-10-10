from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import graphs


@pytest.fixture
def client(monkeypatch, tmp_path):
    published = tmp_path / "graphs"
    published.mkdir()
    (published / "jcode.json").write_text('{"nodes":[],"links":[]}', encoding="utf-8")
    (published / "evil.json").write_text('{}', encoding="utf-8")
    monkeypatch.setattr(graphs, "GRAPHS_DIR", str(published))
    monkeypatch.setattr(graphs, "JOBS_DIR", tmp_path / "jobs")
    app = FastAPI()
    app.include_router(graphs.router, prefix="/api/v2")
    return TestClient(app)


def wait_for_job(client, name, status):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        job = client.get(f"/api/v2/graphs/{name}/job").json()["job"]
        if job and job["status"] == status:
            return job
        time.sleep(0.01)
    pytest.fail(f"Job did not reach {status}")


def test_catalog_allowlist_and_refresh_bypasses_browser_cache(client):
    projects = client.get("/api/v2/graphs").json()["projects"]
    assert {item["name"] for item in projects} == {"jcode", "jcode-cloud", "telemetry", "clipton", "clearbooks"}
    assert graphs.graph_names() == {"jcode"}
    assert client.get("/api/v2/graphs/evil").status_code == 404
    normal = client.get("/api/v2/graphs/jcode")
    assert normal.headers["cache-control"] == graphs.CACHE_CONTROL
    fresh = client.get("/api/v2/graphs/jcode?refresh=1")
    assert fresh.headers["cache-control"] == "no-store"
    assert fresh.json() == normal.json()


def test_rebuild_is_async_deduped_and_selected_project_only(client, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    called = []

    def run(name):
        called.append(name)
        entered.set()
        assert release.wait(3)
        return 0

    monkeypatch.setattr(graphs, "_run_refresh", run)
    try:
        started = client.post("/api/v2/graphs/telemetry/rebuild")
        assert started.status_code == 202
        assert entered.wait(1)
        duplicate = client.post("/api/v2/graphs/telemetry/rebuild")
        assert duplicate.status_code == 202
        assert duplicate.json()["job"]["id"] == started.json()["job"]["id"]
        assert called == ["telemetry"]
        assert client.get("/api/v2/graphs/jcode/job").json() == {"job": None}
    finally:
        release.set()
    done = wait_for_job(client, "telemetry", "succeeded")
    assert done["finished_at"] is not None
    assert "owner_pid" not in done


def test_failure_and_interrupted_job_are_truthful(client, monkeypatch):
    monkeypatch.setattr(graphs, "_run_refresh", lambda name: 23)
    assert client.post("/api/v2/graphs/jcode/rebuild").status_code == 202
    failed = wait_for_job(client, "jcode", "failed")
    assert failed["error"]
    path = graphs.JOBS_DIR / "jcode.json"
    job = json.loads(path.read_text())
    job.update(status="running", owner_pid=99999999)
    path.write_text(json.dumps(job))
    interrupted = client.get("/api/v2/graphs/jcode/job").json()["job"]
    assert interrupted["status"] == "failed"
    assert "interrupted" in interrupted["error"].lower()


@pytest.mark.parametrize("name", ["evil", "jcode;touch x", "--nightly", "%2e%2e%2ftmp"])
def test_invalid_project_never_executes(client, monkeypatch, name):
    monkeypatch.setattr(graphs, "_run_refresh", lambda name: pytest.fail("Must not run"))
    assert client.post(f"/api/v2/graphs/{name}/rebuild").status_code == 404


def test_symlinked_published_graph_is_not_served(client):
    path = Path(graphs.GRAPHS_DIR) / "telemetry.json"
    path.symlink_to(Path(graphs.GRAPHS_DIR) / "evil.json")
    assert client.get("/api/v2/graphs/telemetry").status_code == 404
