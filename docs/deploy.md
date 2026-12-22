# Running YARATS on a server

Setting up, updating, backing up and restoring the server, for whoever looks after it.
Site admins have a short version in the site: *Help → Keeping the site running*.

Everything runs in Docker: `compose.yaml` starts three containers.

| Container | What it does |
|---|---|
| `caddy` | HTTPS on port 443 (and 80, which redirects): the certificate, security headers, upload size. `deploy/Caddyfile` |
| `app` | The site (`yarats-web`), on port 8000 inside Docker only. Its data is in `YARATS_DATA` (default `./data`) |
| `backup` | Backs up the database and files every hour into `YARATS_BACKUP_DIR` (default `./backups`) |

All three run on a read-only file system, as an unprivileged user (uid 1000), without
Linux capabilities (Caddy keeps the one for ports below 1024).

## The server

Ask IT for:

- **A VM**: 2 vCPUs, 4 GB RAM, 40–50 GB SSD, Ubuntu LTS or Debian. The heaviest load test
  peaked at about 450 MB; a RAT for 300 students takes about 280 MB on disk; the image is
  about 1.3 GB.
- **A DNS name** and **ports 80 and 443 open** from the internet, or at least from eduroam
  and mobile networks, since students' phones open the team links. Not a machine on
  eduroam Wi-Fi, which keeps devices apart.
- **A certificate**: Caddy gets one from Let's Encrypt if the name is public. Otherwise
  ask IT for one (`cert.pem` and `key.pem`, full chain).
- **A backup disk**: a second disk or a network share mounted on the VM, for
  `YARATS_BACKUP_DIR`. Ask whether IT also backs up the VM itself, and how long they
  keep it (see *Data protection* below).
- **SSH only from the campus network or VPN**, with keys, no passwords.

## First setup

On the VM, as a user in the `docker` group:

```sh
# Docker Engine with the compose plugin: https://docs.docker.com/engine/install/
sudo apt install git
git clone <the repository> /srv/yarats && cd /srv/yarats

cp deploy/env.example .env        # then edit .env: YARATS_DOMAIN at least
mkdir -p data backups             # or the paths you set in .env
sudo chown 1000:1000 data backups # the containers' user

deploy/update.sh                  # builds the image and starts everything

# The first account: a site admin, who then creates courses in the site.
docker compose run --rm --no-deps app yarats-web --data /data adduser you@uni.no --name "Your Name" --site-admin
```

Open `https://<YARATS_DOMAIN>/` and sign in. Then fill in
`YARATS_CONTACT` in `.env` (shown to admins on *Keeping the site running*) and run
`deploy/update.sh --no-pull` again.

With a certificate from IT: put `cert.pem` and `key.pem` in `deploy/certs/` and set
`YARATS_TLS=tls /certs/cert.pem /certs/key.pem` in `.env`.

### Before real students' data goes in

- [x] **The development migrations are squashed** (2026-12-06): one migration,
  `0013_initial`, builds the whole schema. Never squash again once real data is in:
  existing databases need the history from here on.
- [ ] The firewall: only 22 (from campus), 80 and 443 open.
- [ ] A backup has run (*Keeping the site running* shows it) and a restore has been
  tried (*Restoring* below).
- [ ] Two site admins, so one can be away.
- [ ] The privacy questions in *Data protection* answered with the department.

## Updating

```sh
cd /srv/yarats && deploy/update.sh
```

It pulls, backs up, builds the image on the newest base image, restarts, and waits for
the site to answer; the site migrates the database as it starts. To undo a bad update,
`git checkout <commit> && deploy/update.sh --no-pull`, and if a migration ran, restore the
backup the update made.

Update before each semester and when a security fix comes out, never during a class (the
site is down for about 30 s). What to update in the code is in
[agents/maintenance.md](agents/maintenance.md).

The script restarts Caddy too, which reads `deploy/Caddyfile` and the certificate only when
it starts.

### Versions and releases

A release is a git tag `vMAJOR.MINOR.PATCH` on main, made with
`git tag -a v1.3.0 -m "..." && git push --tags` (or *Create release* on GitHub, with notes).
Major: an update needs a step by hand, or sheets already printed stop working. Minor: new
features. Patch: fixes only. `deploy/update.sh` records `git describe --tags` as the
version (`v1.2.0`, or `v1.2.0-3-gabc1234` three commits after it). Once a day the site reads
the tags from GitHub as `git ls-remote` does, not through GitHub's API and its rate limit
(yarats/web/version.py), and the Site page says whether it is up to date or how many
versions behind; a new major version shows as a problem on the home page's card. If the
server can't reach GitHub, the page says so, the site tries again after an hour, and
nothing else changes.

## The certificate (open: renewal)

On `rats.iik.ntnu.no` the certificate comes from NTNU IT (GÉANT TLS ECC 1, HARICA), not
from Let's Encrypt: IT put `rats.iik.ntnu.no.pem` (the full chain) and
`rats.iik.ntnu.no.key` in `/root/tls` on the VM on 2026-12-14. `.env` points Caddy there:

```sh
YARATS_CERTS=/root/tls
YARATS_TLS=tls /certs/rats.iik.ntnu.no.pem /certs/rats.iik.ntnu.no.key
```

Caddy does not renew a certificate it was given. **This one expires 2027-07-01**
(certificates now last about 200 days, so expect a renewal twice a year). Open:

- [ ] Ask IT whether they renew into `/root/tls` by themselves, or must be asked, and
  how long before expiry.
- [ ] By 2027-06-01: the new certificate in `/root/tls`, then `docker compose restart caddy`
  (Caddy reads the files only when it starts; a second's pause, not during a class).
  Check the date the site now serves:
  `echo | openssl s_client -connect rats.iik.ntnu.no:443 -servername rats.iik.ntnu.no 2>/dev/null | openssl x509 -noout -enddate`
- [ ] Decide who does this after mid-2027, when the original author has left.

## Backups

The `backup` container runs `yarats-web backup --to /backup` every
`YARATS_BACKUP_MINUTES` (60). Each run:

- copies the database with SQLite's online backup (safe while the site runs), checks
  it (`integrity_check`) and stores it gzipped: `backups/db/yarats-<UTC time>.db.gz`;
- mirrors the files into `backups/files/`: page images (`scans/`), scanned PDFs
  (`uploads/`), question images (`images/`), built sheets (`builds/`), the session
  key, and `qr_keys.json` if the site has one (see below). Files deleted in the site (an ended
  course) leave the mirror too;
- thins out old database copies: all from the last 48 hours, one a day for 30 days,
  one a week for 26 weeks;
- writes the result to `data/backup_status.json`, which site admins see on *Keeping
  the site running* (red when it failed or is more than a day old).

Keep the backup folder on another disk than the data; IT's backup of the VM or share
gives a copy outside the building.

A backup by hand: `docker compose exec backup yarats-web --data /data backup --to /backup`.

## Restoring

Try this once a year (on a test VM, from a copy of the backup folder), so you know it
works when it's needed.

```sh
docker compose stop app backup
docker compose run --rm --no-deps backup yarats-web --data /data restore --from /backup --files
docker compose up -d
```

`--snapshot yarats-<time>.db.gz` picks an older copy (the names are in
`backups/db/`); without `--files`, only the database is put back. What the restore
replaces is kept in the data folder (`yarats.db.before-restore-<time>`,
`before-restore-<time>/`); delete it once all is well.

On a new server: set it up as in *First setup* (no `adduser`), copy the backup folder
over, restore, start.

## If the server and the backups are both lost: scores from the paper sheets

Each iRAT sheet's QR code holds its answer key, so the paper sheets (or 300 dpi scans)
can be scored without the site by `recovery/recover.py`. Full guide:
[recovery/README.md](../recovery/README.md). On the server, with the scans in
`data/recovery/scans/` (owned by uid 1000):

```sh
docker compose exec app python recovery/recover.py --out /data/recovery/scores.csv /data/recovery/scans
```

`scores.csv` has a row per sheet (course, RAT, username, score, the rows a TA should
look at, each answer); `scores-unreadable.csv` the pages to score by hand. Scoring
changes made in the site after the sheets were built are not in the QR codes; the tRAT
can't be recovered this way.

Sheets built from 15 to 17 December 2026 used a secret key of the site's own instead,
`data/qr_keys.json`. The site no longer makes or uses one, but keep the file if it is
there (it is backed up): `recover.py --keys qr_keys.json` reads those sheets.

## Load tests

Numbers to compare against when the site seems slow, or after a change to scratching,
the live view, uploads or builds. `tools/loadtest_trat.py` plays the phones against a
running site (fictional teams, one phone per team from the sheets PDF's team codes,
races and a consistency check). Times are median / 95th percentile / most.

**The campus VM** (2026-12-14: 2 vCPUs, behind Caddy, phones simulated from a laptop on
campus). Every run correct: no failed request, every race lost by exactly one phone.

| ms | 149 teams, a scratch every 4–10 s (70 req/s) | 60 teams, a scratch every 20–60 s (26 req/s) |
|---|---|---|
| a card fetch | 99 / 385 / 1810 | 43 / 89 / 676 |
| a scratch | 97 / 479 / 2747 | 48 / 92 / 141 |
| every phone scratching at once | 1603 / 2965 / 3165 | 977 / 1527 / 1545 |

The site's process used one full core in the first run: one Python process is the
limit, and Caddy (TLS) took 10–14 %. Scratches at the same instant wait for each other
(one writer); in class teams scratch seconds apart, so 15–20 teams are well within it.

**A laptop** (2026-12-06, M1 Pro, localhost): 300 phones in 75 teams (~120 req/s) and
the live view, while an admin built a RAT for 300 (899 pages, 123 s) and a TA uploaded a
300-sheet scan (137 MB, read in 82 s, 0.27 s a page). 25 000 requests, none failed;
a scratch 4 / 8 / 14 ms before, 7 / 47 / 107 ms with both running. Memory: about 135 MB
idle, 420 MB while reading the scan, pdflatex about 60 MB more.

What costs time: the **live view** (75 teams' cards take 60 ms, fetched every 3 s per
open live view, and phones wait behind it); **building** (mostly LaTeX drawing QR codes,
about 0.1 s each, under `nice`); **reading** scans (tens of ms). An unchanged phone poll
costs 1.4 ms of CPU instead of 2.75 ms.

## Watching it

- `docker compose ps`: the three containers; `app` should say *healthy*.
- `docker compose logs --tail 100 app` (or `backup`, `caddy`): errors, such as a sheet
  build that failed or an upload that couldn't be read, are logged with their cause.
  There is no access log, on purpose: the team links are credentials.
- *Keeping the site running* (site admins): last backup, free disk, database size.
- `df -h` and `docker system df`: old images are pruned by `update.sh`.

## When something is wrong

| Symptom | What to do |
|---|---|
| The site doesn't answer | `docker compose ps`; `docker compose up -d`; the log of `app` and `caddy`. Is the VM's disk full (`df -h`)? |
| Certificate errors | Expired? (*The certificate* above.) `docker compose logs caddy`. Let's Encrypt needs ports 80 and 443 open from the internet; else use IT's certificate |
| Backups failed | `docker compose logs backup`: usually the backup disk is full, not mounted, or not owned by uid 1000 |
| An upload stays "reading" | Restart the app (`docker compose restart app`): reading resumes where it stopped |
| Sheets don't build | The build's error is on the RAT's page; the LaTeX log is in `data/builds/<id>/` |
| "The server's disk is almost full" when uploading or building | Less than 1 GB is free: `df -h`, then `docker image prune -f`, close finished RATs, or a larger disk |
| Everyone shares one rate limit (wrong codes, sign-in) | The app must see visitors' addresses: `FORWARDED_ALLOW_IPS` is set in compose.yaml; check that nothing else proxies in front of Caddy |

## Data protection

The site holds students' names, usernames, teams, answers and scores, and images of
their sheets. With the department, decide and write down:

- that the processing is registered (and under which purpose);
- how long data is kept: ending a course (*Archive* or *Delete*) deletes its students'
  data in the site a day later; the backups keep database copies for up to half a year,
  so data is gone from them too after that;
- who has access: site admins see everything; course admins and TAs their courses;
  whoever can sign in to the VM can read the data and the backups;
- that each printed iRAT sheet's QR code holds the student's username and the sheet's
  answer key, encrypted with a key that is public in the code: hidden from a phone's
  camera and a glance, but readable by someone who decodes it with YARATS's code.

## Security in short

- HTTPS only (HSTS); session cookies `Secure`, `HttpOnly`, `SameSite=Lax`, ending 12 hours
  after signing in, on signing out (on every device) and when the password is changed;
  CSRF tokens on every form and API call; argon2 password hashes, at most 4 checked at
  once (64 MiB each), so a flood of sign-ins can't use up the memory; rate limits on
  sign-in and on team codes, which refuse wrong attempts without locking out a campus that
  shares one address.
- A one-time password link works only while whoever made it could still make it. Setting a
  password with `adduser` ends the person's links and sessions too.
- Request sizes are limited in Caddy and in the app (`yarats/web/limits.py`; 64 KB for
  someone not signed in); no files are taken with under 1 GB free on the disk; pdflatex is
  stopped if it takes too long.
- pdflatex runs with `-no-shell-escape`; a PDF page larger than A2 is rendered smaller;
  CSV downloads neutralise cells a spreadsheet would run as a formula.
- Question text can't make LaTeX read or write files: formulas take only an allowlist of
  commands (`yarats/math_commands.py`).
- Containers: read-only, unprivileged, no capabilities, `no-new-privileges`, memory
  limits. Only Caddy is reachable from outside.
- Keep up: the OS's security updates (unattended-upgrades, or IT's patching), and the
  site's dependencies by updating every semester.
