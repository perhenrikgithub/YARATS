# Roadmap

Planned and possible features, most likely first. None is started unless it says so.
When one is built, move it to [website.md](website.md) (and its reasons to
[decisions.md](decisions.md)).

## Before the first real class

- **A restore drill** on the server, and **the privacy review** with the department
  (the checklist in [deploy.md](deploy.md), *Before real students' data goes in*).
- **Test the score import in Canvas** on the real class in January 2027: download the
  scores CSV (or `python -m yarats.canvas upload`), import it under Grades > Import, and
  check that Canvas matches students and assignments and shows the right scores. Not yet
  tried on a real Canvas course (no test class). Until it is, check the preview Canvas
  shows before saving.

## Planned

- **Auto-deploy on merge** (researched 2026-12-15): a systemd timer on the server checks
  `origin/main` every 10 minutes and runs `deploy/update.sh` when it moved, but only
  outside teaching hours and when no tRAT is open, no upload is being read and no
  sheets are building (the query in `docs/agents/operations.md`). Alert if the site
  isn't healthy afterwards. Later: CI running the Docker `test` target, and deploying
  only green commits.

## Potential

- **Results by e-mail** (assessed 2026-12-02): after a RAT is closed, each student gets
  their iRAT, tRAT and total. Through NTNU's Microsoft 365 (an internal SMTP relay or the
  Graph sendMail API limited to one mailbox IT creates), never an outside mail service
  or a mailbox password. Preview and confirm, a log of what went to whom, corrections
  only to those whose score changed, about 30 messages a minute. First check whether
  Canvas's own notifications are enough, and how the department registers it as
  processing of personal data.
- **A question's results across years**: a copied question already carries its scoring
  history; the copy could add the source RAT's results ("TTM4100 2026V · RAT 3: 41 %
  correct, hard").
- **A per-tag report for a semester** (questions have `tags`, unused so far).
- **The tRAT's per-question results** on the results page (the live view has its own
  counts).
- **Remember the results export's options** per lecturer.
- **A question bank** shared between RATs (would move questions into their own tables).
- **Feide sign-in** through OIDC, beside passwords.
- **Reading scans in their own process** at low priority, if reading ever slows the
  site (today it adds tens of ms).
