"""Backups (yarats/web/backup.py, yarats-web backup/restore) and the page on keeping the
site running (/help/site): a snapshot while the site runs, the mirror of the files,
thinning out old snapshots, restoring (keeping what it replaces), the status on the page."""
import gzip
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from yarats.ratfile import Student
from yarats.web import backup
from yarats.web.__main__ import main
from yarats.web.app import create_app

from .conftest import sign_in

COURSE = "ttm4100-2027v"
T0 = datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc)


def _site(tmp_path):
    data = tmp_path / "data"
    app = create_app(data)
    store = app.state.yarats.store
    store.add_course(COURSE, "TTM4100", "2027V", "Kommunikasjon")
    store.save_students(COURSE, [Student("s1", "Kari Nordmann", "kari", "1")])
    for name in ("scans/a.jpg", "uploads/1.pdf", "images/r1/fig.png", "builds/3/sheets.pdf",
                 "builds/preview/x.pdf"):
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_bytes(name.encode())
    return app, data


def test_a_backup_while_the_site_runs(tmp_path):
    app, data = _site(tmp_path)
    dest = tmp_path / "backup"
    s = backup.run(data, dest, T0)
    assert s["ok"] and s["snapshot"] == "yarats-20270301-120000.db.gz" and s["files"]["copied"] == 6
    assert backup.last_status(data)["snapshot"] == s["snapshot"]
    raw = tmp_path / "copy.db"
    raw.write_bytes(gzip.decompress((dest / "db" / s["snapshot"]).read_bytes()))
    names = sqlite3.connect(raw).execute("select name from students").fetchall()
    assert names == [("Kari Nordmann",)]                                        # the data is in it
    files = sorted(str(p.relative_to(dest / "files")) for p in (dest / "files").rglob("*") if p.is_file())
    assert files == ["builds/3/sheets.pdf", "images/r1/fig.png", "qr_keys.json", "scans/a.jpg", "secret_key",
                     "uploads/1.pdf"]                          # qr_keys.json: the keys of the sheets' QRs

    (data / "scans" / "a.jpg").unlink()                                          # a course was ended
    (data / "scans" / "b.jpg").write_bytes(b"new")
    s = backup.run(data, dest, T0 + timedelta(hours=1))
    assert s["files"] == {"copied": 1, "removed": 1, "files": 6}
    assert not (dest / "files" / "scans" / "a.jpg").exists() and (dest / "files" / "scans" / "b.jpg").exists()


def test_a_failed_backup_is_in_the_status(tmp_path):
    _app, data = _site(tmp_path)
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("a file where the backup folder should be")
    s = backup.run(data, blocked, T0)
    assert not s["ok"] and "Error" in s["error"] and not backup.last_status(data)["ok"]


def test_old_snapshots_are_thinned_out(tmp_path):
    dest = tmp_path / "backup"
    (dest / "db").mkdir(parents=True)
    hourly = [T0 - timedelta(hours=h) for h in range(0, 24 * 400, 1)]            # every hour for 400 days
    for t in hourly:
        (dest / "db" / f"yarats-{t.strftime(backup.STAMP)}.db.gz").write_bytes(b"")
    backup.prune(dest, T0)
    kept = [backup.taken_at(p) for p in backup.snapshots(dest)]
    assert all(t in kept for t in hourly if T0 - t <= timedelta(hours=48))      # all of the last two days
    days = {t.date() for t in kept if T0 - t <= timedelta(days=30)}
    assert len(days) == 31                                                     # one a day for a month
    assert min(kept) >= T0 - timedelta(weeks=27)                         # nothing older than half a year
    assert len(kept) < 48 + 31 + 27


def test_restore_keeps_what_it_replaces(tmp_path):
    app, data = _site(tmp_path)
    dest = tmp_path / "backup"
    backup.run(data, dest, T0)
    app.state.yarats.store.save_students(COURSE, [Student("s2", "Ola Ås", "ola", "2")])   # after the backup
    (data / "scans" / "a.jpg").write_bytes(b"changed")
    del app                                                                      # "stop the site"

    out = backup.restore(data, dest, files=True, now=T0 + timedelta(days=1))
    assert out["snapshot"] == "yarats-20270301-120000.db.gz"
    assert sorted(out["kept"]) == ["before-restore-20270302-120000",
                                   "yarats.db.before-restore-20270302-120000"]
    names = sqlite3.connect(data / "yarats.db").execute("select name from students").fetchall()
    assert names == [("Kari Nordmann",)]
    assert (data / "scans" / "a.jpg").read_bytes() == b"scans/a.jpg"
    assert (data / "before-restore-20270302-120000" / "scans" / "a.jpg").read_bytes() == b"changed"
    again = create_app(data)                                                     # the site starts on it
    assert list(again.state.yarats.store.enrollments(COURSE)) == ["s1"]


def test_the_commands(tmp_path, capsys):
    _app, data = _site(tmp_path)
    main(["backup", "--data", str(data), "--to", str(tmp_path / "b")])
    assert "1 snapshots kept" in capsys.readouterr().out
    main(["restore", "--data", str(data), "--from", str(tmp_path / "b")])
    assert "restored yarats-" in capsys.readouterr().out


def test_the_page_on_keeping_the_site_running(tmp_path, monkeypatch):
    app, data = _site(tmp_path)
    monkeypatch.setenv("YARATS_VERSION", "abc1234")
    monkeypatch.setenv("YARATS_REPO_URL", "https://git.example.no/yarats")
    ta, admin, site_admin = TestClient(app), TestClient(app), TestClient(app)
    sign_in(ta, "ta@example.com", course=COURSE)
    sign_in(admin, "boss@example.com", course=COURSE, role="admin")
    sign_in(site_admin, "root@example.com", site_admin=True)
    assert ta.get("/help/site").status_code == 404                              # not for TAs
    assert "Keeping the site running" not in ta.get("/help").text
    page = admin.get("/help/site").text
    assert "Every semester" in page and "git.example.no" in page and "abc1234" not in page   # no status
    assert 'href="/help/site"' not in admin.get("/").text                      # header link: site admins
    assert "No backup yet. Tell the developer" in site_admin.get("/").text
    page = site_admin.get("/help/site").text
    assert "abc1234" in page and "None yet" in page
    assert 'href="/help/site" class="sitetab on"' in page                      # its header tab is lit
    assert 'href="/help/site" class="sitetab"' in site_admin.get("/").text
    backup.run(data, tmp_path / "backup")
    assert "OK" in site_admin.get("/help/site").text
    home = site_admin.get("/").text                                             # the home page's card
    assert "Needs a look" in home and "Download the recovery key" in home       # backups fine, key not yet
    assert site_admin.post("/admin/recovery-key").status_code == 200
    home = site_admin.get("/").text
    assert "sitecard" in home and "Needs a look" not in home and "abc1234" in home
    assert "recovery key downloaded" in home
    assert "sitecard" not in admin.get("/").text and "sitecard" not in ta.get("/").text
    old = backup.last_status(data)
    old["at"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    (data / backup.STATUS).write_text(__import__("json").dumps(old))
    assert "Too old" in site_admin.get("/help/site").text
    assert "Backups have stopped" in site_admin.get("/").text
