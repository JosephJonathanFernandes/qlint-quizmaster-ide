"""v1.8 tests: duplicate question, CSV preview endpoint, host correction events."""
from __future__ import annotations

from backend.set_manager import QuizSetManager
from backend.show_night import ShowNightEngine


def _manager(tmp_path) -> QuizSetManager:
    return QuizSetManager(db_path=tmp_path / "sets.sqlite3")


def test_duplicate_question_inserts_copy_and_renumbers(tmp_path):
    mgr = _manager(tmp_path)
    for ans in ["Alpha", "Beta", "Gamma"]:
        mgr.add_question_to_set({
            "set_name": "Dup Round",
            "question_text": f"Question about {ans}.",
            "target_answer": ans, "category": "G",
        })
    first_id = mgr.get_set_questions("Dup Round")[0]["id"]
    copy = mgr.duplicate_question(first_id, insert_after=True)
    assert copy is not None and copy["target_answer"] == "Alpha"
    order = [(q["position"], q["target_answer"]) for q in mgr.get_set_questions("Dup Round")]
    assert order == [(1, "Alpha"), (2, "Alpha"), (3, "Beta"), (4, "Gamma")]
    assert mgr.duplicate_question(999999) is None


def test_csv_preview_counts_add_dup_error(tmp_path):
    from backend.interchange import parse_set_csv
    from backend import main as main_mod
    import asyncio
    from tests.conftest import _SandboxSafeSelectorLoop

    mgr = _manager(tmp_path)
    mgr.add_question_to_set({
        "set_name": "Preview Round",
        "question_text": "Existing question about Alpha?",
        "target_answer": "Existing Answer", "category": "G",
    })
    original = main_mod.set_manager
    main_mod.set_manager = mgr
    try:
        payload = {
            "set_name": "Preview Round",
            "csv_text": (
                "question,answer,category\n"
                "Fresh question about Beta?,Beta Answer,G\n"
                "Existing question about Alpha?,Existing Answer,G\n"
                "Another question?,Existing Answer,G\n"
                ",Missing question row,\n"
            ),
        }
        preview = asyncio.run(
            main_mod.preview_set_csv_import(payload), loop_factory=_SandboxSafeSelectorLoop
        )
        assert preview["would_add_count"] == 1
        assert preview["would_add"][0]["target_answer"] == "Beta Answer"
        assert preview["duplicate_count"] == 2
        assert len(preview["errors"]) == 1
        # Preview wrote nothing.
        assert len(mgr.get_set_questions("Preview Round")) == 1
        # And import still works afterwards for the non-duplicates.
        valid, _ = parse_set_csv(payload["csv_text"])
        assert len(valid) == 3
    finally:
        main_mod.set_manager = original


def test_qm_correction_and_timeout_events(tmp_path):
    eng = ShowNightEngine(db_path=tmp_path / "show.sqlite3")
    sid = eng.create_session("R", "Correction Night", ["Alpha", "Beta"])["id"]
    eng.record_event(sid, "Alpha", 1, "POUNCE_HIT")                     # +10
    eng.record_event(sid, "Alpha", 1, "MANUAL", delta=-10, note="qm correction")  # undo via correction
    eng.record_event(sid, "Beta", 1, "MANUAL", delta=0, note="direct timeout")    # timeout

    session = eng.get_session(sid)
    standings = {r["team_name"]: r for r in session["standings"]}
    assert standings["Alpha"]["score"] == 0
    assert standings["Beta"]["score"] == 0
    notes = [e["note"] for e in session["events"]]
    assert "qm correction" in notes and "direct timeout" in notes
