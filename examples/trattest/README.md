# User test: the tRAT with two phones

One computer is the **TA** (and the course admin). Two phones are **students**, on the
same team or on different teams. A phone can be a second student on the same phone
through a private tab or another browser.

Each step says what to do and what you should see. Tick the box when it works.
Write what actually happened under **Notes**, and anything slow, unclear, ugly or
annoying under **UX**. Leave a field empty if there's nothing to say.

The class (made by the setup script): **team 1** Ane Holm and Sindre Vik, **team 2**
Thea Moen and Jonas Berg, **team 3** Ida Lie and Omar Ali. The RAT is *RAT 3 · Transport
layer*, 10 questions, a draft with a tRAT.

| Device | Plays | Signs in as |
| --- | --- | --- |
| Computer | TA and course admin | `admin@example.com` / `trat-test-2026` (or `ta@example.com`, same password) |
| Phone A | a student on team 1 | nothing: the team sheet's QR code is the way in |
| Phone B | a second student on team 1, later team 2 | nothing |

---

## 0. Setup (computer)

The phones must reach the computer. Use **the same Wi-Fi for all three, not eduroam**
(eduroam keeps devices from reaching each other): home Wi-Fi, or a phone's hotspot that
the computer and the other phone join. (With the campus server this won't matter.)

```
rm -rf out/trattest
python -m tests.trat_setup out/trattest
yarats-web --data out/trattest --host 0.0.0.0 --port 8001
```

- [ ] The server prints a line *On the network: http://&lt;address&gt;:8001/*. If macOS asks
      whether Python may accept incoming connections, allow it. (If it says the address
      is in use, an older server is still running: stop it first.)
- [ ] On the computer, open **that network address, not localhost**. The team sheets'
      QR codes link to the address you build them from.
- [ ] On a phone, open the same address. It shows the sign-in page, so the phone can
      reach the server. (Don't sign in on the phones.)

Network address used: `http://_______________:8001`

**Notes:**
>

## 1. The RAT's steps, and building (computer, as admin)

- [ ] Sign in as `admin@example.com`. Course **TRAT1000 2026H**. The RAT's card says
      **Draft**, with the steps *Questions · Build · Print · In class · Scan · Close*
      under it, and a button for the next thing to do.
- [ ] Open **RAT 3 · Transport layer**. At the top, six steps; *Questions* is the
      current one. The *Sheets* card says **With a tRAT**, with a button *No tRAT for
      this RAT*. (Try it, then *Add a tRAT* to get it back.)
- [ ] **Build sheets for 6 students and their teams**. A confirm says that this ends the
      draft, and how to undo it. Build. The page reloads until the PDF is ready.
- [ ] The steps: *Questions* and *Build* are done, *Print* is current. The course page's
      card says **Built: download and print**.
- [ ] **Download the sheets (PDF)**. The page now says **Downloaded by Ada Admin** (when),
      with a warning to check before printing again. *Print* is done, and the card says
      **Printed: ready for class**.
- [ ] Open the PDF: the 6 students' iRAT sheets first, then **one team sheet per team**:
      *Team N*, the instructions, a QR code with a code under it (`ABCD-EFGH-J`), the
      questions. Team 1's and team 2's options are in a different order.
- [ ] Print the team sheets, or leave the PDF on the computer's screen to scan from.

**Notes:**
>

**UX** (the steps, the build warning, the download note, the sheets):
>

## 2. Before the tRAT opens (phone A, team 1)

- [ ] Scan team 1's QR code with phone A and open the link. It says **"The tRAT hasn't
      started yet"**, with *Team 1* and the RAT in the header. Leave it there.
- [ ] On the computer, the RAT's page has a **tRAT** card: *Ready*, the teams, **Open the
      tRAT**, *Live view* and *Cancel the tRAT*. Click **Open the tRAT**. You land on the
      **live view**: three team cards, and the student list.
- [ ] Within about 3 seconds **phone A shows the card by itself**: 10 questions, letters
      A–D, "0 of 10 points so far".

**Notes:**
>

**UX:**
>

## 3. One phone scratches (phone A)

- [ ] Tap **B** on question 1 **once**: orange, "Tap again". Wait 4 seconds: it goes away.
- [ ] Tap a letter **twice**: a spinner, then a star (right) or a crossed-out letter
      (wrong), and a message at the bottom.
- [ ] Find question 1's right letter. The other letters grey out; the question says
      *1 point* (right first) or *0 points: not the first scratch*. The header's score
      follows.
- [ ] The live view shows the same scratches within about 3 seconds.

**Notes:**
>

**UX** (two taps: too slow? too easy by mistake? colours and messages clear?):
>

## 4. Two phones, the same team (team 1)

- [ ] Phone B scans team 1's QR code: the same card, with the scratches made so far.
- [ ] Phone B scratches question 2. **Phone A shows it within about 3 seconds.**
- [ ] The live view says team 1 has *2 phones*.

**Notes:**
>

**UX:**
>

## 5. The race: both phones at once (team 1)

Pick a question nobody has scratched yet, say question 4.

- [ ] Phone A taps **A** once and phone B **C** once (both orange). On three, both tap again.
- [ ] **Only one** scratch is made. The other phone says **"Another phone scratched
      question 4 first. Here is the card as it is now."** (or that the question is
      answered already, if the first was right), and shows the first phone's scratch.
- [ ] Again with **the same letter** on both phones: one scratch, no error.
- [ ] Tap once on phone A (orange), then scratch that question on phone B. When phone A
      updates, its orange choice is gone.

Which phone won the race, and what did the other say?
>

**Notes:**
>

**UX** (was it clear what happened on the phone that lost?):
>

## 6. Two teams, and the code (phone B)

- [ ] On phone B, a **private tab**: scan **team 2's** QR code. Its own card, 0 points.
      The right letters differ from team 1's.
- [ ] Open `http://<network address>:8001/t` and type **team 3's** code in lowercase,
      without dashes: team 3's card. A made-up code says no team sheet has it.

**Notes:**
>

**UX** (typing the code on a phone):
>

## 7. A dropped connection (phone A)

- [ ] Flight mode on. Scratch a letter: a yellow bar says **"No connection. Trying
      again… (your scratch is kept)"**.
- [ ] Flight mode off: within a few seconds the scratch goes through, once (check the
      live view).

**Notes:**
>

**UX:**
>

## 8. Finishing a card (phone A, team 1)

- [ ] Answer the rest of team 1's questions. After the last one, the card gives way to
      **"Nice job, Team 1! You got X of 10 points. Your score is saved. You may close
      this tab now."**
- [ ] Phone B, still on team 1 in its normal tab, shows the same within about 3 seconds.

**Notes:**
>

**UX** (is it clear that it's done and saved?):
>

## 9. Voiding a mis-tap (computer, live view)

- [ ] On team 2's card, **Void a scratch**: pick one, write why ("mis-tap"), **Void**,
      confirm. The chip is struck through, the points are counted again, and on team 2's
      phone that letter can be scratched again (within about 3 s).
- [ ] Void team 1's last right scratch: team 1's phones go back from *Nice job* to the
      card, with that question open again.
- [ ] There is no way for a TA to scratch for a team.
- [ ] While a *Void a scratch* box is open, the live view doesn't refresh under you.

**Notes:**
>

**UX:**
>

## 10. Students' scores, closing and the scores page (computer)

- [ ] On the RAT's page under *Not scanned*, mark **Ida Lie** (team 3) **Absent**.
- [ ] Live view › *Students*: **Thea Moen** (team 2) sat with team 1 today: **Set by
      hand**, team 1's points, reason "sat with team 1".
- [ ] **Close the tRAT**, confirm. Both phones show **"The tRAT is closed. You got X of 10
      points. Your score is saved…"** within about 3 seconds.
- [ ] *Students*: Ane and Sindre get team 1's score, Thea her own, Jonas team 2's, Ida
      **0** (absent), Omar team 3's.
- [ ] The RAT's steps: *In class* is done, *Scan* is current. The course card says
      **Scanning**… or what fits.
- [ ] Course page › **Scores**: columns **iRAT 3** and **tRAT 3**. iRAT 3 is **greyed
      out**, saying why (sheets not finished); tRAT 3 isn't. Hover a header too.
- [ ] **Download scores (CSV)**: only the *tRAT 3 (of 10)* column, since the iRAT isn't
      finished.
- [ ] Under *iRAT 3*, **Leave out**: both columns grey out ("Left out by hand") and the
      download has no RAT columns. **Take back in**.

**Notes:**
>

**UX:**
>

## 11. Cancelling, and undoing a build (computer)

- [ ] On the RAT's page, **Open the tRAT again**, then **Cancel the tRAT** and confirm.
      The phones say **"The tRAT is cancelled. It doesn't count: your iRAT score counts
      for it instead."** On the scores page, tRAT 3's cells follow the iRAT (empty until
      a sheet is finished; Ida's 0), except Thea's, set by hand.
- [ ] **Open the tRAT again** undoes the cancel: the cards come back. Close it.
- [ ] Course page: **Copy from another course**, and pick this course's RAT 3. Build the
      copy. At the bottom of its page: **Back to draft** and
      **Delete this RAT**, since nothing is scanned. Delete it: it's gone, and isn't in
      the scores.
- [ ] RAT 3 has scratches, so its page has neither of those buttons, and no *Build all
      again*.

**Notes:**
>

**UX:**
>

---

## Overall

How did it feel as a **student** on the phone?
>

How did it feel as the **TA** at the computer?
>

Do the steps on the RAT's page and the course page match how you work?
>

What would go wrong in a real class of 15–20 teams?
>

Should the phone show the question text, or are the numbers enough with the paper beside it?
>

Anything missing (sound or vibration on a scratch, a timer, a projector view, …)?
>

## Bugs found

| Step | What happened | What you expected |
| --- | --- | --- |
| | | |

## If you need to start over

Stop the server (Ctrl-C), then `rm -rf out/trattest` and run the setup again. On another
network, *Back to draft* (before anyone scratches) and build again: the new QR codes
use the address you are on.
