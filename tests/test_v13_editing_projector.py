"""v1.3 tests: in-place question edit, round rename/delete, archive stats, projector board."""
from __future__ import annotations

import pytest

from backend.set_manager import QuizSetManager
from backend.show_night import ShowNightEngine


def _manager(tmp_path) -> QuizSetManager:
    return QuizSetManager(db_path=tmp_path / "sets.sqlite3")


def test_update_question_in_place(tmp_path):
    mgr = _manager(tmp_path)
    added = mgr.add_question_to_set({
        "set_name": "Edit Round",
        "question_text": "Who wrote Frankenstein (typo version)?",
        "target_answer": "Mary Shelly",
        "category": "Lit",
    })
    updated = mgr.update_question(added["id"], {
        "question_text": "Who wrote Frankenstein?",
        "target_answer": "Mary Shelley",
    })
    assert updated["target_answer"] == "Mary Shelley"
    assert updated["category"] == "Lit"  # untouched fields preserved
    assert mgr.update_question(999999, {"target_answer": "X"}) is None


def test_rename_and_delete_round(tmp_path):
    mgr = _manager(tmp_path)
    mgr.create_round("Round A")
    mgr.create_round("Round B")
    mgr.add_question_to_set({
        "set_name": "Round A", "question_text": "Q?", "target_answer": "A", "category": "G",
    })

    conflict = mgr.rename_round("Round A", "Round B")
    assert conflict["status"] == "error"

    renamed = mgr.rename_round("Round A", "Round A2")
    assert renamed["status"] == "renamed"
    assert mgr.get_set_questions("Round A") == []
    assert len(mgr.get_set_questions("Round A2")) == 1
    assert "Round A2" in [s["set_name"] for s in mgr.list_sets()]
    assert "Round A" not in [s["set_name"] for s in mgr.list_sets()]

    deleted = mgr.delete_round("Round A2")
    assert deleted["status"] == "deleted" and deleted["questions_removed"] == 1
    # Seed round + Round B remain; deleting down to the last round is refused.
    mgr.delete_round("Round B")
    last = mgr.delete_round("KQA Open Finals — Round 1")
    assert last["status"] == "error"


def test_archive_stats_shape():
    from backend.archive_engine import archive_engine

    stats = archive_engine.get_stats()
    assert stats["total_questions"] >= 20
    assert stats["unique_answers"] >= 5
    assert stats["year_min"] <= stats["year_max"]
    assert stats["most_targeted_answers"][0]["count"] >= 2
    assert stats["categories"]  # non-empty dict


def test_projector_html_is_audience_safe_and_live(tmp_path):
    eng = ShowNightEngine(db_path=tmp_path / "show.sqlite3")
    sid = eng.create_session("Finals", "Friday <script>alert(1)</script> Final", ["Alpha", "Beta"])["id"]
    eng.record_event(sid, "Alpha", 1, "POUNCE_HIT")

    page = eng.projector_html(sid)
    assert page is not None
    assert "Friday &lt;script&gt;alert(1)&lt;/script&gt; Final" in page  # title escaped
    assert "<script>alert(1)</script>" not in page
    assert f'"session_id": {sid}' in page
    assert "setInterval(refresh, 3000)" in page
    assert "Live Standings" in page
    assert eng.projector_html(999999) is None
    assert eng.latest_session_id() == sid


def test_projector_route_not_shadowed_by_session_route():
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/api/shownight/projector?session_id=999999")
    assert resp.status_code == 404  # projector handler ran, not int-parse 422
    resp = client.get("/api/archive/stats")
    assert resp.status_code == 200 and resp.json()["total_questions"] >= 20
