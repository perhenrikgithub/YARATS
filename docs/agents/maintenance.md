> **For AI coding agents, not for people.** The checklist an AI agent works through to
> keep YARATS up to date: dependencies, the Docker image, vendored front-end code, the
> yearly checks. People: docs/ai-development.md and docs/deploy.md.

# Keeping YARATS up to date

Goal: the site keeps working, and gets its security fixes, with nobody changing what it
does. **No feature changes, no refactors, no wording changes** in a maintenance run.
If an update needs a code change beyond a small compatibility fix, stop at that item,
report it, and go on with the others.

Work on a branch named `maintenance-<YYYY-MM>`. Commit only when the human asks.
At the end, report as described in *Report*.

## When

| When | What |
|---|---|
| Every semester, before teaching (January, August), and whenever a security fix matters | *The update* below |
| Once a year (summer, no teaching) | *The update*, then *Yearly* |
| Once, before real students' data | `docs/deploy.md` → "Before real students' data goes in" |

## The update

### 1. Start clean

```sh
git switch main && git pull --ff-only && git status        # clean, up to date
git switch -c maintenance-$(date +%Y-%m)
python -m pytest -q && ruff check yarats recovery tests tools        # green before you change anything
```

If it isn't green before you start, stop and report: something else is broken.

### 2. Python packages

`pyproject.toml` has lower bounds; `deploy/constraints.txt` pins what the Docker
image installs. Update the pins:

```sh
python -m venv /tmp/yv && . /tmp/yv/bin/activate
pip install -U pip && pip install -e ".[dev]"                # newest versions allowed by pyproject
python -m pytest -q && ruff check yarats recovery tests tools
```

- Green: write the new pins, keeping the file's comment header:
  `pip freeze --exclude-editable | grep -v '^yarats' ` → the lines under the header in
  `deploy/constraints.txt`.
- Red: find which package. A small compatibility fix (a renamed argument, a
  deprecation) is fine. A larger break: keep that package at its old pin (edit the
  pin in constraints.txt by hand) and report it.
- **Watch these**, they can change results without failing loudly:
  - `opencv-contrib-python`, `numpy`, `pypdfium2`: the reader. The golden tests
    (`test_golden.py`, `test_printer_scans.py`) must pass unchanged. Never update
    `golden.json` to make them pass; report instead.
  - `fastapi`, `starlette`, `uvicorn`: routing, sessions, proxy headers.
  - `sqlalchemy`, `alembic`: start the site on a copy of a database made by the
    previous version (the demo: `python -m demo.make_demo` on the old commit, then
    serve it on the new one) and check it starts and pages open.
  - `argon2-cffi`, `itsdangerous`: sign-in must keep working for existing accounts
    (hashes and session cookies from before).
- Deprecation warnings in the pytest summary are next year's breakage: fix the simple
  ones (known now: Starlette's TestClient wants `httpx2` instead of `httpx`).

Security check of the pins:

```sh
pip install pip-audit && pip-audit -r deploy/constraints.txt
```

A vulnerable package: update it even if it means a code change; report it first if
the fix is large.

### 3. The Docker image

- The base image tag in `Dockerfile` (`python:3.13-slim-trixie`) gets Debian's and
  Python's patch releases by itself (`deploy/update.sh` builds with `--pull`).
  Change the tag only in *Yearly*.
- Build and run the suite in it:

```sh
docker build --pull --target test -t yarats-test . && docker run --rm yarats-test
```

- Then the whole stack locally, the way production runs it (a scratch env file, so
  the repository's `.env` and `data/` aren't touched):

```sh
mkdir -p /tmp/yc/data /tmp/yc/backups
printf 'YARATS_DOMAIN=localhost\nYARATS_DATA=/tmp/yc/data\nYARATS_BACKUP_DIR=/tmp/yc/backups\nYARATS_BACKUP_MINUTES=1\n' > /tmp/yc/env
docker compose -p yarats-check --env-file /tmp/yc/env up -d --build
docker compose -p yarats-check --env-file /tmp/yc/env ps          # app healthy
curl -sk -o /dev/null -w '%{http_code}\n' https://localhost/login  # 200
sleep 70; ls /tmp/yc/backups/db                                    # a snapshot
docker compose -p yarats-check --env-file /tmp/yc/env down -v
```

(Ports 80 and 443 must be free on the machine. Linux: `chown 1000:1000` the two
folders first.)

### 4. Caddy

`caddy:2` follows Caddy's major version 2; `update.sh` pulls it. If Caddy 3 exists,
read its upgrade notes and the Caddyfile's syntax before moving; report rather than
guess.

### 5. Vendored front-end code (only when there is a reason)

Update KaTeX or Font Awesome for a security fix or a needed feature, not for its own
sake: each update is a chance for the editor's preview to differ from the sheet.

- **KaTeX** (`yarats/web/static/katex/`: `katex.min.js`, `katex.min.css`, `fonts/`,
  `contrib/mhchem.min.js`, `LICENSE.txt`): replace with the same files from the
  release, then `python tools/math_commands.py` and **review the diff of
  `yarats/math_commands.py`**: any new command that defines macros, reads or writes
  files, makes links or includes things goes into `DENY` in the tool. Run the tool
  again with `--check`, the suite, and look at the editor's preview of the demo RATs.
- **Font Awesome Free** (`static/fa/`: `css/fontawesome.min.css`, `css/solid.min.css`,
  `webfonts/fa-solid-900.woff2`): check every icon the site uses still exists:
  `grep -rhoE 'fa-[a-z0-9-]+' yarats/web/templates yarats/web/static/*.js | sort -u`
  against the new CSS.
- **jsdom** (`tests/js/package.json`, tests only): `cd tests/js && npm update`, run the
  suite.

### 6. Everything once more

```sh
python -m pytest -q && ruff check yarats recovery tests tools && python tools/math_commands.py --check
docker build --target test -t yarats-test . && docker run --rm yarats-test
```

### 7. Report

To the human, short:

- what was updated (a table: package, old → new), and what was held back and why;
- test results (counts, in the venv and in Docker), the compose check;
- pip-audit's result;
- anything they must decide, and anything that looked odd.

Then, when they say so: commit (`Maintenance <YYYY-MM>: <what moved>`), merge with
`--no-ff`, and deploy ([operations.md](operations.md): "Deploying an update").

## Yearly

After the update:

1. **Python minor version.** If a newer Python has been out for ~6 months and
   opencv-contrib-python, numpy and pypdfium2 have wheels for it, move the
   Dockerfile's base tag to it (`python:3.X-slim-<debian>`), then the image steps
   again. Also bump `target-version` in pyproject's ruff section only if you raise
   `requires-python`.
2. **Debian.** When a new Debian stable has been out ~6 months, move the base tag to
   it. Check the package names in the Dockerfile's `apt-get install` still exist
   (TeX Live's packages and `libglib2.0-0t64` change names between releases). Build a
   sheet in both images and compare page 1 visually (`tools/screenshot.mjs` can't open
   PDFs; render with `pypdfium2` to PNG and look at both): fonts or spacing must not
   move the scan block. The golden tests check the reading, not the look.
3. **The restore drill** (operations.md): on a test VM or locally from a copy of the
   production backup folder, with the human's permission (it is students' data).
4. **These documents.** Run the commands in AGENTS.md, README.md and tests/README.md as written; fix
   whatever has drifted. Check that `docs/agents/codebase.md` still matches the code
   (module list, tables, test counts).
5. **Ask the human** to do their yearly item on *Keeping the site running* in the site
   (who has access), and check with IT yourself, or through the human, that the
   server's operating system is still supported and the server still the right size.
