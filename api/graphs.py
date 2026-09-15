from __future__ import annotations

import json
import os
from typing import Any

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings


GRAPHS_DIR = settings.graphs_dir
CACHE_CONTROL = "public, max-age=300"


def graph_names(graphs_dir: str | None = None) -> set[str]:
    try:
        return {
            entry.name[:-5]
            for entry in os.scandir(graphs_dir or GRAPHS_DIR)
            if entry.is_file(follow_symlinks=False) and entry.name.endswith(".json")
        }
    except OSError:
        return set()


def graph_path(name: str, graphs_dir: str | None = None) -> str | None:
    if name not in graph_names(graphs_dir):
        return None
    return os.path.join(graphs_dir or GRAPHS_DIR, f"{name}.json")


def read_graph(name: str, graphs_dir: str | None = None) -> dict | None:
    path = graph_path(name, graphs_dir)
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
