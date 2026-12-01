# The tRAT: plan

> **Status 2026-12-01.** Part 1 (what has to be in place first) is done; see the
> list below for where each piece went. Part 2 (the tRAT itself) is not started.
> It refines phase 7 of [architecture-plan.md](architecture-plan.md).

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
| **A team per RAT** | A sheet's team came from the *current* roster, so a student who changed team in week 8 would have taken the new team's tRAT score for week 3. The team printed on the sheet is now the sheet's team (`sheets.team`). | db.py, store.save_key / answer_key, migration 0007 |
| **Absent, not just 0** | *Sheet missing (mark 0)* couldn't say whether the student was there, and the tRAT score depends on it. *Absent* is a third mark: 0 on the iRAT and the tRAT. *Sheet missing*: 0 on the iRAT, the team's tRAT score. | pages.mark_no_sheet, sheets._place, sheets.html |
| **No RAT cache** | The in-memory cache of parsed RATs could keep an old scoring after a change (a read racing an invalidation), and it was invalidated by hand in seven places. Loading a RAT costs about 2 ms, as much as a page's sheet states, so it is read fresh each time. A scratch must never be judged on an old key. | rats.py |
| **Every change logged** | Staff, roles, the roster, courses and accounts changed without a trace. They go into `audit` now, with who and when (answers and RAT text keep their own logs). A team's score depends on the roster and teams, so their history matters. | store.py (`audit`), migration 0007 |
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
    few seconds, so each phone shows the other phones' scratches.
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
- **Enter a team's card by hand** (a team without a working phone, or a paper
  scratchcard as a fallback), logged.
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
