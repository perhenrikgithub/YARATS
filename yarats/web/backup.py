"""Backups of a data folder, and restoring one.

    yarats-web backup  --data data --to /backup [--every 60]
    yarats-web restore --data data --from /backup [--snapshot NAME] [--files]

A backup is two things in the backup folder:

    db/yarats-<UTC time>.db.gz   the database, copied with SQLite's online backup (safe
                                 while the site runs), checked (integrity_check), gzipped
    files/                       a mirror of the files: scans/ (the page images), uploads/
                                 (the scanned PDFs), images/ (the questions' images),
                                 builds/ (the printed sheets; not the previews),
                                 secret_key and qr_keys.json (the keys of the sheets'
                                 QR codes: qrkey.py). Files that are gone from the data folder
                                 (a course was ended) go from the mirror too.

Old snapshots are thinned out (prune): every one from the last 48 hours, then the
newest of each day for 30 days, then the newest of each week for 26 weeks. Each run
writes backup_status.json in the data folder (when, whether it went well, which
snapshot), which the site's page on keeping it running shows to site admins
(site_status, also in brief on their home page).

With --every N the backup runs every N minutes until stopped (the Docker Compose
service `backup` does this). Restore puts a snapshot back (the newest unless
--snapshot names one) and, with --files, the mirrored files; what it replaces is kept
beside it (yarats.db.before-restore-<time>, files/ moved to before-restore-<time>/).
Stop the site before restoring.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..qrkey import keyring

FOLDERS = ("scans", "uploads", "images", "builds")
KEYS = ("secret_key", "qr_keys.json")              # single files at the top of the data folder
SKIP = {("builds", "preview")}                    # the editor's sample sheets: made again on request
STATUS = "backup_status.json"
STAMP = "%Y%m%d-%H%M%S"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---- the database -------------------------------------------------------------------
def snapshot(data: Path, dest: Path, now: datetime | None = None) -> Path:
    """Copy the database (online backup), check it, gzip it into dest/db/. Returns the file."""
    now = now or _now()
    folder = dest / "db"
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / f"yarats-{now.strftime(STAMP)}.db"
    src = sqlite3.connect(f"file:{data / 'yarats.db'}?mode=ro", uri=True)
    out = sqlite3.connect(raw)
    try:
        src.backup(out)
        ok = out.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        out.close()
        src.close()
    if ok != "ok":
        raw.unlink(missing_ok=True)
        raise RuntimeError(f"the copy of the database failed its check: {ok}")
    final = raw.with_suffix(".db.gz")
    with raw.open("rb") as f, gzip.open(final, "wb", compresslevel=6) as g:
        shutil.copyfileobj(f, g)
    raw.unlink()
    return final


def snapshots(dest: Path) -> list[Path]:
    """The database snapshots in a backup folder, oldest first."""
    return sorted((dest / "db").glob("yarats-*.db.gz"))


def taken_at(path: Path) -> datetime:
    return datetime.strptime(path.name[len("yarats-"):-len(".db.gz")], STAMP).replace(tzinfo=timezone.utc)


def prune(dest: Path, now: datetime | None = None, hours: int = 48, days: int = 30,
          weeks: int = 26) -> list[Path]:
    """Thin out old snapshots; returns those removed. Kept: all from the last `hours`,
    the newest of each day for `days`, the newest of each ISO week for `weeks`.
    The newest snapshot is always kept."""
    now = now or _now()
    all_ = snapshots(dest)
    keep: set[Path] = set(all_[-1:])
    days_seen: set = set()
    weeks_seen: set = set()
    for p in reversed(all_):                                    # newest first
        t = taken_at(p)
        age = now - t
        if age <= timedelta(hours=hours):
            keep.add(p)
        if age <= timedelta(days=days) and t.date() not in days_seen:
            days_seen.add(t.date())
            keep.add(p)
        week = t.isocalendar()[:2]
        if age <= timedelta(weeks=weeks) and week not in weeks_seen:
            weeks_seen.add(week)
            keep.add(p)
    removed = [p for p in all_ if p not in keep]
    for p in removed:
        p.unlink()
    return removed


# ---- the files ----------------------------------------------------------------------
def _wanted(data: Path) -> dict[Path, Path]:
    """Relative path -> source, for every file that is backed up."""
    out: dict[Path, Path] = {}
    for name in KEYS:
        if (data / name).is_file():
            out[Path(name)] = data / name
    for name in FOLDERS:
        top = data / name
        if not top.is_dir():
            continue
        for f in top.rglob("*"):
            rel = f.relative_to(data)
            if f.is_file() and (rel.parts[0], rel.parts[1] if len(rel.parts) > 1 else "") not in SKIP:
                out[rel] = f
    return out


def mirror(data: Path, dest: Path) -> dict[str, int]:
    """Make dest/files/ hold the data folder's files: copy what is new or changed (size
    or time), remove what is gone. Returns counts: copied, removed, files."""
    target = dest / "files"
    wanted = _wanted(data)
    copied = removed = 0
    for rel, src in wanted.items():
        dst = target / rel
        st = src.stat()
        if dst.is_file():
            dt = dst.stat()
            if dt.st_size == st.st_size and int(dt.st_mtime) == int(st.st_mtime):
                continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1
    if target.is_dir():
        for f in sorted(target.rglob("*"), reverse=True):          # files first, then empty folders
            rel = f.relative_to(target)
            if f.is_file() and rel not in wanted:
                f.unlink()
                removed += 1
            elif f.is_dir() and not any(f.iterdir()):
                f.rmdir()
    return {"copied": copied, "removed": removed, "files": len(wanted)}


# ---- one run, and the status the site shows -----------------------------------------------
def run(data: Path, dest: Path, now: datetime | None = None) -> dict:
    """Snapshot, mirror, prune; write the status in the data folder. Never raises: a
    failure is in the status (and the returned dict) with ok False."""
    now = now or _now()
    started = time.monotonic()
    status: dict = {"at": now.isoformat(timespec="seconds"), "to": str(dest)}
    try:
        snap = snapshot(data, dest, now)
        files = mirror(data, dest)
        removed = prune(dest, now)
        status.update(ok=True, snapshot=snap.name, size=snap.stat().st_size, files=files,
                      snapshots=len(snapshots(dest)), pruned=len(removed))
    except Exception as e:                       # disk full, backup folder not mounted, ...
        status.update(ok=False, error=f"{type(e).__name__}: {e}")
    status["seconds"] = round(time.monotonic() - started, 1)
    try:
        (data / STATUS).write_text(json.dumps(status, indent=1))
    except OSError:
        pass
    return status


def last_status(data: Path) -> dict | None:
    """The last run's status (backup_status.json), or None if there has been none."""
    try:
        return json.loads((data / STATUS).read_text())
    except (OSError, ValueError):
        return None


LOW_DISK = 5 * 1000 ** 3              # bytes free below which the disk is called low
STALE_HOURS = 26                      # a last backup older than this means backups stopped


def recovery_status(data: Path, store) -> dict:
    """The recovery key (qrkey.py): its newest key, and when it was last downloaded
    (the log says up to which key: "downloaded (keys 1-2)"); `current` if that download
    has every key."""
    ring = keyring(data)
    last = next(iter(store.audit("recovery_key")), None)
    upto = re.search(r"keys 1-(\d+)", last["new"] or "") if last else None
    return {"keys": len(ring.keys), "created": ring.created(ring.newest), "last": last,
            "current": bool(upto and int(upto.group(1)) >= ring.newest)}


def site_status(data: Path, store) -> dict:
    """What site admins see of the site's health (on /help/site, and in brief on the home
    page): version, last backup and its age, disk, database size, the recovery key
    (recovery_status), and `problems`, a short phrase for each thing to tell the developer
    about (empty when all is well; a recovery key to download is for the site admins)."""
    disk = shutil.disk_usage(data)
    db = data / "yarats.db"
    backup = last_status(data)
    hours = ((_now() - datetime.fromisoformat(backup["at"])).total_seconds() / 3600
             if backup else None)
    problems = []
    if not backup:
        problems.append("no backup yet")
    elif not backup.get("ok"):
        problems.append("the last backup failed")
    elif hours > STALE_HOURS:
        problems.append("backups have stopped")
    if disk.free < LOW_DISK:
        problems.append("the disk is nearly full")
    recovery = recovery_status(data, store)
    return {"version": os.environ.get("YARATS_VERSION") or "not set (a copy run by hand)",
            "backup": backup, "backup_hours": hours, "free": disk.free, "total": disk.total,
            "low_disk": disk.free < LOW_DISK, "stale_hours": STALE_HOURS,
            "db": db.stat().st_size if db.exists() else 0, "recovery": recovery,
            "problems": problems}


def loop(data: Path, dest: Path, minutes: float) -> None:
    """Back up every `minutes` until stopped."""
    while True:
        s = run(data, dest)
        print(f"{s['at']} backup {'ok' if s['ok'] else 'FAILED'}: "
              + (f"{s['snapshot']}, {s['files']['copied']} file(s) copied, "
                 f"{s['pruned']} old snapshot(s) removed" if s["ok"] else s["error"]), flush=True)
        time.sleep(minutes * 60)


# ---- restoring --------------------------------------------------------------------
def restore(data: Path, source: Path, name: str | None = None, files: bool = False,
            now: datetime | None = None) -> dict:
    """Put a snapshot back as data/yarats.db (and with `files`, the mirrored files).
    What is replaced is kept beside it. The site must be stopped."""
    snaps = snapshots(source)
    if not snaps:
        raise FileNotFoundError(f"no snapshots in {source / 'db'}")
    snap = next((p for p in snaps if p.name == name), None) if name else snaps[-1]
    if snap is None:
        raise FileNotFoundError(f"no snapshot {name} in {source / 'db'}")
    stamp = (now or _now()).strftime(STAMP)
    data.mkdir(parents=True, exist_ok=True)
    db = data / "yarats.db"
    kept = []
    if db.exists():
        db.rename(data / f"yarats.db.before-restore-{stamp}")
        kept.append(f"yarats.db.before-restore-{stamp}")
    for extra in ("yarats.db-wal", "yarats.db-shm"):        # belonged to the database just moved
        p = data / extra
        if p.exists():
            p.rename(data / f"{extra}.before-restore-{stamp}")
    with gzip.open(snap, "rb") as g, db.open("wb") as f:
        shutil.copyfileobj(g, f)
    check = sqlite3.connect(db)
    try:
        ok = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if ok != "ok":
        raise RuntimeError(f"the restored database failed its check: {ok}")
    moved = 0
    if files:
        mirror_dir = source / "files"
        if not mirror_dir.is_dir():
            raise FileNotFoundError(f"no files in {mirror_dir}")
        aside = data / f"before-restore-{stamp}"
        for name_ in [*FOLDERS, *KEYS]:
            here = data / name_
            if here.exists():
                aside.mkdir(exist_ok=True)
                here.rename(aside / name_)
                moved += 1
            there = mirror_dir / name_
            if there.is_dir():
                shutil.copytree(there, here)
            elif there.is_file():
                shutil.copy2(there, here)
        if moved:
            kept.append(aside.name)
    return {"snapshot": snap.name, "taken": taken_at(snap).isoformat(timespec="seconds"), "kept": kept}
