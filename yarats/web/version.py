"""The site's version, and how far it is behind the newest release.

Releases are git tags vMAJOR.MINOR.PATCH on GitHub. deploy/update.sh sets YARATS_VERSION to
`git describe --tags --always --dirty`: v0.9.0 on a release, v0.9.0-3-gabc1234 three commits
after it, a bare commit (abc1234) before the first tag, and -dirty with changes made on the
server. Once a day the site asks GitHub for the tags (in the background, so no page waits),
keeps the answer in the data folder, and compares its own release with the newest one.
"""
from __future__ import annotations

import json
import re
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = "https://github.com/perhenrikgithub/YARATS"
TAGS_API = "https://api.github.com/repos/perhenrikgithub/YARATS/tags?per_page=100"
CACHE = "release_check.json"         # in the data folder: {"at": ..., "tags": [...]} or "error"
CHECK_HOURS = 24

_DESCRIBE = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-(\d+)-g([0-9a-f]+))?(-dirty)?")
_RELEASE = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
_checking = threading.Lock()


def _tag(release: tuple) -> str:
    return "v" + ".".join(map(str, release))


def parse(version: str) -> dict | None:
    """What `git describe` says: the release, commits after it and whether the code was
    changed on the server; None when it names no release (a bare commit, "unknown")."""
    m = _DESCRIBE.fullmatch(version or "")
    if not m:
        return None
    release = tuple(int(x) for x in m.group(1, 2, 3))
    return {"release": release, "tag": _tag(release),
            "commits": int(m.group(4) or 0), "dirty": bool(m.group(6))}


def newest(tags: list[str]) -> tuple[int, int, int] | None:
    """The highest vMAJOR.MINOR.PATCH among the tags (others, like v1.0-rc, are ignored)."""
    found = [tuple(int(x) for x in m.groups()) for t in tags if (m := _RELEASE.fullmatch(t))]
    return max(found, default=None)


def behind(mine: tuple, latest: tuple | None) -> tuple[str, int] | None:
    """How far `mine` is behind `latest`, as ("major" | "minor" | "patch", how many), or None
    when it is not behind."""
    if latest is None or latest <= mine:
        return None
    for i, level in enumerate(("major", "minor", "patch")):
        if latest[i] != mine[i]:
            return level, latest[i] - mine[i]
    return None


def _fetch_tags() -> list[str]:
    req = urllib.request.Request(TAGS_API, headers={"Accept": "application/vnd.github+json",
                                                    "User-Agent": "yarats-release-check"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return [t["name"] for t in json.load(r)]


def _refresh(path: Path) -> None:
    try:
        result = {"tags": _fetch_tags()}
    except Exception as e:                       # no network, rate limit, odd answer
        result = {"error": str(e) or type(e).__name__}
    result["at"] = datetime.now(timezone.utc).isoformat()
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(result))
        tmp.replace(path)                        # whole, never half written
    except OSError:
        pass
    finally:
        _checking.release()


def last_check(data: Path, refresh: bool = True) -> dict | None:
    """The last answer from GitHub; when it is older than a day (or there is none), a new
    check is started in the background and shows on a later page."""
    path = data / CACHE
    try:
        check = json.loads(path.read_text())
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(check["at"])).total_seconds()
    except (OSError, ValueError, KeyError):
        check, age = None, None
    if refresh and (age is None or age > CHECK_HOURS * 3600) and _checking.acquire(blocking=False):
        threading.Thread(target=_refresh, args=(path,), daemon=True).start()
    return check


def version_status(version: str, data: Path) -> dict:
    """What the site pages show about the version: the release it is on (or None), how many
    commits after, the newest release, how far behind, and when GitHub was last asked."""
    mine = parse(version)
    out = {"text": version, "release": mine, "newest": None, "behind": None,
           "checked": None, "check_error": None, "repo": REPO}
    if not mine:
        return out                               # not a release: nothing to compare with
    check = last_check(data)
    if check:
        out["checked"] = check.get("at")
        out["check_error"] = check.get("error")
        latest = newest(check.get("tags") or [])
        if latest:
            out["newest"] = _tag(latest)
            out["behind"] = behind(mine["release"], latest)
    return out
