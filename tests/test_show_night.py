"""Tests for Show-Night persistent scoring + CSV/Anki interchange (v1.1)."""
from __future__ import annotations

import csv
import io

from tests.conftest import _SandboxSafeSelectorLoop  # noqa: F401  (loop fixture parity)
from backend.show_night import ShowNightEngine
from backend.interchange import parse_set_csv, set_to_csv, set_to_anki_tsv


def _engine(tmp_path):
    return ShowNightEngine(db_path=tmp_path / "show.sqlite3")


def test_session_scoring_standings_and_tiebreak(tmp_path):
    eng = _engine(tmp_path)
    sess = eng.create_session("Round 1", "Friday Final", ["Alpha", "Beta", "Gamma"])
    sid = sess["id"]
    assert sess["teams"] == ["Alpha", "Beta", "Gamma"]

    eng.record_event(sid, "Alpha", 1, "POUNCE_HIT")     # +10
    eng.record_event(sid, "Beta", 1, "POUNCE_MISS")     # -5
    eng.record_event(sid, "Beta", 1, "BOUNCE_HIT")      # +10 -> Beta 5
    eng.record_event(sid, "Gamma", 1, "DIRECT_HIT")     # +10, tie with Alpha on score+hits
    eng.record_event(sid, "Alpha", 2, "MANUAL", delta=-3)  # Alpha 7

    snap = eng.get_session(sid)
    standings = snap["standings"]
    assert [r["team_name"] for r in standings] == ["Gamma", "Alpha", "Beta"]
    assert standings[0]["score"] == 10 and standings[1]["score"] == 7
    assert standings[2]["pounce_accuracy_pct"] == 0.0
    assert [r["rank"] for r in standings] == [1, 2, 3]

    q1 = snap["question_stats"][0]
    assert q1["cracked"] is True and q1["hits"] == 3 and q1["pounce_misses"] == 1

    # Undo removes the most recent event only.
    undone = eng.undo_last(sid)
    assert undone["action"] == "MANUAL"
    assert eng.get_session(sid)["standings"][1]["score"] == 10


def test_shared_rank_on_exact_tie(tmp_path):
    eng = _engine(tmp_path)
    sid = eng.create_session("R", "T", ["A Team", "B Team"])["id"]
    eng.record_event(sid, "A Team", 1, "POUNCE_HIT")
    eng.record_event(sid, "B Team", 1, "POUNCE_HIT")
    ranks = {r["team_name"]: r["rank"] for r in eng.get_session(sid)["standings"]}
    assert ranks == {"A Team": 1, "B Team": 1}  # competition ranking 1,1


def test_persistence_across_engine_instances_and_rename(tmp_path):
    db = tmp_path / "show.sqlite3"
    sid = ShowNightEngine(db_path=db).create_session("R", "T", ["Old Name"])["id"]
    ShowNightEngine(db_path=db).record_event(sid, "Old Name", 1, "DIRECT_HIT")

    eng2 = ShowNightEngine(db_path=db)  # e.g. server restarted mid-quiz
    eng2.rename_team(sid, "Old Name", "New Name")
    snap = eng2.get_session(sid)
    assert snap["teams"] == ["New Name"]
    assert snap["standings"][0]["team_name"] == "New Name"
    assert snap["standings"][0]["score"] == 10

    eng2.add_team(sid, "Latecomers")
    assert "Latecomers" in eng2.get_session(sid)["teams"]
    assert "New Name" in eng2.results_markdown(sid)
    assert "Latecomers" in eng2.standings_csv(sid)


def test_csv_roundtrip_alias_headers_and_bad_rows():
    text = (
        "Question,Answer,Category,Notes\n"
        '"This device played 99 red balloons, identify X.","Nena",Music,"99 Luftballons"\n'
        "Malformed row with no answer,\n"
        "Q?,A?,General,\n"
    )
    valid, errors = parse_set_csv(text)
    assert len(valid) == 2
    assert valid[0]["target_answer"] == "Nena"
    assert any(e["row"] == 3 for e in errors)

    roundtrip, rt_errors = parse_set_csv(set_to_csv(valid))
    assert rt_errors == []
    assert [v["question_text"] for v in roundtrip] == [v["question_text"] for v in valid]


def test_anki_tsv_format():
    tsv = set_to_anki_tsv([
        {"question_text": "Capital of France?", "target_answer": "Paris",
         "category": "Geography", "funda_notes": "Eiffel Tower city"}
    ])
    lines = tsv.strip().splitlines()
    assert lines[0] == "#separator:tab"
    front, back, tags = lines[-1].split("\t")
    assert front == "Capital of France?"
    assert "Paris" in back and "Eiffel Tower" in back
    assert "geography" in tags


def test_csv_import_endpoint_dedupes_and_reports(tmp_path):
    import asyncio
    from backend.set_manager import QuizSetManager
    from backend import main as main_mod

    # Isolate the endpoint's set manager onto a throwaway DB.
    original = main_mod.set_manager
    main_mod.set_manager = QuizSetManager(db_path=tmp_path / "sets.sqlite3")
    try:
        payload = {
            "set_name": "Imported Via CSV",
            "csv_text": (
                "question,answer,category\n"
                "First computer programmer?,Ada Lovelace,Tech\n"
                "First computer programmer?,Ada Lovelace,Tech\n"
                ",Missing question,\n"
            ),
        }
        res = asyncio.run(
            main_mod.import_set_csv(payload), loop_factory=_SandboxSafeSelectorLoop
        )
        assert res["imported"] == 1
        assert res["skipped_duplicates"] == 1
        assert len(res["errors"]) == 1

        rows = list(csv.DictReader(io.StringIO(main_mod.set_manager.get_set_questions("Imported Via CSV")[0] and set_to_csv(main_mod.set_manager.get_set_questions("Imported Via CSV")))))
        assert rows[0]["target_answer"] == "Ada Lovelace"
    finally:
        main_mod.set_manager = original
