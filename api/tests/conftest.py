from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path

import pytest

# Keep the Discord handoff gateway and compat listener out of the test process.
os.environ["JCODE_HANDOFF_ENABLED"] = "0"
os.environ["JCODE_PUSH_WATCHER"] = "0"

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api import auth  # noqa: E402
from api import config as api_config  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "real_auth: keep the real authentication check instead of the default admin principal",
    )


def _default_admin(headers, cookies, query=None):
    return auth.Principal(user_id=1, username="admin", credential_id=0, kind="device")


@pytest.fixture(autouse=True)
def _api_auth_isolation(request, tmp_path, monkeypatch):
    # Each test gets its own auth database and a clean login rate limiter.
    monkeypatch.setattr(
        api_config,
        "settings",
        dataclasses.replace(api_config.settings, auth_db=str(tmp_path / "cloud-auth.sqlite3")),
    )
    auth._reset_rate_limits()
    if request.node.get_closest_marker("real_auth") is None:
        monkeypatch.setattr(auth, "authenticate_request", _default_admin)
    yield
    auth._reset_rate_limits()
