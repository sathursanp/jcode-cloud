from __future__ import annotations

from types import SimpleNamespace

from api import usage


def test_jcode_subprocess_always_gets_runtime_dir(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout='{"providers": []}', stderr="")

    monkeypatch.setattr(usage.subprocess, "run", fake_run)
    monkeypatch.setattr(usage, "JCODE_BIN", "/tmp/jcode")
    monkeypatch.setattr(usage, "RUNTIME_DIR", "/tmp/fake-runtime")
    monkeypatch.setattr(usage, "_zai_live_report", lambda client=None: None)
    usage._run_jcode_usage()

    assert calls[0][0] == ["/tmp/jcode", "usage", "--json"]
    assert calls[0][1]["env"]["JCODE_RUNTIME_DIR"] == "/tmp/fake-runtime"
