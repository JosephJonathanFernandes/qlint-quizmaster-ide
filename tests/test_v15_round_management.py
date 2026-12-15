"""v1.5 tests: question move, round clone, undo-delete trash, archive delete."""
from __future__ import annotations

from backend.set_manager import QuizSetManager
from backend.archive_engine import QuizArchiveEngine


def _manager(tmp_path) -> QuizSetManager:
    return QuizSetManager(db_path=tmp_path / "sets.sqlite3")


def _add(mgr, set_name, answer):
    return mgr.add_question_to_set({
        "set_name": set_name,
        "question_text": f"Question about {answer} with enough distinct words to matter.",
        "target_answer": answer,
        "category": "General",
    })


def test_move_question_swaps_and_respects_boundary(tmp_path):
    mgr = _manager(tmp_path)
    q1 = _add(mgr, "Move Round", "First")
    q2 = _add(mgr, "Move Round", "Second")
    q3 = _add(mgr, "Move Round", "Third")

    moved = mgr.move_question(q3["id"], "up")
    assert moved["status"] == "moved"
    assert moved["order"] == ["First", "Third", "Second"]

    boundary = mgr.move_question(q1["id"], "up")
    assert boundary["status"] == "at_boundary"
    assert [q["target_answer"] for q in mgr.get_set_questions("Move Round")] == ["First", "Third", "Second"]
    assert mgr.move_question(999999, "up")["status"] == "not_found"


def test_undo_delete_restores_position(tmp_path):
    mgr = _manager(tmp_path)
    _add(mgr, "Trash Round", "Alpha")
    mid = _add(mgr, "Trash Round", "Beta")
    _add(mgr, "Trash Round", "Gamma")

    assert mgr.remove_question(mid["id"]) is True
    assert [q["target_answer"] for q in mgr.get_set_questions("Trash Round")] == ["Alpha", "Gamma"]

    restored = mgr.undo_delete_question("Trash Round")
    assert restored is not None and restored["target_answer"] == "Beta"
    assert [q["target_answer"] for q in mgr.get_set_questions("Trash Round")] == ["Alpha", "Beta", "Gamma"]
    assert mgr.undo_delete_question("Trash Round") is None  # stack drained


def test_clone_set_copies_and_conflicts(tmp_path):
    mgr = _manager(tmp_path)
    _add(mgr, "Source Round", "One")
    _add(mgr, "Source Round", "Two")

    conflict = mgr.clone_set("Source Round", "Source Round")
    assert conflict["status"] == "error"

    cloned = mgr.clone_set("Source Round", "Source Copy")
    assert cloned["status"] == "cloned" and cloned["questions_copied"] == 2
    assert [q["target_answer"] for q in mgr.get_set_questions("Source Copy")] == ["One", "Two"]
    # Independent copies: deleting from the clone leaves the source intact.
    copy_q = mgr.get_set_questions("Source Copy")[0]
    mgr.remove_question(copy_q["id"])
    assert len(mgr.get_set_questions("Source Round")) == 2


def test_archive_delete_question(tmp_path):
    eng = QuizArchiveEngine(db_path=tmp_path / "archive.sqlite3")
    eng.add_question({
        "id": "TEST-DEL-1",
        "tournament": "Unit Test Open",
        "year": 2026,
        "category": "General",
        "target_answer": "Disposable Answer",
        "canonical_funda": "to be deleted",
        "question_excerpt": "A disposable question?",
    })
    assert any(i["id"] == "TEST-DEL-1" for i in eng.list_questions())
    assert eng.delete_question("TEST-DEL-1") is True
    assert eng.delete_question("TEST-DEL-1") is False
    assert not any(i["id"] == "TEST-DEL-1" for i in eng.list_questions())
