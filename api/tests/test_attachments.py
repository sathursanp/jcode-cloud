from __future__ import annotations

import asyncio
import base64
import json
import re
import stat
import threading
from collections import OrderedDict
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import attachments, sessions
from api.main import create_app


def test_upload_arbitrary_file_is_private_pending_and_not_in_sent_list(monkeypatch, tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    (session_dir / "session_upload.json").write_text(json.dumps({"working_dir": str(tmp_path)}))
    store = tmp_path / "private"
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setenv("JCODE_ATTACHMENTS_DIR", str(store))
    client = TestClient(create_app())

    response = client.post(
        "/api/v2/sessions/session_upload/attachments",
        files={"file": ("../../report.zip", b"PK\x03\x04arbitrary", "application/zip")},
    )

    assert response.status_code == 201
    attachment = response.json()
    assert re.fullmatch(r"attachment_[a-f0-9]{32}", attachment["id"])
    assert attachment == {
        "id": attachment["id"], "name": "report.zip", "size": 13,
        "mime_type": "application/zip", "state": "pending",
    }
    assert client.get("/api/v2/sessions/session_upload/attachments").json() == {"attachments": []}
    files = [path for path in store.rglob("*") if path.is_file()]
    assert any(path.read_bytes() == b"PK\x03\x04arbitrary" for path in files)
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in files)
    assert stat.S_IMODE(store.stat().st_mode) == 0o700


@pytest.fixture
def upload_env(monkeypatch, tmp_path):
    directory = tmp_path / "sessions"
    directory.mkdir()
    for session_id in ("session_upload", "session_other"):
        (directory / f"{session_id}.json").write_text(json.dumps({"working_dir": str(tmp_path)}))
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(directory))
    monkeypatch.setattr(sessions, "_op_ledger", OrderedDict())
    monkeypatch.setattr(sessions, "_gateway_connect", lambda **kwargs: pytest.fail("unexpected live gateway connection"))
    monkeypatch.setenv("JCODE_ATTACHMENTS_DIR", str(tmp_path / "private"))
    return TestClient(create_app()), tmp_path / "private"


def upload(client, name="note.txt", data=b"hello", mime="text/plain"):
    response = client.post("/api/v2/sessions/session_upload/attachments", files={"file": (name, data, mime)})
    assert response.status_code == 201, response.text
    return response.json()


def metadata(store, attachment):
    return store / "session_upload" / f"{attachment['id']}.json"


def blob(store, attachment):
    return next(path for path in (store / "session_upload").glob(f"{attachment['id']}.*") if path.suffix != ".json")


def test_file_only_send_has_real_readable_path_marks_sent_and_keeps_retry_id(upload_env, monkeypatch):
    client, store = upload_env
    item = upload(client, "report.pdf", b"%PDF-1.7\n", "application/pdf")
    attempts = []

    def dispatch(session_id, working_dir, content, urgent, images):
        attempts.append(content)
        assert str(blob(store, item)) in content
        assert blob(store, item).suffix == ".pdf"
        assert blob(store, item).read_bytes() == b"%PDF-1.7\n"
        assert not images
        return {"ok": len(attempts) > 1, "delivery": "gateway_background"}

    monkeypatch.setattr(sessions, "_send_message_in_background", dispatch)
    body = {"attachment_ids": [item["id"]], "client_op_id": "upload-op"}
    first = client.post("/api/v2/sessions/session_upload/messages", json=body)
    assert first.status_code == 200 and first.json()["ok"] is False
    assert json.loads(metadata(store, item).read_text())["state"] == "pending"
    assert client.get("/api/v2/sessions/session_upload/attachments").json() == {"attachments": []}
    second = client.post("/api/v2/sessions/session_upload/messages", json=body)
    assert second.json()["ok"] is True
    assert json.loads(metadata(store, item).read_text())["state"] == "sent"
    assert client.get("/api/v2/sessions/session_upload/attachments").json() == {"attachments": [{**item, "state": "sent"}]}
    third = client.post("/api/v2/sessions/session_upload/messages", json=body)
    assert third.json()["deduplicated"] is True
    assert len(attempts) == 2


@pytest.mark.parametrize("mime,data", [
    ("image/jpeg", b"\xff\xd8\xffpixels"),
    ("image/png", b"\x89PNG\r\n\x1a\npixels"),
    ("image/webp", b"RIFF\x04\0\0\0WEBPpixels"),
])
def test_ids_only_valid_images_automatically_reach_gateway(upload_env, monkeypatch, mime, data):
    client, _ = upload_env
    # Signature, not an untrusted filename or octet-stream MIME, identifies images.
    item = upload(client, "image.dat", data, "application/octet-stream")
    calls = []
    monkeypatch.setattr(sessions, "_send_message_in_background", lambda *args: calls.append(args) or {"ok": True})
    response = client.post("/api/v2/sessions/session_upload/messages", json={"attachment_ids": [item["id"]]})
    assert response.status_code == 200 and response.json()["ok"] is True
    assert calls[0][4] == [(mime, base64.b64encode(data).decode())]


def test_soft_interrupt_forwards_uploaded_and_legacy_direct_images(upload_env, monkeypatch):
    client, store = upload_env
    item = upload(client, "image.png", b"\x89PNG\r\n\x1a\n", "image/png")
    requests = []
    gateway = type("Gateway", (), {"close": lambda self: None})()
    monkeypatch.setattr(sessions, "_gateway_connect", lambda **kwargs: gateway)
    monkeypatch.setattr(sessions, "_gateway_subscribe", lambda *args, **kwargs: None)
    monkeypatch.setattr(sessions, "_gateway_action_request", lambda _, request: requests.append(request))
    result = client.post("/api/v2/sessions/session_upload/messages", json={
        "action": "soft_interrupt", "attachment_ids": [item["id"]],
        "images": [{"mime_type": "image/jpeg", "data_base64": "/9j/"}],
    })
    assert result.status_code == 200 and result.json()["ok"] is True
    assert requests[0]["images"] == [("image/jpeg", "/9j/"), ("image/png", "iVBORw0KGgo=")]
    assert str(blob(store, item)) in requests[0]["content"]
    assert json.loads(metadata(store, item).read_text())["state"] == "sent"


def test_download_is_forced_and_delete_requires_confirmation(upload_env):
    client, store = upload_env
    item = upload(client, "<script>.html", b"<script>evil</script>", "text/html")
    route = f"/api/v2/sessions/session_upload/attachments/{item['id']}"
    result = client.get(route + "/download")
    assert result.status_code == 200 and result.content == b"<script>evil</script>"
    assert result.headers["content-type"] == "application/octet-stream"
    assert result.headers["content-disposition"].startswith("attachment;")
    assert result.headers["x-content-type-options"] == "nosniff"
    assert result.headers["cache-control"] == "no-store"
    assert client.delete(route).status_code == 400
    assert client.delete(route + "?confirmed=false").status_code == 400
    assert blob(store, item).exists()
    assert client.delete(route + "?confirmed=true").json() == {"ok": True}
    assert not metadata(store, item).exists()
    assert client.get(route + "/download").status_code == 404


def test_cross_session_ids_and_missing_ids_never_dispatch_any_files(upload_env, monkeypatch):
    client, store = upload_env
    item = upload(client)
    monkeypatch.setattr(sessions, "_send_message_in_background", lambda *args: pytest.fail("invalid attachments dispatched"))
    other = f"/api/v2/sessions/session_other/attachments/{item['id']}"
    assert client.get(other + "/download").status_code == 404
    assert client.delete(other + "?confirmed=true").status_code == 404
    assert client.post("/api/v2/sessions/session_other/messages", json={"attachment_ids": [item["id"]]}).status_code == 404
    assert client.post("/api/v2/sessions/session_upload/messages", json={"attachment_ids": [item["id"], "attachment_" + "0" * 32]}).status_code == 404
    assert json.loads(metadata(store, item).read_text())["state"] == "pending"


@pytest.mark.parametrize("body", [
    {"action": "cancel", "attachment_ids": ["attachment_" + "0" * 32]},
    {"attachment_ids": ["../../secret"]},
    {"attachment_ids": ["attachment_" + "0" * 32] * 2},
    {"attachment_ids": [f"attachment_{number:032x}" for number in range(11)]},
])
def test_attachment_model_rejects_invalid_actions_ids_duplicates_and_counts(upload_env, body):
    client, _ = upload_env
    assert client.post("/api/v2/sessions/session_upload/messages", json=body).status_code == 422


def test_symlink_blob_metadata_and_parent_are_never_followed(upload_env, tmp_path):
    client, store = upload_env
    outside = tmp_path / "outside"
    outside.write_bytes(b"private secret")
    item = upload(client)
    target = blob(store, item)
    target.unlink()
    target.symlink_to(outside)
    route = f"/api/v2/sessions/session_upload/attachments/{item['id']}"
    assert client.get(route + "/download").status_code == 403
    assert client.post("/api/v2/sessions/session_upload/messages", json={"attachment_ids": [item["id"]]}).status_code == 403
    assert outside.read_bytes() == b"private secret"
    record = metadata(store, item)
    record.unlink()
    record.symlink_to(outside)
    assert client.get(route + "/download").status_code == 403


def test_exact_file_limit_accepted_and_one_byte_over_rejected_without_records(upload_env):
    client, store = upload_env
    assert attachments.MAX_FILE_BYTES == 25 * 1024 * 1024
    assert attachments.MAX_MESSAGE_BYTES == 100 * 1024 * 1024
    assert attachments.MAX_ATTACHMENT_COUNT == 10
    accepted = upload(client, "large.bin", b"x" * attachments.MAX_FILE_BYTES, "application/octet-stream")
    before = sorted(path.name for path in (store / "session_upload").iterdir())
    rejected = client.post("/api/v2/sessions/session_upload/attachments", files={"file": ("too-large.bin", b"x" * (attachments.MAX_FILE_BYTES + 1))})
    assert rejected.status_code == 413
    assert sorted(path.name for path in (store / "session_upload").iterdir()) == before
    assert blob(store, accepted).stat().st_size == attachments.MAX_FILE_BYTES


def test_images_enforce_size_and_signature_before_storage(upload_env, monkeypatch):
    client, store = upload_env
    monkeypatch.setattr(attachments, "MAX_IMAGE_BYTES", 16)
    for data, mime, expected in ((b"not png", "image/png", 422), (b"\x89PNG\r\n\x1a\n" + b"x" * 9, "image/png", 413)):
        response = client.post("/api/v2/sessions/session_upload/attachments", files={"file": ("bad.png", data, mime)})
        assert response.status_code == expected
    assert not list(store.rglob("attachment_*"))


def test_pending_cleanup_preserves_sent_and_fresh_until_explicit_delete(upload_env, monkeypatch):
    client, store = upload_env
    stale, sent, fresh = [upload(client) for _ in range(3)]
    now = 2000000000
    for item, state, age in ((stale, "pending", 86401), (sent, "sent", 999999), (fresh, "pending", 3600)):
        record = json.loads(metadata(store, item).read_text())
        record.update(state=state, created_at=now - age)
        metadata(store, item).write_text(json.dumps(record))
    assert attachments.cleanup_pending(now=now) == 1
    assert not metadata(store, stale).exists()
    assert metadata(store, sent).exists() and metadata(store, fresh).exists()


def test_lifespan_runs_pending_cleanup_periodically_without_requests(upload_env, monkeypatch):
    client, store = upload_env
    item = upload(client)
    monkeypatch.setattr(attachments, "CLEANUP_INTERVAL_SECONDS", 0.01)
    idle_cleanup = threading.Event()
    real_cleanup = attachments.cleanup_pending

    def cleanup():
        removed = real_cleanup()
        if removed:
            idle_cleanup.set()
        return removed

    monkeypatch.setattr(attachments, "cleanup_pending", cleanup)
    with TestClient(create_app()):
        record = json.loads(metadata(store, item).read_text())
        record["created_at"] = 0
        metadata(store, item).write_text(json.dumps(record))
        assert idle_cleanup.wait(2), "No periodic idle cleanup ran"
        assert not metadata(store, item).exists()
