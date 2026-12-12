"""v1.4 tests: pre-flight checklist, run-of-show pack, cross-round search, synced timer."""
from __future__ import annotations

from datetime import datetime, timezone

from backend.set_manager import QuizSetManager
from backend.show_night import ShowNightEngine


def _manager(tmp_path) -> QuizSetManager:
    return QuizSetManager(db_path=tmp_path / "sets.sqlite3")


def test_preflight_fails_on_spoiler_round_and_passes_clean(tmp_path):
    mgr = _manager(tmp_path)
    # Spoiler: Q2's prompt names Q1's answer.
    mgr.add_question_to_set({
        "set_name": "Risky Round", "question_text": "Identify the director of Barry Lyndon.",
        "target_answer": "Stanley Kubrick", "category": "Cinema", "difficulty_tier": "KQA Hard",
        "workability_score": 40,
    })
    mgr.add_question_to_set({
        "set_name": "Risky Round", "question_text": "Unlike Stanley Kubrick, this director shot one-take films.",
        "target_answer": "Alfred Hitchcock", "category": "Cinema", "difficulty_tier": "KQA Hard",
        "workability_score": 45,
    })
    pf = mgr.preflight_checklist("Risky Round")
    by_key = {c["key"]: c for c in pf["checks"]}
    assert by_key["no_spoilers"]["status"] == "FAIL"
    assert pf["verdict"] == "NOT READY"

    mgr2 = QuizSetManager(db_path=tmp_path / "clean.sqlite3")
    for i, ans in enumerate(["Tempest Crystal", "Velvet Anvil", "Paper Lantern", "Iron Meadow",
                             "Scarlet Compass", "Amber Telescope", "Hidden Glacier", "Silent Violin"]):
        mgr2.add_question_to_set({
            "set_name": "Clean Round",
            "question_text": f"Distinct prompt number {i} about {ans.lower()} and its unique history. Identify X.",
            "target_answer": ans, "category": f"Cat{i % 3}", "difficulty_tier": "Open Finals",
            "workability_score": 40 if i == 7 else 70 + i,
        })
    pf2 = mgr2.preflight_checklist("Clean Round")
    assert pf2["fail_count"] == 0
    assert pf2["verdict"] in ("READY TO GO LIVE", "READY WITH WARNINGS")
    by_key2 = {c["key"]: c for c in pf2["checks"]}
    assert by_key2["tiebreaker_closer"]["status"] == "PASS"  # last Q workability 40 < 65


def test_preflight_warns_on_unlinted_defaults(tmp_path):
    mgr = _manager(tmp_path)
    mgr.add_question_to_set({
        "set_name": "Raw Round", "question_text": "A raw unlinted question about something.",
        "target_answer": "Raw Answer", "category": "G",
        # difficulty_tier defaults to "Open Calibrated" -> unlinted marker
    })
    pf = mgr.preflight_checklist("Raw Round")
    by_key = {c["key"]: c for c in pf["checks"]}
    assert by_key["all_linted"]["status"] == "WARN"
    assert by_key["has_questions"]["status"] == "PASS"


def test_run_of_show_pack_sections_and_escaping(tmp_path):
    mgr = _manager(tmp_path)
    mgr.add_question_to_set({
        "set_name": "Pack <Round>", "question_text": "Prompt with <b>html</b> injection?",
        "target_answer": "Safe & Sound", "category": "General", "difficulty_tier": "Open Finals",
    })
    html_doc = mgr.export_run_of_show_html("Pack <Round>")
    assert "Pre-Flight Checklist" in html_doc
    assert "Running Order" in html_doc
    assert "Blank Scoresheet" in html_doc
    assert "Safe &amp; Sound" in html_doc
    assert "<b>html</b>" not in html_doc  # escaped


def test_search_all_rounds(tmp_path):
    mgr = _manager(tmp_path)
    mgr.add_question_to_set({
        "set_name": "Search Round A", "question_text": "He shot Barry Lyndon with NASA lenses. Identify X.",
        "target_answer": "Stanley Kubrick", "category": "Cinema",
    })
    mgr.add_question_to_set({
        "set_name": "Search Round B", "question_text": "A totally unrelated question about oceans.",
        "target_answer": "Pacific", "category": "Geo",
    })
    hits = mgr.search_all_rounds("kubrick")
    # The seeded default round also legitimately contains a Kubrick question.
    assert any(h["set_name"] == "Search Round A" for h in hits)
    assert all("kubrick" in (h["question_excerpt"] + h["target_answer"]).lower() for h in hits)
    assert mgr.search_all_rounds("nonexistentterm") == []
    assert mgr.search_all_rounds("") == []


def test_synced_timer_set_clear_and_projector(tmp_path):
    eng = ShowNightEngine(db_path=tmp_path / "show.sqlite3")
    sid = eng.create_session("R", "Timer Night", ["Alpha"])["id"]

    armed = eng.set_timer(sid, 30)
    assert armed["timer_seconds"] == 30
    ends = datetime.fromisoformat(armed["timer_ends_at"])
    delta = (ends - datetime.now(timezone.utc)).total_seconds()
    assert 25 <= delta <= 30

    page = eng.projector_html(sid)
    assert 'id="timer"' in page and "timerEndsAt" in page

    cleared = eng.set_timer(sid, 0)
    assert cleared["timer_seconds"] == 0 and cleared["timer_ends_at"] is None
    assert eng.set_timer(999999, 30) is None
