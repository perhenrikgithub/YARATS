# UX test: one course, start to end

A walk through everything the site does, with a fictional class of three
(`groups.csv`) and three quizzes in Markdown. Each step says who does it and what you
should see. Tick the boxes, and note anything that is slow, unclear or ugly.

| File | What it is |
| --- | --- |
| `groups.csv` | Canvas group roster: Ane Holm and Sindre Vik (team 1), Thea Moen (team 2). The same all semester. |
| `groups_late_joiner.csv` | the same, and Hedda Engen, who joined late (team 2) |
| `rat01_networks.md` | RAT 1, 8 questions, math and formatting: imports cleanly |
| `rat02_with_figure.zip` | RAT 2, 4 questions, a figure in `images/`: imports cleanly |
| `rat03_needs_fixing.md` | RAT 3, written in a hurry: the import and the editor list what's wrong |

You need three sign-ins at once: a normal browser window (**site admin**), a private
window (**course admin**) and another browser (**TA**).

## 0. Start a fresh site

```
yarats-web --data out/uxtest adduser you@example.com --name "Your Name" --site-admin
yarats-web --data out/uxtest --port 8001
```

Open http://localhost:8001 and sign in as yourself. `out/` isn't in git; delete
`out/uxtest` to start over.

## 1. Create the course (site admin)

- [ ] Home: *Create a course*. Code `test1000`, semester `2026h`, an icon, name "UX test",
      first admin `admin.ux@example.com`, name "Ada Admin".
      Expect: "TEST1000 2026H is created", and a one-time link for Ada.
- [ ] The course card is on the home page, with its icon.

## 2. The course admin (private window)

- [ ] Open Ada's link, set a password (10 characters or more). You land on the course.
- [ ] *Staff*: the form says *Add a TA*, with no role to pick. Add `ta.ux@example.com`,
      "Tor TA". Expect a link for Tor. Your own row shows *Admin* as a label, with no Remove.
- [ ] *Help*: you're "Admin on TEST1000 2026H", and the Admin chips are highlighted.

## 3. The TA (other browser)

- [ ] Open Tor's link, set a password.
- [ ] Home: *Create a course* is greyed out, with a reason when you hover it.
- [ ] The course page has *Upload scans* and *Scores*, but no *Students*, *Staff*, cogwheel
      or *New RAT*.
- [ ] *Help*: the TA chips are highlighted.

## 4. Students (course admin)

- [ ] *Students*: upload `groups.csv`. Expect "3 students in 2 teams" and 3 new. Nothing
      is saved until *Save these changes*.
- [ ] Save. The list is grouped by team, with the Canvas path shown.

## 5. The quizzes (course admin)

- [ ] Course page: download *the Markdown template*. It opens in a text editor as RAT 1
      with two example questions.
- [ ] *Import .md / .zip*: choose `rat01_networks.md`. It opens straight in the editor
      as **RAT 1 · Computer networks**, 8 questions, no problems. Check the math in
      questions 2, 6 and 7, bold in 1, italic and `code` in 3, the notes on 1 and 7.
- [ ] Back on the course page, import `rat02_with_figure.zip`. **RAT 2 · Throughput**
      opens, with the figure (Host A, Router, Host B) under question 1.
- [ ] Import `rat03_needs_fixing.md`. Expect a page "Imported 1 RAT" with five things
      to look at: the date (line 4), line 5 not understood, question 2 with two options
      marked, text after the options in question 3, question 5 with too few options.
- [ ] Open it in the editor. Problems: question 1 has no correct option, question 4 an
      unclosed `$`, question 5 an empty option. Fix them and watch the list empty.
      (Or delete the draft: *Delete draft*.)
- [ ] RAT 1: *Preview sheet* shows one sheet as it prints and says how long it is.
- [ ] RAT 2: *Download .md* gives a `.zip` (it has an image). Import it again: it
      becomes RAT 4, and the page says "RAT 2 exists already in the course: this is
      RAT 4". Delete that draft afterwards.
- [ ] Try importing two files at once (`rat01_networks.md` and the zip): one card per RAT.
      Delete the extra drafts.

## 6. Sheets (course admin, then the TA)

- [ ] RAT 1's page: *Build sheets for 3 students*. When it's done, the PDF can be
      downloaded and the length is shown (one A4 sheet per student).
- [ ] As the TA: the same PDF downloads, but there's no *Build sheets*.

## 7. Fill in and scan

On paper: print the PDF two-sided, then
- Ane: answer every row,
- Sindre: answer every row, but change one answer (fill a bubble, X in another, write
  its letter beside the row) and leave one row empty,
- Thea: don't hand it in (leave it out of the stack),

and scan the stack as the site's *How to scan* page says.

Or without paper, from the repository folder:

```
python -m tests.fake_scan ~/Downloads/<the sheets PDF> -o out/uxtest-scans.pdf
```

It does the same: one sheet answered, one with a changed answer or an empty row, one
student left out, the pages turned and shuffled. (With a bigger class it also leaves
a sheet blank and scuffs a QR code.)

## 8. Upload and review (TA)

- [ ] Drop the PDF on *Upload scans*, on the course page or on RAT 1's page. A progress
      page, then RAT 1's sheets.
- [ ] Expect: **1 of 3 sheets finished**, and the sections *Flagged* 1, *Clean* 1,
      *Not scanned* 1 (Thea).
- [ ] *Review 1 flagged sheet*: answer the open rows with the keyboard (A to E, 0 for
      blank, arrow keys, Enter to accept). Then you're back at the list: 2 of 3.
- [ ] *Not scanned*: *Sheet missing (mark 0)* for Thea, then *Undo*, then *Mark manually*
      with a score (or *enter the answers row by row*). 3 of 3.
- [ ] Upload the same PDF again. Expect the sheets to be "scanned again, read the same".
- [ ] (On paper, to see *Couldn't read*: scribble over the QR code of a spare printed
      sheet, scan it, upload. Pick the student from the page image, *Assign*.)
- [ ] (Two TAs: open the same flagged sheet in two browsers. The second is told who has it.)

## 9. Someone joins late (course admin, optional)

- [ ] *Students*: upload `groups_late_joiner.csv`. Expect 1 new (Hedda Engen) and 3
      unchanged. Save.
- [ ] RAT 1's page: *Build sheets for 1 student without one*. Only Hedda's sheet is added,
      and the others' sheets keep their ids.

## 10. After the RAT (course admin)

- [ ] RAT 1, *Questions and scoring*: question 7 (the formula) turned out unclear.
      *Scoring*: tick a second option, give a reason, save. The confirm says how many
      scores change and the average before and after.
- [ ] The RAT's page now shows *Scoring adjusted*. On the course page, *Scores* shows
      every student and RAT. Download the CSV, change the scoring again, and the course
      page says the download is out of date.
- [ ] Make another question not count. The maximum drops by one for everyone.
- [ ] Fix a typo in a question's text, near the end of a long one. It's saved and shows
      in *Changes since the sheets were built*, with only the changed part marked.
      Printed sheets keep the old text.
- [ ] *Close this RAT* at the bottom of its page. The scan images are deleted, and the
      scores stay.

## 11. Next semester (course admin)

- [ ] Home: *Create a course* (an admin may): `test1000`, `2027v`. You're its admin.
- [ ] *Copy from another course*: TEST1000 2026H's RATs are listed first, and RAT 1 says
      how many of its questions had a scoring change. Copy it: a draft with the
      questions and notes, no date, none of the old students, "Copied from TEST1000
      2026H · RAT 1" in the sidebar, and a warning on the questions whose scoring you
      changed. *Checked, hide this* removes a warning.

## 12. Ending (course admin, then the site admin)

- [ ] TEST1000 2026H: the cogwheel › *End the course* › *Archive*. Everyone on the course sees when
      it happens (in 24 hours). *Keep the course* undoes it. Archive again.
- [ ] As the course admin, there's no *Delete* for a course.
- [ ] As the site admin: delete TEST1000 2027V. Same 24 hours, and *Keep the course* works.

## What to write down

For each step: did it do what the box says, was it obvious what to do, what did you
expect instead. Screenshots help.
