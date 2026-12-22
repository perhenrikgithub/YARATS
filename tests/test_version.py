"""The site's version against the newest release on GitHub (yarats/web/version.py)."""
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from yarats.web import version
from yarats.web.app import create_app

from .conftest import sign_in


def test_reading_git_describe():
    assert version.parse("v0.9.0") == {"release": (0, 9, 0), "tag": "v0.9.0", "commits": 0, "dirty": False}
    assert version.parse("v1.2.3-4-gabc1234-dirty") == {"release": (1, 2, 3), "tag": "v1.2.3",
                                                        "commits": 4, "dirty": True}
    for no_release in ("abc1234", "abc1234-dirty", "unknown", "", "not set (a copy run by hand)"):
        assert version.parse(no_release) is None


def test_how_far_behind():
    assert version.newest(["v0.9.0", "v1.0.0", "v0.10.2", "v1.1-rc1", "nightly"]) == (1, 0, 0)
    assert version.newest(["nightly"]) is None
    assert version.behind((0, 9, 0), (1, 0, 0)) == ("major", 1)
    assert version.behind((1, 2, 0), (1, 4, 1)) == ("minor", 2)
    assert version.behind((1, 2, 0), (1, 2, 3)) == ("patch", 3)
    assert version.behind((1, 2, 0), (1, 2, 0)) is None
    assert version.behind((1, 3, 0), (1, 2, 0)) is None             # ahead: a release not yet out
    assert version.behind((1, 2, 0), None) is None


def _checked(data, **answer):
    data.mkdir(parents=True, exist_ok=True)
    answer["at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()  # fresh: no new check
    (data / version.CACHE).write_text(json.dumps(answer))


def test_the_site_pages_show_it(tmp_path, monkeypatch):
    data = tmp_path / "data"
    app = create_app(data)
    root = TestClient(app)
    sign_in(root, "root@example.com", site_admin=True)
    monkeypatch.setattr(version, "_fetch_tags", lambda: (_ for _ in ()).throw(AssertionError("asked GitHub")))

    monkeypatch.setenv("YARATS_VERSION", "v0.9.0-3-gabc1234")
    _checked(data, tags=["v0.9.0", "v0.10.0", "v0.11.0"])
    page = root.get("/help/site").text
    assert "v0.9.0</code></a> + 3 commits" in page and "2 minor versions behind" in page
    assert "releases/tag/v0.11.0" in page
    home = root.get("/").text
    assert "v0.9.0 + 3 commits, 2 minor versions behind" in home

    _checked(data, tags=["v0.9.0", "v1.0.0"])                       # a new major version: a problem
    assert "1 major version behind" in root.get("/help/site").text
    assert "a new major version (v1.0.0) is out" in root.get("/").text

    monkeypatch.setenv("YARATS_VERSION", "v1.0.0")
    assert "Up to date" in root.get("/help/site").text
    assert "v1.0.0, up to date" in root.get("/").text

    _checked(data, error="no network")
    assert "Couldn't ask GitHub" in root.get("/help/site").text

    monkeypatch.setenv("YARATS_VERSION", "abc1234")                 # before the first tag
    assert "not a release" in root.get("/help/site").text


def test_the_check_runs_in_the_background_once_a_day(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(version, "_fetch_tags", lambda: calls.append(1) or ["v0.9.0", "v0.9.1"])
    assert version.last_check(tmp_path) is None                     # nothing yet: a check starts
    for _ in range(200):
        if not version._checking.locked():
            break
        __import__("time").sleep(0.01)
    check = version.last_check(tmp_path)
    assert check["tags"] == ["v0.9.0", "v0.9.1"] and len(calls) == 1  # fresh: not asked again
    assert version.version_status("v0.9.0", tmp_path)["behind"] == ("patch", 1)
