# The tRAT: plan

> **Status 2026-12-01.** Part 1 (what has to be in place first) is done; see the
> list below for where each piece went. Part 2 (the tRAT itself) is built: see
> "Built" at the end for where, and where it went another way than planned. Not used
> in class yet (the campus server). It refines phase 7 of
> [architecture-plan.md](architecture-plan.md).

The tRAT is taken by each team right after the iRAT, on the same questions. The
team gets the questions **on paper**: one team sheet per team, with a **QR code
unique to that team and RAT**. One person in the team scans it with a phone and
scratches the team's answers there; the server decides every scratch. The team's
score counts for every member who was there.

## Part 1: before the tRAT (done)

Each of these was a weakness in the site as it stood that the tRAT would have made
worse. None of them changes the stack (FastAPI, Jinja pages, SQLite, one process).

| | Why the tRAT needs it | Where it went |
| --- | --- | --- |
| **A team per RAT** | A sheet's team came from the *current* roster, so a student who changed team in week 8 would have taken the new team's tRAT score for week 3. The team printed on the sheet is now the sheet's team (`sheets.team`). | db.py, store.save_key / answer_key (migration 0007, now in `0013_initial`) |
| **Absent, not just 0** | *Sheet missing (mark 0)* couldn't say whether the student was there, and the tRAT score depends on it. *Absent* is a third mark: 0 on the iRAT and the tRAT. *Sheet missing*: 0 on the iRAT, the team's tRAT score. | pages.mark_no_sheet, sheets._place, sheets.html |
| **No RAT cache** | The in-memory cache of parsed RATs could keep an old scoring after a change (a read racing an invalidation), and it was invalidated by hand in seven places. Loading a RAT costs about 2 ms, as much as a page's sheet states, so it is read fresh each time. A scratch must never be judged on an old key. | rats.py |
| **Every change logged** | Staff, roles, the roster, courses and accounts changed without a trace. They go into `audit` now, with who and when (answers and RAT text keep their own logs). A team's score depends on the roster and teams, so their history matters. | store.py (`audit`) (migration 0007, now in `0013_initial`) |
| **Errors as pages** | A refused form post showed raw JSON. Browsers get an error page now; the API and scripts still get JSON. The scratchcard's errors are many and must read well. | app.py, templates/error.html |
| **Logic out of the routers** | Routers imported each other (`api` from `pages`, `mdfiles` from `editor`'s private functions). The RAT document (editor shape, problems, scoring words, copies) is `ratdoc.py`; scores across RATs are `results.py`, where the tRAT column goes; an upload's summary and the review queue sit with uploads and sheets. Routers import services and `views.py`, never each other. | ratdoc.py, results.py, views.py |

Not in part 1, and needed before students use it: the **campus server** (Docker
Compose, HTTPS, backups: phase 0 and "Running it" in the architecture plan).
Students' phones have to reach the site, so the tRAT can be built and tested
locally but not used in class before the server exists.

## Part 2: the tRAT

### The team sheet and its QR code

- Built with the iRAT sheets (the same build, a second PDF): one sheet per team
  that has students with an iRAT sheet of this RAT, the team taken from those
  sheets (`sheets.team`), so it matches the names on the iRAT sheets.
- The questions are the tRAT's (`rat.trat.questions`, by default the iRAT's), with
  **one option order per team** (shuffled like a student's sheet, its own seed),
  printed with letters A–E. The scratchcard shows the same letters.
- The QR code holds an address `https://<site>/t/<token>`: a random token (128 bits),
  of which only a hash is stored (like the password links). Under it, a short code
  in the sheet-id format (`ABCD-EFGH-J`, with its check character) to type at
  `/t` when a camera can't read the QR code.
- A new table `team_sheets`: RAT, team, token hash, short code, seed, option order
  per question (as `sheets.questions`), the build. Rebuilding the sheets replaces it
  while nothing is scratched, as for the iRAT.

### Scratching

- `GET /t/<token>`: the scratchcard. No account and no staff session: the token is
  the credential, and it only works while the RAT's tRAT is **open** (a TA opens
  and closes it on the RAT's page). Before and after, it says so.
- **Any phone with the link can scratch** (decided 2026-12-01): a dead phone costs
  nothing, since every scratch is on the server; another member opens the link and
  goes on. So several phones may scratch the same card, and the server has to keep
  them in step:
  - The phone never has the key. A scratch shows as right or wrong only when the
    server's answer comes back, after the scratch is saved; until then it shows as
    "checking". Nothing about a question is revealed before it has been scratched.
  - `POST /t/<token>/scratch {question, letter, seen}`: the server checks, in one
    transaction, that the letter isn't scratched yet and that `seen` (how many
    scratches the phone knew about for that question) is current; it stores the
    scratch and says whether it was right. A unique constraint on (team sheet,
    question, attempt) keeps two phones from both making a first attempt.
  - **Two phones, different letters, the same moment**: both send `seen = 0`; the
    first to reach the database becomes attempt 1, the other is refused as stale,
    not stored as attempt 2. Its phone shows the card as it now is (the other
    phone's scratch and whether it was right), so the team sees the result before
    deciding to scratch again. The same letter sent twice (a double tap, a retry
    after a dropped connection) gets the stored result back, not an error.
  - Every answer from the server carries the whole card, and the card polls every
    few seconds, so each phone shows the other phones' scratches. A poll sends the
    card's version (`v`); when nothing changed, the answer is only "same" and the
    seconds left, and the server builds no card (2026-12-14, below).
  - Each scratch stores which phone made it (a random id in a cookie), so the live
    view and the log show how many phones used a card. A photo of the QR code used
    outside the team is the accepted risk; the link only works while the tRAT is open.
- Tests: two clients scratching different letters at once (threads) never give two
  first attempts, and the loser gets the winner's scratch back. Under 0.5 s, with 20
  teams at once, and while an upload is being read (the reader runs in the same
  process: measure it).
- Its own small template and script (`scratch.js`), not the staff `base.html`:
  big targets, works on a phone, survives a dropped connection (retry the same
  scratch; it is idempotent through `seen`).
- Rate limiting on `/t` (phase 8), since it is the one public address.

### For the staff

- The RAT's page: open/close the tRAT, the team sheets' PDF, a live view (polling)
  of every team's card.
- **Void a scratch** (a mis-tap a TA saw), logged with who and why.
- ~~Enter a team's card by hand~~: dropped after the first user test (2026-12-01).
  A team without a working phone uses another member's; if the tRAT can't be held,
  it is **cancelled** (each student's iRAT score counts for it).
- **Set one student's tRAT score by hand** for one RAT, with a reason, logged (a
  TA or course admin). It replaces the team's score for that student only; for
  example a student who sat with another team that day gets that team's score.

### Scores

- Computed, never stored, like the iRAT: team sheet + scratches + the scoring rule
  (`first_attempt`, decided: the point only for the first scratch, as on the paper
  cards today) + the question's scoring adjustments (`accepted`, `counts`),
  so an adjustment after the tRAT applies to the scratchcards too.
- A member of the team (an iRAT sheet with that team) gets the team's score, unless
  marked *Absent* (0). A student who was there but whose sheet is missing (*Sheet
  missing (mark 0)*) gets it. Absence is 0, never an empty cell: every RAT counts
  (the best n of m may come later, in results.py). A score set by hand for a
  student wins over all of these.
- The team is always the one printed on the student's iRAT sheet. A student who
  sat with another team is not moved (decided 2026-12-01: rare, and a team change
  per RAT would touch the team sheets and the live view); staff set that student's
  score by hand instead.
- `results.py` gets a tRAT column per RAT; the CSV for Canvas the *Team* column
  ([canvas.md](canvas.md)).

### Decided on 2026-12-01

- **Several phones**: any phone with the link can scratch; the server keeps them in
  step (see Scratching). No binding to the first phone and no hand-over step.
- **A student who sat with another team**: not supported as a team change; staff
  set that student's tRAT score by hand.
- **Absent** is 0 on the iRAT and the tRAT; **only the first scratch** earns the point.

## Built (2026-12-01)

| | Where |
| --- | --- |
| A team's card, its score (first scratch), the team sheets' LaTeX | yarats/trat.py, latex/yarats-trat.sty |
| Team sheets, scratches, scores set by hand, `has_trat`, `trat_state`, `in_scores`, downloads | db.py (migration 0008, now in `0013_initial`), store.py (the tRAT section) |
| The team sheets, in the same PDF as the students' sheets | builds.py (_team_cards) |
| A RAT's steps (questions, build, print, in class, scan, close) | workflow.py, templates/_steps.html, course.html |
| Cards, the phone's view of one, each student's tRAT score | web/trat.py |
| The phone: `/t`, the card, scratching | scratch.py, templates/scratch*.html, static/scratch.js, scratch.css |
| The staff: build, open and close, live view, fixes | tratpages.py, templates/_trat.html, trat.html, _tratcards.html |
| The tRAT column ("iRAT 3", "tRAT 3"; greyed out until ready) | results.py, scores.py (CSV), scores.html |
| Tests | tests/test_trat.py, tests/js/scratch.test.mjs (a user test with two phones was done, 2026-12-01; the demo in demo/ shows it) |

Other than planned:

- **One PDF**: the team sheets are in the same build, team by team: each team's sheet, then its students' sheets.
  Whether a RAT has a tRAT is decided while it is a draft (`has_trat`). Building for
  late joiners adds a team sheet only for a team that had none.
- **The questions keep their order** on every team's sheet; only the options are
  shuffled per team. A team's card numbers match the sheet.
- **Two taps to scratch**: the first chooses a letter ("Tap again"), the second sends it,
  so a stray touch costs nothing. A choice is dropped when another phone's scratch on
  that question arrives.
- **What a refused scratch says**: "stale" (another phone came first), "found" (the
  question is answered already: checked before "stale", so a phone that lost the race
  to a right answer hears that), "repeat" (that letter is scratched: a retry after a
  lost answer, so no error), "closed". Each comes with the card as it is.
- **Scores show once the tRAT is closed** (a score set by hand at once). A team card with
  no scratches gives 0 when it closes.
- **Closing the RAT closes its tRAT.** A TA may open a closed tRAT again.
- **Cancelling** (a button on the RAT's page and the live view): the tRAT doesn't count,
  and each student's iRAT score counts for it (scaled to the tRAT's maximum if that
  differs), as the architecture plan has it for a cancelled tRAT. Opening it again
  undoes this.
- **No scratching for a team by a TA**; voiding a mis-tap stays.
- **When the card is done** (every question answered, or the tRAT closed), the phone
  says so, with the score, and that it is saved and the tab can be closed.
- **The RAT's steps**: its page shows six steps (questions, build, print, in class,
  scan, close) and the course page's card the current one. A RAT counts as printed once
  its PDF is downloaded; the page says who downloaded it, and when (removed with the
  course's data when it is archived).
- **Undoing a build**: until a sheet is scanned, marked or scratched, a RAT can go back
  to draft or be deleted from its page, closed or not. Since 2026-12-15 deleting it
  happens a day after asking (*Keep the RAT* undoes it; scanning meanwhile keeps it),
  and once its PDF was downloaded both ask for "RAT 4" to be typed (courses.py,
  editor.py).
- **Scores**: a column is in the CSV once it is ready (every iRAT sheet finished; the
  tRAT closed or cancelled) and not left out by hand; the table greys out the others
  with why.
- **The QR links** go to `YARATS_PUBLIC_URL`, or else the address the admin builds from.
  `yarats-web --host 0.0.0.0` prints the computer's network address for that.
- **Rate limiting** on the scratchcard is on wrong links and codes (30 per address in
  10 minutes); a team's link is its credential. The rest of phase 8 is in
  [architecture-plan.md](architecture-plan.md)'s status.

Measured on 2026-12-01 (a laptop, `yarats-web` on localhost): 20 teams with three phones
each for a minute, every phone fetching its card every 3 s and one per team scratching
every 1–4 s: a scratch took 7 ms (median), 22 ms at most; a card fetch 8 ms, 26 ms at
most.

Measured again on 2026-12-05 (an M1 Pro laptop, `yarats-web` on localhost), the same 60
phones plus the TA's live view (fetching the cards every 3 s), and 10 s in, the TA
uploads a scan of 60 filled-in iRAT sheets of another RAT (27 MB). The upload is
answered in 0.6 s and read in a background thread: 60 pages in 14.6 s (0.24 s a page),
each page the right sheet. Median, 95th percentile and most:

| | before the upload | while it is read | after |
|---|---|---|---|
| a scratch | 7 / 9 / 10 ms | 5 / 36 / 58 ms | 7 / 12 / 38 ms |
| a card fetch (phone) | 6 / 10 / 14 ms | 6 / 32 / 50 ms | 8 / 19 / 139 ms |
| the live view's cards | 16 / 17 / 17 ms | 16 / 53 / 53 ms | 35 / 89 / 98 ms |

So reading a scan makes the slowest requests a few tens of ms slower, far below what a
phone shows. A server slower than a laptop scales these, but there is a lot of room.

And for 300 students in 75 teams of 4 (2026-12-06, the same laptop): 300 phones, one
per team scratching every 4–10 s, all fetching the card every 3 s (about 120 requests
a second), and the live view. 10 s in, at the same time, an admin finalises a RAT for
the 300 (300 iRAT sheets, 75 team sheets and 75 question-only sheets: 899 pages) and
a TA uploads a scan of 300 filled-in sheets of another RAT (137 MB). The scan is read
in 82 s (0.27 s a page, each page the right sheet), the build takes 123 s; 25 000
requests, none failed. Median / 95th percentile / most:

| | before | both running | one running | after |
|---|---|---|---|---|
| a scratch | 4 / 8 / 14 ms | 7 / 47 / 107 ms | 4 / 10 / 82 ms | 5 / 16 / 267 ms |
| a card fetch (phone) | 3 / 8 / 49 ms | 10 / 64 / 143 ms | 4 / 44 / 185 ms | 6 / 103 / 370 ms |
| the live view's cards | 28 / 59 / 59 ms | 58 / 102 / 172 ms | 60 / 111 / 111 ms | 81 / 141 / 294 ms |

Memory: the server is about 135 MB idle and 200 MB with the 300 phones; reading the
scan takes it to 420 MB, pdflatex adds about 60 MB; back to 170 MB after.

What it shows:
- The slowest requests come with the **live view** as the cards fill up, not with the
  upload or the build: the cards of 75 teams are 60 ms of work and 490 KB of HTML,
  fetched every 3 s by each open live view, and the phones' requests wait for it
  (one Python process runs one thread at a time).
- **Building** is mostly LaTeX's `qrcode` package computing each QR code in TeX
  (about 0.1 s a code; 300 codes alone take 36 s). Builds run pdflatex with `nice`,
  so on a busy CPU the site answers first.
- **Reading** runs in a thread of the server process, so it shares the interpreter
  with the requests: at most some tens of ms more. Moving it to its own process (at
  a low priority) would remove that; not needed at these numbers.

The scripts (setup and run) were scratch work, not kept in the repository. For a test
against a running site (the server, through Caddy), `tools/loadtest_trat.py` does the
phones' part: a roster of fictional teams, then one phone per team from the sheets PDF's
team codes (`--watchers N` more per team that only poll), a burst where every phone
scratches at once, races, and a consistency check.

On the campus server (2026-12-14: a VM with 2 vCPUs, the site behind Caddy, a laptop on
campus running `loadtest_trat.py`), every run was correct: no failed request, every race
lost by exactly one phone, every card as the phones were told. Times (median / 95th
percentile / most, ms):

| | 149 teams, a scratch every 4–10 s (70 requests/s) | 60 teams, a scratch every 20–60 s (26/s) |
|---|---|---|
| a card fetch | 99 / 385 / 1810 | 43 / 89 / 676 |
| a scratch | 97 / 479 / 2747 | 48 / 92 / 141 |
| all phones scratching at the same moment | 1603 / 2965 / 3165 | 977 / 1527 / 1545 |

The site's process used one full core (50–115 % in `docker stats`) in the first run:
one Python process is the limit, a request costs the server several times what it
costs a laptop, and Caddy (TLS) used 10–14 %. Scratches made at the same moment wait for
each other (one writer); in class, teams scratch seconds apart. So a class of 15–20
teams (the spec) is well within it; a burst of 60 scratches at once is not.

What a request costs, measured on a laptop VM (server CPU per request, `uvicorn`):
the framework's own work about 0.6 ms; a full card fetch 2.75 ms (half of it parsing
the RAT, a third building the card); a scratch 4 ms. So:
- **"same" polls**: the phone sends its card's version (`Trat.version`: the tRAT's
  state and times, the RAT's `revision`, the card's scratch count, last id and voids),
  and an unchanged card is answered from those, without parsing the RAT or building
  the card: 1.4 ms.
- The phones' routes are tried first (they were last of ~90).
- The phones' path parses a RAT without its text checks (`parse_rat(text_checks=False)`:
  warnings only the editor shows), and a scratch reads the RAT's row again, not the
  whole RAT.

With 75 teams of 4 phones (300 phones, a scratch every 20–60 s, 125 requests/s, the
same laptop VM): 2.9 → 2.0 ms of server CPU per request, and no scratch over 0.5 s.
