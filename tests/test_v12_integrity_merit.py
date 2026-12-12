"""v1.2 tests: round integrity, reorder, archive pull, prelims merit list."""
from __future__ import annotations

import asyncio

from tests.conftest import _SandboxSafeSelectorLoop
from backend.set_manager import QuizSetManager
from backend.prelims_merit import (
    build_merit_list,
    grade_paper_and_build_merit,
    merit_list_csv,
)


def _manager(tmp_path) -> QuizSetManager:
    return QuizSetManager(db_path=tmp_path / "sets.sqlite3")


def _add(mgr, set_name, answer, workability=80, text=None):
    return mgr.add_question_to_set({
        "set_name": set_name,
        "question_text": text or f"A sufficiently long question prompt whose target is about {answer}. Identify X.",
        "target_answer": answer,
        "category": "General",
        "workability_score": workability,
    })


def test_round_integrity_duplicate_answers_and_runtime(tmp_path):
    mgr = _manager(tmp_path)
    _add(mgr, "Integrity Round", "Mary Shelley", workability=90)
    _add(mgr, "Integrity Round", "Mary Shelley", workability=50,
         text="Another completely different prompt about a gothic novelist and her monster, identify her.")
    _add(mgr, "Integrity Round", "Stanley Kubrick", workability=70,
         text="He lit Barry Lyndon solely with candles and NASA-surplus lenses. Identify the director.")

    analysis = mgr.analyze_set("Integrity Round")
    assert len(analysis["duplicate_answers"]) == 1
    assert analysis["duplicate_answers"][0]["positions"] == [1, 2]
    assert analysis["runtime_estimate"]["questions"] == 3
    assert analysis["runtime_estimate"]["estimated_show_minutes"] > 0
    assert analysis["difficulty_arc"]["opener_avg_workability"] == 90
    assert analysis["near_duplicate_questions"] == []


def test_round_integrity_near_duplicate_prompts(tmp_path):
    mgr = _manager(tmp_path)
    _add(mgr, "Dup Round", "Answer One",
         text="In 1816 at Lake Geneva this author wrote a gothic novel during the year without a summer. Identify X.")
    _add(mgr, "Dup Round", "Answer Two",
         text="In 1816 at Lake Geneva this author wrote a gothic novel during the year without a summer. Identify X.")

    analysis = mgr.analyze_set("Dup Round")
    assert len(analysis["near_duplicate_questions"]) == 1
    assert analysis["near_duplicate_questions"][0]["similarity_pct"] >= 90


def test_reorder_strategies(tmp_path):
    mgr = _manager(tmp_path)
    _add(mgr, "Order Round", "Hard One", workability=30)
    _add(mgr, "Order Round", "Easy One", workability=95)
    _add(mgr, "Order Round", "Mid One", workability=60)

    res = mgr.reorder_set("Order Round", "easy_to_hard")
    assert [o["target_answer"] for o in res["order"]] == ["Easy One", "Mid One", "Hard One"]
    assert [q["target_answer"] for q in mgr.get_set_questions("Order Round")] == ["Easy One", "Mid One", "Hard One"]

    res_hard = mgr.reorder_set("Order Round", "hard_to_easy")
    assert res_hard["order"][0]["target_answer"] == "Hard One"

    mgr.reorder_set("Order Round", "easy_to_hard")  # known starting order
    seeded = mgr.reorder_set("Order Round", "random", seed=42)
    mgr.reorder_set("Order Round", "easy_to_hard")  # restore same starting order
    again = mgr.reorder_set("Order Round", "random", seed=42)
    assert [o["target_answer"] for o in seeded["order"]] == [o["target_answer"] for o in again["order"]]


def test_merit_list_tiebreak_and_cutoff():
    graded = [
        {"target_answer": "Q1", "results": [
            {"team": "Alpha", "verdict": "ACCEPT", "score_awarded": 1.0},
            {"team": "Beta", "verdict": "ACCEPT", "score_awarded": 1.0},
            {"team": "Gamma", "verdict": "REJECT", "score_awarded": 0.0},
        ]},
        {"target_answer": "Q2-TB", "is_tiebreaker": True, "results": [
            {"team": "Alpha", "verdict": "REJECT", "score_awarded": 0.0},
            {"team": "Beta", "verdict": "ACCEPT_FUZZY", "score_awarded": 1.0},
            {"team": "Gamma", "verdict": "ACCEPT", "score_awarded": 1.0},
        ]},
    ]
    merit = build_merit_list(graded, cutoff_top_n=1)
    rows = merit["merit_list"]
    # Beta & Gamma tie on score (1) — Beta wins on tiebreaker? No: both have TB=1.
    # Correct count: Beta 2, Gamma 1 -> Beta rank 1, Alpha also score 1 but TB 0, correct 1 -> rank 3.
    assert rows[0]["team"] == "Beta" and rows[0]["rank"] == 1
    assert rows[0]["qualified"] is True
    assert rows[1]["team"] == "Gamma"
    assert rows[2]["team"] == "Alpha"
    assert merit["qualified_teams"] == ["Beta"]
    assert "Beta" in merit_list_csv(merit)


def test_grade_paper_end_to_end_cutoff_score():
    paper = [
        {"target_answer": "Mary Shelley", "acceptable_aliases": ["Mary Godwin"],
         "submissions_text": "Team A: Mary Shelley\nTeam B: Mary Godwin\nTeam C: Bram Stoker"},
        {"target_answer": "Kintsugi", "is_tiebreaker": True,
         "submissions_text": "Team A: Kintsugi\nTeam B: wrong\nTeam C: Kintsugi"},
    ]
    merit = grade_paper_and_build_merit(paper, cutoff_score=2.0)
    assert merit["total_teams"] == 3
    by_team = {r["team"]: r for r in merit["merit_list"]}
    assert by_team["Team A"]["score"] == 2.0 and by_team["Team A"]["qualified"] is True
    assert by_team["Team B"]["score"] == 1.0 and by_team["Team B"]["qualified"] is False
    assert merit["question_stats"][1]["is_tiebreaker"] is True


def test_pull_archive_to_round_endpoint(tmp_path):
    from backend import main as main_mod

    original_sets, original_archive_db = main_mod.set_manager, main_mod.archive_engine

    class _FakeArchive:
        def list_questions(self, search_query="", category=""):
            return [
                {"id": "A1", "question_excerpt": "Archived Q about lenses?", "target_answer": "Fake Lens Answer",
                 "category": "Cinema", "canonical_funda": "lenses funda"},
                {"id": "A2", "question_excerpt": "Archived Q about Shelley?", "target_answer": "Mary Shelley",
                 "category": "Lit", "canonical_funda": "shelley funda"},
            ]

    mgr = _manager(tmp_path)
    _add(mgr, "Pull Round", "Mary Shelley")
    main_mod.set_manager = mgr
    main_mod.archive_engine = _FakeArchive()
    try:
        res = asyncio.run(
            main_mod.pull_archive_to_round(
                main_mod.PullToRoundPayload(set_name="Pull Round", archive_ids=["A1", "A2"], limit=2)
            ),
            loop_factory=_SandboxSafeSelectorLoop,
        )
        assert res["added_count"] == 1
        assert res["added_answers"] == ["Fake Lens Answer"]
        assert any("already in round" in s["reason"] for s in res["skipped"])
        assert len(mgr.get_set_questions("Pull Round")) == 2
    finally:
        main_mod.set_manager, main_mod.archive_engine = original_sets, original_archive_db
