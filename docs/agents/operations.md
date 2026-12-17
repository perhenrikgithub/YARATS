> **For AI coding agents, not for people.** How an AI agent works on the production
> server of YARATS (or helps a human there): what is safe, what needs permission, and
> the playbooks. People: docs/deploy.md is the same knowledge, written for you.

# The production server

Read [docs/deploy.md](../deploy.md) first: the setup, the containers, backups, restore.
This file adds what an agent needs to act safely.

## Where things are

- The repository on the server: usually `/srv/yarats` (where `compose.yaml` and `.env`
  are). `.env` holds the settings (domain, data and backup paths); it is not in git.
- Containers: `app` (the site, port 8000 inside), `backup` (hourly), `caddy` (80/443).
  `docker compose ps` in the repository's folder.
- Data: `YARATS_DATA` from `.env` (default `./data`), mounted at `/data`. Backups:
  `YARATS_BACKUP_DIR` (default `./backups`), mounted at `/backup` in `backup`.
- Logs: `docker compose logs --tail 200 <service>`. No access log, on purpose.

## What you may do without asking, and what you may not

Free (read-only):
- `docker compose ps`, `logs`, `docker stats --no-stream`, `df -h`, `docker system df`;
- reading `.env`, `data/backup_status.json`, `backups/db/` listings;
- read-only database queries (below);
- `git status`, `git log` in the repository.

Ask first, saying what and why, and wait for a yes:
- anything that restarts or stops the site (`update.sh`, `restart`, `up`, `stop`):
  check first that no class is using it (below);
- restoring a backup, on any machine;
- deleting anything in `data/`, `backups/`, Docker volumes or images other than
  `docker image prune`;
- changing `.env`, the Caddyfile, compose.yaml, firewall or system packages;
- writing to the database in any way other than through the site.

Never:
- `docker compose down -v` (deletes Caddy's certificates and state);
- edit the database by hand to "fix" scores or answers: the site logs every change
  with who made it; a hand edit breaks that record. Use the site, or add a feature;
- copy students' data off the server, or paste it into a chat or a ticket;
- turn on access logging (team links are credentials).

## Is a class using the site right now?

```sh
docker compose exec -T app python - <<'EOF'
import sqlite3
db = sqlite3.connect("file:/data/yarats.db?mode=ro", uri=True)
q = lambda sql: db.execute(sql).fetchall()
print("tRATs open:     ", q("select id, title from rats where trat_state = 'open'"))
print("uploads reading:", q("select id, filename, done, pages from uploads where state = 'reading'"))
print("sheets building:", q("select id, rat_id from builds where state = 'building'"))
EOF
```

All three empty, and not a weekday teaching hour: safe to restart. An open tRAT means
teams are scratching now: never restart then.

## Deploying an update

1. The change is merged into `main` and pushed (the human did, or asked you to).
2. On the server, check nobody is using the site (above).
3. `deploy/update.sh`: pulls, backs up, builds, restarts, waits until healthy.
4. Check: `docker compose ps` (app healthy), the site's login page answers, the log of
   `app` has no errors, and *Help → Keeping the site running* shows the new version.
5. If it fails: `docker compose logs app`. Roll back with
   `git checkout <previous commit> && deploy/update.sh --no-pull`; if a migration ran,
   also restore the backup `update.sh` made just before (ask first: it undoes
   everything since).

## Playbooks

**The site doesn't answer.** `docker compose ps`. A container not running:
`docker compose up -d`, then its log. App restarting in a loop: its log's last
traceback (a migration error after an update → roll back as above; `OldDatabase` →
the data folder holds a database from development (before the migrations were
collapsed into `0013_initial`; the message says what to do) or from before migrations
existed; `PermissionError` on
/data → `chown -R 1000:1000` the data folder, with permission). Disk full → below.

**Certificate errors.** First the expiry: IT's certificate (in `/root/tls`) is renewed by hand, see deploy.md's *The certificate*; after new files, `docker compose restart caddy` (ask first). `docker compose logs caddy`. Let's Encrypt needs the domain to
reach this VM on 80 and 443 from the internet; IT's firewall may block it. Then use
IT's certificate (`YARATS_TLS` in `.env`, files in `deploy/certs/`).

**Disk filling up.** `df -h`; `du -sh data/* backups/*`; `docker system df`.
`docker image prune -f` is safe. Data grows with scans (~280 MB per RAT of 300
students) until a RAT is closed (its images and PDFs are deleted) or a course ends.
Tell the human which courses could be closed or archived; don't delete data yourself.

**Backups failing** (red on *Keeping the site running*, or `backup_status.json` has
`"ok": false`): `docker compose logs backup`. Usual causes: the backup disk isn't
mounted, is full, or isn't writable by uid 1000. Take a backup by hand once fixed:
`docker compose exec backup yarats-web --data /data backup --to /backup`.

**An upload stuck at "reading"** for more than a few minutes (0.3 s a page): look for
a traceback in the app's log. A restart resumes it from its page (check no class is
on first).

**Sheets won't build.** The error is on the RAT's page; the LaTeX log is in
`data/builds/<build id>/sheets.log`. Usually a question's formula: the editor shows
problems. A missing LaTeX package after a Debian change → the Dockerfile's apt list.

**"Too many wrong codes" for a whole class**, or sign-in blocked for everyone: the
rate limits count by visitor address; if every request seems to come from one
address, `FORWARDED_ALLOW_IPS` (compose.yaml) isn't in effect, or another proxy sits in
front of Caddy. Fix the proxy chain, then restart the app (limits are in memory and
clear on restart).

**The database and the backups are both gone.** The iRAT scores can still be had from
the paper sheets: deploy.md's *the recovery key* and [recovery/README.md](../../recovery/README.md) (`recovery/recover.py`, with the
site admins' copy of `qr_keys.json`). Rotating the key (`yarats-web qr-key --rotate`)
only with the human's say-so; tell them to download the recovery key again after.

**A site admin is locked out.** `docker compose run --rm --no-deps app yarats-web --data /data
adduser <their email>` sets a new password (asked for interactively), for an existing
account too. Only with the human's say-so, for the person in question.

**The site is slow.** `docker stats --no-stream`. In class, several open live views
(each refreshes 75 teams' cards every 3 s) or a large scan being read add a little
latency; the load tests in `docs/trat-plan.md` say what's normal. Persistent CPU at
100 % with nobody using the site is a bug: capture the log and report.

## The restore drill (yearly, with permission)

On a separate VM (or locally), never on production: install as in deploy.md's *First
setup* without `adduser`, copy the production backup folder over (it is students'
data: the copy must be deleted afterwards), set `YARATS_BACKUP_DIR` to it, then

```sh
docker compose build
docker compose run --rm --no-deps backup yarats-web --data /data restore --from /backup --files
docker compose up -d
```

Sign in, open a course, a RAT and a scanned sheet. Report what worked and how long it
took; delete the copy.

## Moving to a new server

The restore drill, for real: set up the new VM, stop the old site, take a last backup
there, copy the backup folder to the new VM, restore, start, point DNS (IT) to the new
VM, check, and only then switch the old one off. Keep the old VM a few weeks.
