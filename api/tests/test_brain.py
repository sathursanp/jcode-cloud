from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api import brain
from api.config import Settings
from api.main import create_app


@pytest.fixture
def brain_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "brain"
    (root / "Plans").mkdir(parents=True)
    (root / "Notes").mkdir()
    (root / "index.md").write_text(
        "---\ntags: [home, #ops]\n---\n# Home\n\nPilot notes #inline.\n\n"
        "See [[Plans/jcode-cloud|cloud plan]].\n",
        encoding="utf-8",
    )
    (root / "Plans" / "jcode-cloud.md").write_text(
        "# Jcode Cloud\n\nThe pilot plan.\n",
        encoding="utf-8",
    )
    (root / "Notes" / "reference.md").write_text(
        "# Reference\n\nSee [[jcode-cloud|the plan]].\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(brain, "settings", Settings(brain_dir=str(root)))
    monkeypatch.setattr(brain, "INDEX_PATH", str(tmp_path / "brain-index.sqlite3"))
    return TestClient(create_app()), root


def test_roundtrip_list_read_and_put(brain_client):
    client, root = brain_client

    listed = client.get("/api/v2/brain/pages")
    assert listed.status_code == 200
    pages = listed.json()
    assert {page["path"] for page in pages} == {
        "index.md",
        "Notes/reference.md",
        "Plans/jcode-cloud.md",
    }
    index = next(page for page in pages if page["path"] == "index.md")
    assert index["title"] == "Home"
    assert {"home", "ops", "inline"} <= set(index["tags"])
    assert index["mtime"] == int((root / "index.md").stat().st_mtime)
    assert index["size"] == (root / "index.md").stat().st_size

    read = client.get("/api/v2/brain/pages/index.md")
    assert read.status_code == 200
    read_body = read.json()
    assert read_body["content"].startswith("---\ntags:")
    assert read_body["title"] == "Home"
    assert isinstance(read_body["revision"], str)

    updated = client.put(
        "/api/v2/brain/pages/Agents/new.md",
        json={"content": "# New page\n\nSaved #draft.\n"},
    )
    assert updated.status_code == 200
    assert updated.json()["path"] == "Agents/new.md"
    assert isinstance(updated.json()["revision"], str)
    assert client.get("/api/v2/brain/pages/Agents/new.md").json()["content"] == (
        "# New page\n\nSaved #draft.\n"
    )
    assert client.put("/api/v2/brain/pages/Agents/bad.md", json={"content": 123}).status_code == 422
    assert client.put(
        "/api/v2/brain/pages/Agents/large.md",
        json={"content": "x" * (1_048_576 + 1)},
    ).status_code == 413


def test_stale_save_returns_conflict_without_modifying_page(brain_client):
    client, root = brain_client

    first_read = client.get("/api/v2/brain/pages/index.md").json()
    second_read = client.get("/api/v2/brain/pages/index.md").json()
    first_content = "# First save\n"

    saved = client.put(
        "/api/v2/brain/pages/index.md",
        json={"content": first_content, "expected_revision": first_read["revision"]},
    )
    assert saved.status_code == 200
    assert saved.json()["revision"] != first_read["revision"]

    stale = client.put(
        "/api/v2/brain/pages/index.md",
        json={"content": "# Stale save\n", "expected_revision": second_read["revision"]},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"] == "Page changed since it was loaded. Reload before saving."
    assert (root / "index.md").read_text(encoding="utf-8") == first_content


def test_concurrent_saves_serialize_revision_check_and_write(brain_client, monkeypatch):
    _, root = brain_client
    monkeypatch.setattr(brain, "_run_git_update", lambda *_args: None)
    revision = brain.read_page("index.md")["revision"]

    def save(content: str):
        try:
            brain.write_page(
                "index.md", brain.PageWrite(content=content, expected_revision=revision)
            )
            return "saved"
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(save, ("# First\n", "# Second\n")))

    assert sorted(outcomes, key=str) == [409, "saved"]
    assert (root / "index.md").read_text(encoding="utf-8") in {"# First\n", "# Second\n"}


def test_traversal_rejection_and_missing_pages(brain_client):
    client, root = brain_client

    with pytest.raises(HTTPException) as raw_error:
        brain.read_page("../escape.md")
    assert getattr(raw_error.value, "status_code", None) == 400
    assert client.get("/api/v2/brain/pages/%2e%2e%2fescape.md").status_code == 400
    assert client.put(
        "/api/v2/brain/pages/%2e%2e%2fescape.md", json={"content": "# escaped\n"}
    ).status_code == 400
    assert not (root.parent / "escape.md").exists()
    assert client.get("/api/v2/brain/pages/missing.md").status_code == 404
    assert client.get("/api/v2/brain/pages/index.txt").status_code == 404


def test_search_hit_and_incremental_update(brain_client):
    client, root = brain_client

    first = client.get("/api/v2/brain/search", params={"q": "Pilot"})
    assert first.status_code == 200
    assert any(item["path"] == "index.md" for item in first.json())

    target = root / "Notes" / "reference.md"
    target.write_text("# Reference\n\nUniqueAfterUpdate marker.\n", encoding="utf-8")
    second = client.get("/api/v2/brain/search", params={"q": "UniqueAfterUpdate"})
    assert second.status_code == 200
    assert second.json()[0]["path"] == "Notes/reference.md"
    target.unlink()
    assert client.get("/api/v2/brain/search", params={"q": "UniqueAfterUpdate"}).json() == []


def test_backlinks_alias_form_and_graph_shape(brain_client):
    client, _ = brain_client

    backlinks = client.get("/api/v2/brain/backlinks/Plans/jcode-cloud.md")
    assert backlinks.status_code == 200
    backlink_paths = {item["path"] for item in backlinks.json()}
    assert backlink_paths == {"index.md", "Notes/reference.md"}
    assert all(item["snippet"] for item in backlinks.json())

    graph = client.get("/api/v2/brain/graph")
    assert graph.status_code == 200
    body = graph.json()
    assert {node["id"] for node in body["nodes"]} == {
        "index",
        "Notes/reference",
        "Plans/jcode-cloud",
    }
    links = {(link["source"], link["target"]) for link in body["links"]}
    assert ("index", "Plans/jcode-cloud") in links
    assert ("Notes/reference", "Plans/jcode-cloud") in links
    assert len(links) == len(body["links"])


def test_trim_snippet_never_splits_mark_tag():
    assert brain._trim_snippet("abc <mark>x</mark> def") == "abc <mark>x</mark> def"
    assert brain._trim_snippet("a" * 150 + " <mark") == "a" * 150 + " "
    assert brain._trim_snippet("a" * 158 + "</") == "a" * 158
    assert brain._trim_snippet("remark") == "remark"
    assert brain._trim_snippet("x" * 200)[:160] == "x" * 160
