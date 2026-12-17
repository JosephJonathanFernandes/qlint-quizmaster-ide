"""v1.7 tests: deck stage-timer overlay, session delete, input validation, List-It note events."""
from __future__ import annotations

import pytest

from backend.set_manager import QuizSetManager
from backend.show_night import ShowNightEngine


def test_deck_html_has_stage_timer_overlay(tmp_path):
    mgr = QuizSetManager(db_path=tmp_path / "sets.sqlite3")
    deck = mgr.export_standalone_html_deck("KQA Open Finals — Round 1")
    assert 'id="timer-overlay"' in deck
    assert "startStageTimer(30)" in deck
    assert "e.key === 't'" in deck
    assert "TIME'S UP" in deck


def test_add_question_validation(tmp_path):
    mgr = QuizSetManager(db_path=tmp_path / "sets.sqlite3")
    with pytest.raises(ValueError):
        mgr.add_question_to_set({"set_name": "R", "question_text": "", "target_answer": "X"})
    with pytest.raises(ValueError):
        mgr.add_question_to_set({"set_name": "R", "question_text": "Q?", "target_answer": "   "})
    # Valid payload still works.
    ok = mgr.add_question_to_set({"set_name": "R", "question_text": "Q?", "target_answer": "X"})
    assert ok["id"]


def test_delete_session_cascades(tmp_path):
    eng = ShowNightEngine(db_path=tmp_path / "show.sqlite3")
    sid = eng.create_session("R", "Doomed Night", ["Alpha"])["id"]
    eng.record_event(sid, "Alpha", 1, "DIRECT_HIT")
    assert eng.delete_session(sid) is True
    assert eng.get_session(sid) is None
    assert eng.delete_session(sid) is False
    assert eng.list_sessions() == []


def test_manual_event_note_persisted_for_listit(tmp_path):
    eng = ShowNightEngine(db_path=tmp_path / "show.sqlite3")
    sid = eng.create_session("ListIt Round", "Bidding Night", ["Team A"])["id"]
    eng.record_event(sid, "Team A", 1, "MANUAL", delta=4, note="bid 5, named 4")
    eng.record_event(sid, "Team A", 1, "MANUAL", delta=3, note="bid 3, named 3")
    session = eng.get_session(sid)
    assert session["events"][0]["note"] == "bid 5, named 4"
    assert session["standings"][0]["score"] == 7
    assert session["standings"][0]["hits"] == 0  # MANUAL never counts as a hit (house rule mirrored)
