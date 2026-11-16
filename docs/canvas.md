# Canvas by CSV

No Canvas API or developer key is needed: the lecturer exports two files from
Canvas and imports one back. Everything is matched on the Canvas user id, never
on names. Code: `yarats/canvas.py`; fictional examples in `tests/fixtures/canvas/`.

## In: roster and teams

**People > Groups >** the group set **> Import > Download Course Roster CSV.**
Columns `name, canvas_user_id, login_id, sections, group_name, canvas_group_id`
(plus `user_id` where an SIS is used). One row per student; students without a
group have an empty `group_name`.

Use it directly as the roster when building sheets:

```
yarats-build examples/test_example.json roster_from_canvas.csv -o out
```

- The sheet shows only the name, as "First Last" (Canvas exports "Last, First"),
  and the team. No username or student number is printed. The site keeps the
  login name (without `@ntnu.no`) to help staff find a student.
- "Team 3" becomes team 3, so sheets sort by team number; other group names are
  printed as they are.
- The answer key stores the Canvas user id for each sheet, which is what the
  upload is matched on.

## In: the gradebook (which columns exist)

**Grades > Export > Export Entire Gradebook.** Columns `Student, ID, SIS Login ID,
Section` (some institutions add `SIS User ID`), then one column per assignment
named `<name> (<assignment id>)`, then read-only totals. Row 2 can hold the
posting policy (`Manual Posting`), row 3 `Points Possible`.

```
python -m yarats.canvas columns grades_export.csv
```

lists the assignments with their ids and points, e.g. `32350  Individual Quiz Unit 3 (100.00 points)`.

## Out: scores for Grades > Import

```
python -m yarats.canvas upload --gradebook grades_export.csv \
    --assignment "Individual Quiz Unit 3" --results irat_results.csv -o canvas_upload.csv
```

`--results` is the scanning site's *Download results* CSV. The file written:

- keeps the gradebook's own identity columns (`Student, ID, SIS Login ID, Section`)
  and adds the chosen assignment column with its id, so Canvas fills the existing
  assignment instead of creating a new one;
- has a `Points Possible` row, and scores as a percentage of it (7/10 on a
  100-point assignment is 70.00; on a 20-point assignment, 14.00);
- has a row only for students with a **confirmed** sheet. Everyone else is left
  out rather than given an empty cell, so an import can never clear a grade.

In Canvas: **Grades > Import**, choose the file. Canvas shows every change before
saving and marks lowered grades in red; then **Save Changes**.

What Canvas does with the file (from Instructure's guide and university help
pages): read-only and reserved columns are ignored; existing assignments are
recognised by the id in parentheses; a column without an id creates a new
assignment, unless the course uses grading periods; grades in a closed grading
period can't be changed; posting policy and comments can't be changed by import.
Files with special characters should be UTF-8, which is what YARATS writes.

## Weighting

The final grade is computed in Canvas, not in YARATS. Put the *Individual Quiz*
columns in one assignment group and the *Team Quiz* columns in another, and turn
on "Weight final grade based on assignment groups" (e.g. 70% and 30%). YARATS
exports the two columns per RAT and never a weighted total, which Canvas would
count as one more assignment.

- A student who missed the iRAT gets no tRAT score from YARATS (spec, section 7).
- If a tRAT is cancelled but the iRAT was held (rare: normally both are
  cancelled together), YARATS exports each student's iRAT percentage in that
  week's *Team Quiz* column too. The week then counts 70% × iRAT + 30% × iRAT,
  which is the iRAT, so the iRAT counts for that week. Nothing needs changing in
  Canvas. This relies on every quiz column having the same points possible
  (100 today), so that each is worth the same within its group.

## Later

The website will do the same from its pages: upload the two exports, link each
RAT to its *Individual* and *Team* columns, and download one file with both
(phases 2 and 5 in `docs/architecture-plan.md`).
