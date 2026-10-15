"""Keep docs/ in step with the code.

- docs/architecture/map.js lists every FastAPI route, and nothing else.
- docs/api/openapi.json and reference.md match the app (regenerate with scripts/gen-openapi.py).
- The map's edges, flows and routes point at nodes and edges that exist.
- Relative links in README.md and docs/ resolve, including #heading anchors.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

from fastapi.routing import APIRoute

from api.main import create_app

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"


def _map() -> dict:
    text = (DOCS / "architecture" / "map.js").read_text(encoding="utf-8")
    start = text.index("window.JCODE_MAP = ") + len("window.JCODE_MAP = ")
    return json.loads(text[start:].rstrip().rstrip(";"))


def _app_routes() -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in create_app().routes
        if isinstance(route, APIRoute)
        for method in route.methods - {"HEAD"}
    }


def test_map_lists_every_api_route():
    mapped = {(route["method"], route["path"]) for route in _map()["routes"]}
    app = _app_routes()
    assert sorted(app - mapped) == [], "routes missing from docs/architecture/map.js"
    assert sorted(mapped - app) == [], "docs/architecture/map.js lists routes the API no longer has"


def test_map_references_resolve():
    data = _map()
    nodes = {node["id"] for node in data["nodes"]}
    edges = {edge["id"] for edge in data["edges"]}
    assert len(nodes) == len(data["nodes"]) and len(edges) == len(data["edges"]), "duplicate ids"
    for edge in data["edges"]:
        assert edge["from"] in nodes and edge["to"] in nodes, edge["id"]
        assert edge["kind"] in {"sync", "async", "auth"}, edge["id"]
    for flow in data["flows"]:
        assert set(flow["edges"]) <= edges, flow["id"]
    for route in data["routes"]:
        assert route["node"] in nodes, route["path"]


def _generator():
    spec = importlib.util.spec_from_file_location("gen_openapi", ROOT / "scripts" / "gen-openapi.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generated_api_docs_are_current():
    generator = _generator()
    fix = "run: api/.venv/bin/python scripts/gen-openapi.py"
    assert (DOCS / "api" / "openapi.json").read_text(encoding="utf-8") == generator.render(), fix
    assert (DOCS / "api" / "reference.md").read_text(encoding="utf-8") == generator.render_reference(), fix


LINK = re.compile(r"\]\(([^)\s]+)\)")
FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)


def _anchors(page: Path) -> set[str]:
    """GitHub's heading ids: lowercase, punctuation dropped, spaces to hyphens."""
    text = FENCE.sub("", page.read_text(encoding="utf-8"))
    headings = re.findall(r"^#{1,6}\s+(.+?)\s*$", text, re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


def test_relative_doc_links_resolve():
    broken = []
    for page in [ROOT / "README.md", *DOCS.rglob("*.md")]:
        for target in LINK.findall(FENCE.sub("", page.read_text(encoding="utf-8"))):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                continue
            file_part, _, anchor = target.partition("#")
            path = (page.parent / file_part).resolve() if file_part else page
            if not path.exists():
                broken.append(f"{page.relative_to(ROOT)} -> {target}")
            elif anchor and path.suffix == ".md" and anchor not in _anchors(path):
                broken.append(f"{page.relative_to(ROOT)} -> {target} (no such heading)")
    assert broken == []
