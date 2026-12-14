"""The page's files: never stale (no-cache, the build id), sub-folders shipped, the built-in tool list route."""

import tomllib
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from tailnet import tailnet_lookup

from jarvis import tool_areas
from jarvis.web import server
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app
from jarvis.web.static_files import build_id

LOCAL = "http://127.0.0.1:8765"
ROOT = Path(__file__).resolve().parents[2]


def make_client(static: Path):
    allowed = AllowedHosts(8765, lookup=tailnet_lookup())
    return TestClient(create_app(MagicMock(), Hub(None), allowed, phone_access="owner"), base_url=LOCAL)


@pytest.fixture
def static(tmp_path, monkeypatch):
    folder = tmp_path / "static"
    (folder / "js").mkdir(parents=True)
    (folder / "index.html").write_text("<html>hi</html>")
    (folder / "manifest.webmanifest").write_text("{}")
    (folder / "sw.js").write_text("// worker")
    (folder / "app.js").write_text("console.log(1)")
    (folder / "app.css").write_text("body{}")
    (folder / "js" / "store.js").write_text("export const a = 1")
    monkeypatch.setattr(server, "STATIC", folder)
    return folder


@pytest.fixture
def c(static):
    return make_client(static)


@pytest.mark.parametrize("path", ["/", "/manifest.webmanifest", "/static/app.js", "/static/app.css",
                                  "/static/js/store.js"])
def test_every_page_file_must_be_asked_for_again(c, path):
    r = c.get(path)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/static/app.js", "/static/js/store.js"])
def test_an_unchanged_file_answers_304_and_still_says_no_cache(c, path):
    first = c.get(path)
    r = c.get(path, headers={"If-None-Match": first.headers["etag"]})
    assert r.status_code == 304
    assert r.headers["cache-control"] == "no-cache"


def test_the_service_worker_keeps_its_headers(c):
    r = c.get("/sw.js")
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["service-worker-allowed"] == "/"


def test_frame_headers_are_still_on_every_answer(c):
    for path in ("/", "/static/app.js", "/static/js/store.js", "/api/build", "/sw.js"):
        r = c.get(path)
        assert r.headers["x-frame-options"] == "DENY", path
        assert r.headers["content-security-policy"] == "frame-ancestors 'none'", path


def test_missing_files_are_still_404(c):
    assert c.get("/static/nope.js").status_code == 404


def test_build_id_is_twelve_hex_characters_and_steady(c):
    first = c.get("/api/build").json()["build"]
    assert len(first) == 12 and set(first) <= set("0123456789abcdef")
    assert c.get("/api/build").json()["build"] == first


def test_build_id_changes_when_a_file_changes(c, static):
    before = c.get("/api/build").json()["build"]
    (static / "js" / "store.js").write_text("export const a = 22222")
    assert c.get("/api/build").json()["build"] != before


def test_build_id_changes_when_a_file_is_added_or_renamed(static):
    before = build_id(static)
    (static / "js" / "new.js").write_text("x")
    added = build_id(static)
    assert added != before
    (static / "js" / "new.js").rename(static / "js" / "other.js")
    assert build_id(static) != added


def test_build_id_of_a_missing_folder_does_not_raise(tmp_path):
    assert len(build_id(tmp_path / "nothing")) == 12


def test_the_builtin_tools_route_gives_the_same_list(c):
    r = c.get("/api/tools/builtin")
    assert r.status_code == 200
    assert r.json() == {"builtin": tool_areas.builtin()}


def test_the_wheel_ships_sub_folders_of_static():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "web/static/**/*" in data["tool"]["setuptools"]["package-data"]["jarvis"]
