# The YARATS demo

A ready-made site with three courses, six accounts and RATs at every stage, from a
draft with mistakes to a closed RAT with final scores. Use it to show YARATS to
someone, to try a change, or to learn the site without setting anything up.

The first half of this file says how to run the demo and what is in it. The second
half is a **story** to show the site with, account by account, in about half an hour.

- [Running the demo](#running-the-demo)
- [The accounts](#the-accounts)
- [What is in it](#what-is-in-it)
- [The story](#the-story)
- [How the demo is made](#how-the-demo-is-made)

---

## Running the demo

You need the project installed (`pip install -e ".[dev]"`) and `pdflatex` (TeX Live or MacTeX). From the repository folder:

```
python -m demo.make_demo
yarats-web --data out/demo --host 0.0.0.0 --port 8001
```

The first line builds the demo into `out/demo` (it takes a minute or two). The second
serves it. Open the address the server prints under *On the network*, for example
`http://192.168.1.20:8001/`, and sign in with one of [the accounts](#the-accounts).

**To use phones** (the live tRAT in [part 3](#3-in-class-the-trat-on-the-students-phones)):

- **Network.** The phones and the computer must be on the same network, and **not
  eduroam**, which keeps devices from reaching each other. Home Wi-Fi works, or a
  phone's hotspot that the computer joins. On a campus server this doesn't matter,
  because phones reach a server the same way they reach any website.
- **The QR codes' address.** The QR codes on RAT 3's team sheets link to the address
  the demo was made for: this computer's address on the network when you ran
  `make_demo`, port 8001. If you move to another network, reset the demo (below), or
  give the address yourself:
  `python -m demo.make_demo --url http://<address>:8001`.
- **Firewall.** If macOS asks whether Python may accept incoming connections, allow it.

**To reset the demo** (back to the start, for example after showing it):

```
# stop the server with Ctrl-C, then
rm -rf out/demo
python -m demo.make_demo
```

If the server says the port is in use, an older server is still running. Stop it
first (Ctrl-C in its window).

`out/` isn't in git, so nothing you do in the demo touches the repository. The demo
has no real people in it: names are made up, and e-mail addresses are at example.org.

## The accounts

Every account has the password **`demo-yarats-2026`**. Once signed in, the name at the top right says the
role: *Lars Lund (admin)*, *Tor Tangen (TA)*, *Sigrid Solheim (site admin)* (someone who is TA on one course and
admin on another shows *(TA/admin)*).

| Who | E-mail | Role | Sees |
| --- | --- | --- | --- |
| **Sigrid Solheim** | `sigrid@example.org` | Site admin | Every course; *Accounts*; may create and delete courses |
| **Lars Lund** | `lars@example.org` | Course admin (lecturer) of TTM4100, this year and last year | TTM4100 2026H; last year's TTM4100 2025H, archived (read-only) |
| **Anna Aasen** | `anna@example.org` | Course admin of TTM4200 | TTM4200 2026H |
| **Tor Tangen** | `tor@example.org` | TA on **two** courses: TTM4100 2026H and TTM4200 2026H | Both courses |
| **Tina Tveit** | `tina@example.org` | TA on TTM4100 2026H | That course |
| **Frida Fjeld** | `frida@example.org` | Was a TA on TTM4100 2025H only | Nothing: her account was **deleted** when that course was archived, so this login fails, on purpose |

What the roles mean:

- **Site admin.** Runs the site. Creates courses and makes their first admin, sees
  every account and its roles, and counts as admin on every course.
- **Course admin.** Usually the lecturer. Adds TAs, uploads the roster from Canvas,
  writes and finalises RATs, adjusts scoring and the scores' weighting, and archives
  the course at the end of the semester.
- **TA.** Prints sheets, runs the Team RAT in class, uploads scans, reviews flagged
  sheets, handles students without a sheet, and closes a RAT when its scores are final.
- **Students** have no accounts. They answer the Individual RAT (iRAT) on paper, and
  the Team RAT (tRAT) on a phone through their team's QR code.

**One person, several courses.** An account is one person. Their role is set per
course, so Tor is TA on two courses with one login. His home page shows both courses,
and if one of them is archived he loses only that one.

**At the end of a semester** a course is archived. Its questions stay, to be copied
into next year's course, and its students' data is deleted. Its admins keep access, but
its TAs are taken off it. An account left without any course, like Frida's, is
deleted, since there is nothing left to keep it for: its name, e-mail and password go,
and the logs then say "Deleted account". The same happens when a course admin removes
someone from the staff of their last course. Adding the person to a course later makes
a new account, with a new link to set a password.

## What is in it

The story takes place on **Tuesday 1 December 2026**, in the autumn semester (2026H).

### TTM4100 2026H · Computer networks (Lars; TAs Tor and Tina)

24 students in 6 teams. One RAT a week, each with an iRAT on paper and a tRAT on phones.

| RAT | Where it is | Ready for the demo |
| --- | --- | --- |
| **RAT 1 · Computer networks** (12 Nov) | **Closed.** Every sheet is scanned and reviewed, one student without a sheet was given 0, the tRAT is closed and the scores are final. | Shows the end state: scores in the table, the logs. |
| **RAT 2 · Throughput** (19 Nov) | **Scanning.** The tRAT is closed. 19 of 24 sheets are finished: **3 flagged sheets** wait for review, and **2 students** have no sheet yet. On the tRAT, a TA voided one of team 1's scratches (a mis-tap), and a team 3 student who sat with team 2 has a score set by hand. | The review screen, *Give 0*, the live view's fixes, closing. |
| **RAT 3 · Transport layer** (3 Dec) | **Printed**, ready for class. Lars downloaded the PDF. The tRAT hasn't been opened. | The live tRAT with phones. |
| **RAT 4 · Routing** | **Draft**, written in a hurry: the editor lists what's wrong. | The editor, fixing problems, finalising. |

### TTM4200 2026H · Information security (Anna; TA Tor)

12 students in 3 teams.

| RAT | Where it is |
| --- | --- |
| **RAT 1 · Security basics** (26 Nov) | Every sheet finished. One student's sheet got lost, so they were given 0. The tRAT was **cancelled** after two questions because the Wi-Fi went down: the RAT's total is 100 % iRAT. Ready to close. |

### TTM4100 2025H · Computer networks (last year; archived)

Lars's course from last year. Tor and Frida were its TAs. It is **archived**: its two
RATs are kept read-only, so their questions can be copied into this year's course, and
its students, sheets and scores are gone. Lars still sees it under *Archived courses*.
Tor and Frida lost access to it, and since Frida has no other course, her account was
deleted.

---

## The story

Six parts, each with its own account. Use a normal browser window for one account and
a private window, or another browser, for a second one at the same time. **Do** says
what to click; **Show** says what to point out.

### 1. The site admin: courses and people (Sigrid)

*Sigrid runs YARATS for the department. She doesn't teach; she sets up courses and
looks after accounts.*

- **Do:** Sign in as `sigrid@example.org`. The home page has a card for every course
  (archived ones at the bottom).
- **Show:** A course card says what is going on in each RAT: *Scanning*, 3 flagged,
  *Printed: coming up*, *Draft*. Top right: *Sigrid Solheim (site admin)*.
- **Do:** Open **Accounts** in the top bar.
- **Show:** A list of everyone who can sign in and their role on each course, archived
  courses last:
  - **Tor** has one account with two roles: *TA · TTM4100 2026H* and *TA ·
    TTM4200 2026H*.
  - **Lars** is admin of this year's course and of last year's (archived) one.
  - **Frida** isn't there. She was a TA only on TTM4100 2025H, and archiving that
    course left her with no course, so her account was deleted. In the logs of what
    she did, she is now "Deleted account".
  - Nothing is done on this page: people are added to and removed from a course on
    the course's *Staff* page.
- **Show:** *Create a course* on the home page. A site admin names the course's first
  admin, who gets a one-time link to set a password. Nobody types a password for
  someone else.

### 2. The lecturer: from a draft to printed sheets (Lars)

*Lars teaches TTM4100. It's Tuesday; RAT 3 is on Thursday, and he is writing RAT 4.*

- **Do:** Sign in as `lars@example.org`. Open **TTM4100 2026H**.
- **Show:**
  - Three cards: *Upload scans*, *Scores* and *RATs*. The RATs card lists each RAT
    with a status badge (*Scanning*, *Printed: coming up*, *Draft*) and **Details**,
    or **Edit draft** for a draft. The whole row is clickable. RAT 2 also has **Start review (3 flagged
    sheets)**.
  - RAT 1 is under *Closed RATs*.
- **Do:** Open **RAT 4 · Routing**, then **Edit the questions**.
- **Show:** The editor lists the problems: a question with no correct option, an
  unclosed `$`, an empty option. (*Import .md / .zip* in the editor replaces the draft
  with a file, after a warning that the work in it is lost.) Fix one and watch the list shrink. Math previews as
  you type. *Preview sheet* builds a sample iRAT sheet and, with a tRAT, a sample team
  sheet after it, and says how long each is.
- **Show:** The **Team RAT** box on the left: the switch turns the tRAT off (the iRAT
  only). With a tRAT, each question's header has **iRAT and tRAT**: a
  question can be on the iRAT only or the tRAT only, so the tRAT may drop some
  questions and add others.
- **Do:** Back on RAT 4's page (*Build sheets* at the top of the editor).
- **Show:**
  - The *Sheets* card says **The RAT will include a Team RAT**. *Change it in the
    editor* goes to the Team RAT box. This is decided while the RAT is a draft.
  - **Finalise** ends the draft: it locks the questions and builds the sheets, and
    asks first. Until a sheet is scanned, *Back to draft* or *Delete this RAT* (which
    asks twice) at the bottom of the page undoes it.
- **Do:** Open **RAT 3 · Transport layer**.
- **Show:**
  - The timeline at the top: *Questions › Finalise › Print › In class › Scan ›
    Review › Close*. The first three are done; *In class* is next.
  - The *Sheets* card says **Downloaded by Lars Lund** and when. That stops two TAs
    from printing the same stack.
  - *Scan and review* shows the upload now that the PDF is downloaded (before that,
    there is nothing to upload).
- **Do:** **Download the sheets (PDF)** and open it.
- **Show:** The PDF goes **team by team**: team 1's **Team RAT sheet** (the questions
  with the options in that team's own order, a QR code and a code to type), then the
  personal iRAT sheets of team 1's students (name, team, a QR code, the questions in a
  different order for each student), then team 2, and so on. Each team's stack is
  ready to hand out; the team sheet is held back until the iRAT is done.
- **Do:** The **cogwheel** › **Download all RATs (.zip)**.
- **Show:** Every RAT as Markdown with its images, a folder each: a backup, and it
  imports into another course as it is (*Import .md / .zip*). Import also takes RATs
  in **Frank's legacy format** (.txt files with a `figures/` folder of PDFs): they are
  converted, and the PDF figures become images.
- **Do:** Course page › **Copy from another course**.
- **Show:** Last year's RATs from the archived course are listed. A copy is a new
  draft, with nothing of last year's students in it. (Leave it, or delete the draft.)

### 3. In class: the tRAT on the students' phones (Tor, plus phones)

*Thursday. The students have done the iRAT on paper. Tor hands out the team sheets.*

You need the RAT 3 PDF from part 2, printed or on screen, and one or two phones (see
[Running the demo](#running-the-demo)).

- **Do:** On a phone, scan **team 1's** QR code (the first page of the PDF).
- **Show:** The phone says **"The tRAT hasn't started yet"**. No account and no app
  needed.
- **Do:** Sign in as `tor@example.org` on the computer. RAT 3 › *tRAT* card › **Open
  the tRAT**.
- **Show:**
  - You land on the **live view**: six team cards and the student list.
  - Within three seconds the phone shows the card by itself.
- **Do:** On the phone, tap a letter once.
- **Show:** It turns orange and says *Tap again*. A stray touch costs nothing. Tap it
  again: a star if it's right, a crossed-out letter if not, and the live view shows
  it too.
- **Show:** Only the **first** scratch on a question earns the point, as on the paper
  scratch cards. The phone never knows the answers: the server decides every scratch.
- **Do:** A second phone scans the same team 1 QR code.
- **Show:** Both phones show the same card. Scratch on one and the other follows. Then
  both choose a letter on the same question and tap at the same moment: **only one
  scratch counts**, and the other phone is told "Another phone scratched first" and
  shows the card as it is now.
- **Do:** Turn on flight mode on a phone and scratch.
- **Show:** "No connection. Trying again… (your scratch is kept)". Turn flight mode off
  and the scratch goes through, once.
- **Do:** In the live view, **Time limit** › 15 minutes › *Save*.
- **Show:** The live view counts up from the opening, and the phones count down to the
  limit. They stay at 00:00 when it runs out, unless *Close the tRAT by itself* is
  ticked: then the tRAT closes on its own.
- **Show:** The PDF has, after each team's QR sheet, a **question-only sheet** (teams of
  4: one sheet per two students, the QR sheet counted) so the team can share two and two.
- **Do:** On the computer, a team card › **Void a scratch**, with a reason.
- **Show:** A mis-tap the TA saw is undone, and the void is logged with who and why.
- **Do:** Answer all of team 1's questions.
- **Show:** The phone says **"Nice job, Team 1! You got X of 10 points. Your score is
  saved. You may close this tab now."**
- **Do:** **Close the tRAT**.
- **Show:** Every phone says the tRAT is closed, with the team's score. The *Students*
  list fills in: each student gets their team's score.
- **Show:** If a tRAT can't be held (no time, the network is down), **Cancel the tRAT**
  makes each student's iRAT score count for it instead (100 % iRAT). Anna's course in
  part 5 did that. Once a tRAT is closed it can't be cancelled; a RAT can still be
  left out of the scores.

### 4. After class: scanning and review (Tina)

*The iRAT sheets were scanned on a department printer into one PDF. Pages can be in
any order, upside down, with backs.*

- **Do:** Sign in as `tina@example.org`. On the course page, **Staff** shows who works
  on the course; a TA can look, but only the admin adds people. Open **RAT 2 ·
  Throughput**.
- **Show:** The timeline: *Scan* is current (22 of 24 sheets in). Under *Scan and
  review*: **19 of 24 sheets finished**, **Start review (3 flagged sheets)**, and
  *Upload more scans* for pages that turn up later.
- **Do:** **Start review**: it opens the first flagged sheet.
- **Show:**
  - Each flagged row has a crop of the paper: a row where the student changed their
    answer (a filled bubble, an X in another, the letter written beside the row), or
    left the row empty.
  - Answer with the keyboard: **A** to **E**, **0** for blank, **Enter** to accept and
    go on. Two TAs can review at once without taking the same sheet.
- **Do:** Back on RAT 2's page, under *Not scanned*: two students without a sheet.
- **Show:** **Give 0** (no sheet: 0 on the iRAT and the tRAT), **Give 0 to all** for
  everyone still in the list, or **Mark manually** (a score, or the answers row by row).
  Every change is logged. If a student given 0 was
  in class after all, their tRAT score can be set by hand in the live view.
- **Do:** RAT 2 › *tRAT* › **Live view**.
- **Show:** Team 1 has a voided scratch (hover it: who voided it and why). Under
  *Students*, one student on team 3 has a score **set by hand**: "Sat with team 2:
  the rest of team 3 was away".
- **Do:** Course page › **Scores**.
- **Show:**
  - The first column is each student's **Total**. Click *Student*, *Team* or *Total* to
    sort, and again to sort the other way. Then a column per RAT, and in each
    cell the student's **iRAT**, **tRAT** and the RAT's **total**: 70 % iRAT and 30 %
    tRAT. (Lars, as admin, has a **cogwheel** there: the weighting, and *the best n
    RATs count*, so a student's worst RATs can be left out of their total; those cells
    are greyed out in their row.)
  - A RAT that isn't ready is greyed out and says why: RAT 2 has sheets not finished,
    RAT 3 has nothing scanned. Greyed-out RATs aren't in the totals.
  - **Download scores (CSV)** has only the ready RATs.
- **Do:** Finish RAT 2: review the three flagged sheets and **Give 0** to the two
  students without one. Then, at the bottom of RAT 2's page, **Close this RAT**.
- **Show:**
  - *Close this RAT* is always there, but greyed out until every sheet is finished
    (hover it to see why). A TA can close a RAT; keep the paper sheets until the
    semester is over.
  - In **Scores**, RAT 2 is no longer greyed out, and it counts in the totals.

### 5. Another course, another lecturer (Anna, then Tor)

- **Do:** Sign in as `anna@example.org`.
- **Show:** Anna sees only **TTM4200**. Courses don't see each other.
- **Do:** Open **RAT 1 · Security basics**.
- **Show:**
  - The tRAT is **Cancelled**: the Wi-Fi went down after two questions.
  - In **Scores**, RAT 1's tRAT is "-", and its total is the iRAT alone (100 % iRAT).
    The student given 0 has 0.
- **Do:** At the bottom of the RAT's page, **Close this RAT**.
- **Show:** The scores are final, and the scan images are deleted.
- **Do (optional):** Sign in as `tor@example.org`.
- **Show:** Tor's home page shows **both** TTM4100 and TTM4200. One account, a role on
  each course.

### 6. The end of the semester (Lars, then Frida)

- **Do:** As Lars, TTM4100 2026H › the **cogwheel** › *End the course* › **Archive**.
  Read the dialogue, then **Cancel** (archiving would end the demo).
- **Show:**
  - **Kept:** the RATs (questions and options), read-only, to copy next year.
  - **Deleted:** the roster, sheets, scans, answers, scores and uploads.
  - The course's TAs lose access, and the account of a TA with no other course is
    deleted.
  - It happens 24 hours later, so a mistake can still be undone (*Keep the course*).
- **Do:** Home › **Archived courses** › TTM4100 2025H.
- **Show:** Last year's course is read-only. Its RATs are there; its students aren't.
- **Do:** Sign in as `frida@example.org`.
- **Show:** "Wrong e-mail or password": her account is gone. If Lars adds her as a TA
  next semester, she gets a new account and a link to set a password.

---

## How the demo is made

`demo/make_demo.py` builds the demo through the site's own code, as people would have
used it:

- **Accounts, courses and rosters** are made in the database: the people above, and
  made-up students in numbered teams.
- **The RATs** are imported from the Markdown files in `demo/rats/` (one is a `.zip`
  with a figure), as *Import .md / .zip* does.
- **The sheets** are built with pdflatex, as *Finalise* does: team by team, each
  team's sheet before its students' sheets.
- **The tRATs** are played out: each team "scratches" through the same check the
  phones use, right first time about two times in three.
- **The scans** are simulated. The real PDF's pages are filled in like a class would
  (each student right with their own probability; a few change an answer or skip a
  row), turned, shifted, made a little noisy, shuffled and saved as one scanned PDF
  (`tests/scan_sim.py`). Then they are **uploaded and read by the site's real reader**,
  so the flagged rows and crops are what the reader really saw.
- **The review** is done as a TA would do it: flagged rows answered and accepted,
  except on RAT 2, where three sheets are left for the story.
- **Last year's course** goes through a whole semester and is then archived. That
  takes its TAs off it and deletes Frida's account.

Where to look in the code: `yarats/web/workflow.py` (a RAT's seven steps, and when it
can be closed), `trat.py`, `scratch.py` and `tratpages.py` (the tRAT), `results.py`
(the scores table, totals and weighting), `store.py` (`archive_course`, `_drop_staff`,
`_forget_if_courseless`: what archiving does to staff and accounts), `admin.py`
(*Accounts*, *Staff*). The plans and decisions are in `docs/` (start with
[docs/architecture-plan.md](../docs/architecture-plan.md) and
[docs/trat-plan.md](../docs/trat-plan.md)).

**Not in the demo yet:**

- The Canvas file is still made from the scores CSV outside the site
  ([docs/canvas.md](../docs/canvas.md)).
- The demo runs over plain HTTP on a laptop. The campus server, with HTTPS and
  backups, doesn't exist yet.
