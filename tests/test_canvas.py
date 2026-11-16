"""Canvas CSV files: gradebook export, group roster export, upload for Grades > Import.
The fixtures are fictional and follow the format of real NTNU exports."""
import csv
from pathlib import Path

import pytest

from yarats.build_sheets import plan_sheet, render_sheet
from yarats.canvas import (
    display_name,
    read_gradebook,
    roster_from_groups,
    scores_from_results,
    team_of,
    write_upload,
)
from yarats.ratfile import RatFileError, load_rat, load_roster

FIX = Path(__file__).parent / "fixtures" / "canvas"


def test_gradebook_export_is_read():
    gb = read_gradebook(FIX / "gradebook.csv")                 # with an Excel BOM
    assert gb.identity == ["Student", "ID", "SIS Login ID", "Section"]
    assert [(a.id, a.name, a.points_possible) for a in gb.assignments] == [
        ("1001", "Team Quiz Unit 1", 100.0), ("1002", "Individual Quiz Unit 1", 100.0),
        ("1004", "Individual Quiz Unit 2", 10.0)]               # read-only totals are not assignments
    assert [s.canvas_id for s in gb.students] == ["501", "502", "503", "504"]   # posting row skipped
    assert gb.by_canvas_id()["502"].scores == {"1001": 80.0, "1002": None, "1004": None}
    assert gb.assignment("individual quiz unit 2").id == "1004"
    assert gb.assignment("1001").name == "Team Quiz Unit 1"
    with pytest.raises(RatFileError, match="several"):
        gb.assignment("Individual Quiz")


def test_group_roster_becomes_the_sheet_roster():
    students = roster_from_groups(FIX / "groups.csv")
    assert [(s.id, s.name, s.student_no, s.team) for s in students] == [
        ("501", "Kari Nordmann", "karinor", "2"),
        ("502", "Øystein Ås", "oysteas", "2"),
        ("503", "Ingrid Bakke", "ingribak", "10"),
        ("504", "Jonas Lie", "jonaslie", None)]                 # no group
    assert load_roster(FIX / "groups.csv") == students          # .csv rosters go through canvas.py
    assert display_name("Prince") == "Prince" and team_of("Blue whales") == "Blue whales"


def test_sheet_prints_only_name_and_team():
    rat = load_rat(Path(__file__).parent.parent / "examples" / "test_example.json")
    tex = render_sheet(rat, plan_sheet(rat, roster_from_groups(FIX / "groups.csv")[0]))
    assert "name={Kari Nordmann}" in tex and "team={2}" in tex
    assert "karinor" not in tex and "studentno" not in tex


def test_upload_has_only_scored_students_and_round_trips(tmp_path):
    gb = read_gradebook(FIX / "gradebook.csv")
    unit2 = gb.assignment("Individual Quiz Unit 2")
    out = tmp_path / "upload.csv"
    rep = write_upload(gb, [(unit2, {"501": 8.0, "503": 9.5, "999": 5.0})], out)
    rows = list(csv.reader(out.open(encoding="utf-8")))
    assert rows[0] == ["Student", "ID", "SIS Login ID", "Section", "Individual Quiz Unit 2 (1004)"]
    assert rows[1] == ["    Points Possible", "", "", "", "10.00"]
    assert rows[2:] == [["Nordmann, Kari", "501", "karinor@example.no", "TTM0000-26H", "8.00"],
                        ["Bakke, Ingrid", "503", "ingribak@example.no", "TTM0000-26H", "9.50"]]
    assert (rep.written, rep.not_in_gradebook, rep.without_score) == (2, ["999"], 2)
    back = read_gradebook(out)                                  # Canvas reads it like an export
    assert {s.canvas_id: s.scores["1004"] for s in back.students} == {"501": 8.0, "503": 9.5}


def test_results_are_scaled_and_only_confirmed_sheets_count(tmp_path):
    res = tmp_path / "results.csv"
    res.write_text("student_id,name,student_no,team,sheet_id,status,irat_points,irat_max,pending_rows\n"
                   "501,Kari,karinor,2,X,done,7,10,\n"
                   "502,Øystein,oysteas,2,Y,to_confirm,9,10,\n"
                   "503,Ingrid,ingribak,10,Z,not_scanned,,10,\n", encoding="utf-8")
    assert scores_from_results(res, 100) == {"501": 70.0}
