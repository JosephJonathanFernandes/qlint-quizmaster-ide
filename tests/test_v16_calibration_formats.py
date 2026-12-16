"""v1.6 tests: post-show calibration report, tiebreaker pack, format delta overrides."""
from __future__ import annotations

from backend.set_manager import QuizSetManager
from backend.show_night import ShowNightEngine


def test_calibration_flags_bombs_and_surprises(tmp_path):
    eng = ShowNightEngine(db_path=tmp_path / "show.sqlite3")
    sid = eng.create_session("Finals", "Calibration Night", ["Alpha", "Beta", "Gamma", "Delta"])["id"]

    # Q1 predicted easy (90) but nobody cracks it: 4 attempts, 0 hits.
    for team in ["Alpha", "Beta", "Gamma", "Delta"]:
        eng.record_event(sid, team, 1, "POUNCE_MISS")
    # Q2 predicted brutal (20) but cracks immediately.
    eng.record_event(sid, "Alpha", 2, "POUNCE_HIT")
    eng.record_event(sid, "Beta", 2, "DIRECT_HIT")
    # Q3 well calibrated (50): 1 of 2 attempts hits.
    eng.record_event(sid, "Alpha", 3, "DIRECT_HIT")
    eng.record_event(sid, "Beta", 3, "POUNCE_MISS")

    questions = [
        {"target_answer": "Bombed Easy", "category": "G", "workability_score": 90},
        {"target_answer": "Surprise Hard", "category": "G", "workability_score": 20},
        {"target_answer": "Just Right", "category": "G", "workability_score": 50},
        {"target_answer": "Never Reached", "category": "G", "workability_score": 60},
    ]
    report = eng.calibration_report(sid, questions)
    assert report is not None
    by_answer = {r["target_answer"]: r for r in report["rows"]}
    assert by_answer["Bombed Easy"]["actual_crack_rate"] == 0.0
    assert by_answer["Bombed Easy"]["verdict"].startswith("BOMBED")
    assert by_answer["Surprise Hard"]["actual_crack_rate"] == 1.0
    assert by_answer["Just Right"]["verdict"] == "WELL CALIBRATED"
    assert by_answer["Never Reached"]["actual_crack_rate"] is None
    assert report["summary"]["biggest_bombs"] == ["Bombed Easy"]
    assert report["summary"]["pleasant_surprises"] == ["Surprise Hard"]
    assert report["summary"]["questions_measured"] == 3

    md = eng.calibration_markdown(sid, questions)
    assert "Bombed Easy" in md and "Post-Show Calibration" in md


def test_format_delta_overrides_written_and_direct(tmp_path):
    eng = ShowNightEngine(db_path=tmp_path / "show.sqlite3")
    sid = eng.create_session("Prelims", "Written Night", ["Team A", "Team B"])["id"]

    # Written format: DIRECT_HIT with +1 override; miss recorded as MANUAL 0.
    eng.record_event(sid, "Team A", 1, "DIRECT_HIT", delta=1)
    eng.record_event(sid, "Team B", 1, "MANUAL", delta=0)
    # Direct format: +10 correct.
    eng.record_event(sid, "Team B", 2, "DIRECT_HIT", delta=10)

    standings = {r["team_name"]: r for r in eng.get_session(sid)["standings"]}
    assert standings["Team A"]["score"] == 1
    assert standings["Team B"]["score"] == 10
    assert standings["Team A"]["hits"] == 1


def test_tiebreaker_pack_picks_hardest(tmp_path):
    mgr = QuizSetManager(db_path=tmp_path / "sets.sqlite3")
    for ans, work in [("Easy One", 95), ("Mid One", 60), ("Hard One", 25), ("Hardest One", 10)]:
        mgr.add_question_to_set({
            "set_name": "TB Round",
            "question_text": f"A question whose answer is {ans}. Identify X.",
            "target_answer": ans, "category": "General", "workability_score": work,
        })
    pack = mgr.tiebreaker_pack("TB Round", count=2)
    assert pack["count"] == 2
    assert [q["target_answer"] for q in pack["questions"]] == ["Hardest One", "Hard One"]
    assert "Hardest One" in pack["markdown"]
    assert pack["questions"][0]["workability_score"] == 10
