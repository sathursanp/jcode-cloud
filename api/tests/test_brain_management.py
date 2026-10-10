from __future__ import annotations

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import brain
from api.config import Settings


@pytest.fixture
def management(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "brain"
    (root / "Notes" / "Nested").mkdir(parents=True)
    (root / "Empty").mkdir()
    (root / "index.md").write_text("# Home\n", encoding="utf-8")
    (root / "Notes" / "Nested" / "page.md").write_text(
        "# Page\n\nUniqueTrashMarker [[index]].\n", encoding="utf-8"
    )
    monkeypatch.setattr(brain, "settings", Settings(brain_dir=str(root)))
    monkeypatch.setattr(brain, "INDEX_PATH", str(tmp_path / "index.sqlite3"))
    monkeypatch.setattr(brain, "_run_git_update", lambda *_: None)
    app = FastAPI()
    app.include_router(brain.router, prefix="/api/v2")
    return TestClient(app), root


def tree_nodes(node):
    return [node, *(child for item in node.get("children", []) for child in tree_nodes(item))]


def trash_page(client, path="Notes/Nested/page.md", revision=None):
    revision = revision or client.get(f"/api/v2/brain/pages/{path}").json()["revision"]
    return client.request("DELETE", f"/api/v2/brain/pages/{path}", json={"expected_revision": revision})


def test_tree_uses_actual_nested_directories_and_empty_folder_lifecycle(management):
    client, root = management
    tree = client.get("/api/v2/brain/tree")
    assert tree.status_code == 200
    nodes = {node["path"]: node for node in tree_nodes(tree.json())}
    assert nodes[""]["kind"] == "folder"
    assert nodes["Notes"]["children"][0]["path"] == "Notes/Nested"
    assert nodes["Notes/Nested/page.md"]["kind"] == "page"
    assert nodes["Empty"]["empty"] is True
    created = client.post("/api/v2/brain/folders/Empty/Child")
    assert created.status_code == 201
    assert created.json()["empty"] is True
    assert (root / "Empty/Child").is_dir()
    assert not list((root / "Empty/Child").glob("*.md"))
    assert client.post("/api/v2/brain/folders/Empty/Child").status_code == 409
    assert client.post("/api/v2/brain/folders/Missing/Child").status_code == 404
    deleted = client.request("DELETE", "/api/v2/brain/folders/Empty/Child", json={
        "expected_revision": created.json()["revision"],
    })
    assert deleted.status_code == 200
    assert not (root / "Empty/Child").exists()
    assert (root / "Empty").is_dir()


def test_folder_delete_is_revision_safe_and_rejects_all_nonempty_entries(management):
    client, root = management
    before = {node["path"]: node for node in tree_nodes(client.get("/api/v2/brain/tree").json())}
    assert client.request("DELETE", "/api/v2/brain/folders/Empty", json={
        "expected_revision": "stale",
    }).status_code == 409
    (root / "Empty" / ".hidden.txt").write_text("Do not remove", encoding="utf-8")
    assert client.request("DELETE", "/api/v2/brain/folders/Empty", json={
        "expected_revision": before["Empty"]["revision"],
    }).status_code == 409
    current = {node["path"]: node for node in tree_nodes(client.get("/api/v2/brain/tree").json())}
    assert current["Empty"]["empty"] is False
    assert client.request("DELETE", "/api/v2/brain/folders/Empty", json={
        "expected_revision": current["Empty"]["revision"],
    }).status_code == 409
    assert (root / "Empty/.hidden.txt").read_text() == "Do not remove"
    assert client.request("DELETE", "/api/v2/brain/folders/", json={
        "expected_revision": current[""]["revision"],
    }).status_code in {400, 403, 404, 405}


def test_exclusive_atomic_create_and_legacy_put_contract(management):
    client, root = management
    path = "Notes/new.md"
    created = client.post(f"/api/v2/brain/pages/{path}", json={"content": "# New\n"})
    assert created.status_code == 201
    assert {"path", "content", "revision", "mtime", "tags", "title"} <= created.json().keys()
    assert client.post(f"/api/v2/brain/pages/{path}", json={"content": "overwrite"}).status_code == 409
    assert (root / path).read_text() == "# New\n"
    assert client.post("/api/v2/brain/pages/Missing/new.md", json={"content": "x"}).status_code == 404
    assert client.put("/api/v2/brain/pages/Legacy/child.md", json={"content": "# Legacy\n"}).status_code == 200
    assert client.post("/api/v2/brain/pages/Notes/bad.txt", json={"content": "x"}).status_code == 404
    assert client.post("/api/v2/brain/pages/Notes/large.md", json={"content": "x" * (brain.MAX_CONTENT_BYTES + 1)}).status_code == 413
    assert not list((root / "Notes").glob(".new.md.*"))


def test_concurrent_create_only_one_wins(management):
    client, root = management
    def create(content):
        return client.post("/api/v2/brain/pages/Notes/race.md", json={"content": content}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, ["first", "second"]))
    assert sorted(results) == [201, 409]
    assert (root / "Notes/race.md").read_text() in {"first", "second"}


def test_soft_delete_restore_and_central_index_exclusion(management):
    client, root = management
    assert client.get("/api/v2/brain/search", params={"q": "UniqueTrashMarker"}).json()
    original = client.get("/api/v2/brain/pages/Notes/Nested/page.md").json()
    deleted = trash_page(client)
    assert deleted.status_code == 200
    item = deleted.json()
    assert item["original_path"] == original["path"]
    assert isinstance(item["revision"], str)
    assert not (root / original["path"]).exists()
    assert (root / ".trash").is_dir()
    assert client.get("/api/v2/brain/pages/Notes/Nested/page.md").status_code == 404
    assert [row["id"] for row in client.get("/api/v2/brain/trash").json()] == [item["id"]]
    assert all(row["path"] != original["path"] and not row["path"].startswith(".trash/") for row in client.get("/api/v2/brain/pages").json())
    assert client.get("/api/v2/brain/search", params={"q": "UniqueTrashMarker"}).json() == []
    assert client.get("/api/v2/brain/backlinks/index.md").json() == []
    assert all(node["id"] != original["path"][:-3] and not node["id"].startswith(".trash/") for node in client.get("/api/v2/brain/graph").json()["nodes"])
    assert all(not node["path"].startswith(".trash") for node in tree_nodes(client.get("/api/v2/brain/tree").json()))
    restored = client.post(f"/api/v2/brain/trash/{item['id']}/restore", json={"expected_revision": item["revision"]})
    assert restored.status_code == 200
    assert restored.json()["content"] == original["content"]
    assert restored.json()["path"] == original["path"]
    assert client.get("/api/v2/brain/trash").json() == []
    assert client.get("/api/v2/brain/search", params={"q": "UniqueTrashMarker"}).json()[0]["path"] == original["path"]


def test_trash_stale_delete_restore_collision_and_explicit_permanent_confirmation(management):
    client, root = management
    path = "Notes/Nested/page.md"
    assert client.request("DELETE", f"/api/v2/brain/pages/{path}", json={}).status_code == 422
    assert trash_page(client, revision="stale").status_code == 409
    item = trash_page(client).json()
    route = f"/api/v2/brain/trash/{item['id']}"
    assert client.post(route + "/restore", json={"expected_revision": "stale"}).status_code == 409
    (root / path).write_text("# Replacement\n", encoding="utf-8")
    assert client.post(route + "/restore", json={"expected_revision": item["revision"]}).status_code == 409
    assert (root / path).read_text() == "# Replacement\n"
    assert len(client.get("/api/v2/brain/trash").json()) == 1
    assert client.request("DELETE", route, json={"expected_revision": item["revision"]}).status_code == 400
    assert client.request("DELETE", route, json={"expected_revision": item["revision"], "confirmed": "yes"}).status_code == 422
    assert client.request("DELETE", route, json={"expected_revision": "stale", "confirmed": True}).status_code == 409
    assert client.request("DELETE", route, json={"expected_revision": item["revision"], "confirmed": True}).status_code == 200
    assert client.get("/api/v2/brain/trash").json() == []
    assert (root / path).read_text() == "# Replacement\n"
    assert client.post(route + "/restore", json={"expected_revision": item["revision"]}).status_code == 404


@pytest.mark.parametrize("path", [
    "index.md", "CONTEXT.md", "AGENTS.md", "SETTINGS.md", "Docs/token-baseline.md",
    "Rules/nested/rule.md", "Agents/state.md", "Agents/logs/session-log.md", "Agents/history/entry.md",
])
def test_protected_paths_remain_editable_but_never_deletable(management, path):
    client, root = management
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("# Protected\n", encoding="utf-8")
    before = client.get(f"/api/v2/brain/pages/{path}").json()
    assert client.put(f"/api/v2/brain/pages/{path}", json={
        "content": "# Edited\n", "expected_revision": before["revision"],
    }).status_code == 200
    assert trash_page(client, path).status_code == 403
    assert file.read_text() == "# Edited\n"
    nodes = {node["path"]: node for node in tree_nodes(client.get("/api/v2/brain/tree").json())}
    assert nodes[path]["protected"] is True


@pytest.mark.parametrize("path", ["%2e%2e%2foutside.md", "%252e%252e%252foutside.md", "%2foutside.md", "Notes/%2e%2e/outside.md", ".trash/anything.md", ".git/config.md"])
def test_mutation_paths_reject_traversal_and_reserved_hidden_paths(management, path):
    client, root = management
    for method, body in [("POST", {"content": "bad"}), ("PUT", {"content": "bad"}), ("DELETE", {"expected_revision": "bad"})]:
        assert client.request(method, f"/api/v2/brain/pages/{path}", json=body).status_code == 400
    assert client.post(f"/api/v2/brain/folders/{path}").status_code == 400
    assert not (root.parent / "outside.md").exists()


@pytest.mark.parametrize("link_kind", ["symlink_file", "symlink_directory", "inside_symlink", "hardlink"])
def test_links_never_cross_read_write_delete_or_index_boundaries(management, link_kind):
    client, root = management
    outside = root.parent / "outside.md"
    outside.write_text("# Secret\n\nOutsideOnlySecret\n", encoding="utf-8")
    if link_kind == "symlink_directory":
        (root / "Alias").symlink_to(root.parent, target_is_directory=True)
        path = "Alias/outside.md"
    else:
        path = "Notes/link.md"
        if link_kind == "hardlink":
            os.link(outside, root / path)
        elif link_kind == "inside_symlink":
            (root / path).symlink_to(root / "Notes/Nested/page.md")
        else:
            (root / path).symlink_to(outside)
    for method, body in [("GET", None), ("POST", {"content": "bad"}), ("PUT", {"content": "bad"}), ("DELETE", {"expected_revision": "bad"})]:
        assert client.request(method, f"/api/v2/brain/pages/{path}", json=body).status_code == 400
    assert client.get("/api/v2/brain/search", params={"q": "OutsideOnlySecret"}).json() == []
    assert all(row["path"] != path for row in client.get("/api/v2/brain/pages").json())
    assert all(node["path"] != path and node["path"] != "Alias" for node in tree_nodes(client.get("/api/v2/brain/tree").json()))
    assert outside.read_text() == "# Secret\n\nOutsideOnlySecret\n"


def test_restore_recreates_removed_parents_without_overwriting(management):
    client, root = management
    item = trash_page(client).json()
    (root / "Notes/Nested").rmdir()
    restored = client.post(f"/api/v2/brain/trash/{item['id']}/restore", json={"expected_revision": item["revision"]})
    assert restored.status_code == 200
    assert (root / "Notes/Nested/page.md").exists()


def test_managed_empty_folder_is_git_persistent_and_commits_only_mutation_paths(management, monkeypatch):
    client, root = management
    monkeypatch.undo()
    # Restore only this fixture's isolation after undoing its no-git stub.
    monkeypatch.setattr(brain, "settings", Settings(brain_dir=str(root)))
    monkeypatch.setattr(brain, "INDEX_PATH", str(root.parent / "index.sqlite3"))
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, text=True, capture_output=True, check=True).stdout
    git("init", "-q")
    git("config", "user.name", "Brain Test")
    git("config", "user.email", "brain@example.invalid")
    git("add", "index.md")
    git("commit", "-qm", "initial")
    (root / "unrelated.txt").write_text("user staged work", encoding="utf-8")
    git("add", "unrelated.txt")
    folder = client.post("/api/v2/brain/folders/Persistent")
    assert folder.status_code == 201
    assert "warning" not in folder.json()
    changed = git("show", "--format=", "--name-only", "HEAD").splitlines()
    assert changed == ["Persistent/.brain-folder"]
    assert git("diff", "--cached", "--name-only").strip() == "unrelated.txt"
    assert client.request("DELETE", "/api/v2/brain/folders/Persistent", json={
        "expected_revision": folder.json()["revision"],
    }).status_code == 200
    assert git("show", "--format=", "--name-only", "HEAD").strip() == "Persistent/.brain-folder"
    assert git("diff", "--cached", "--name-only").strip() == "unrelated.txt"
