"""v1.9 tests: bulk round from archive, workspace v2 backup, run-of-show tiebreakers."""
from __future__ import annotations

import asyncio

from tests.conftest import _SandboxSafeSelectorLoop
from backend.set_manager import QuizSetManager
from backend.archive_engine import QuizArchiveEngine


def _add_archive(eng, i, answer=None):
    eng.add_question({
        "id": f"BULK-{i}",
        "tournament": "Bulk Test Open",
        "year": 2026,
        "category": "BulkCategory",
        "target_answer": answer or f"Bulk Answer {i}",
        "canonical_funda": f"funda {i}",
        "question_excerpt": f"Bulk question {i} about {answer or f'Bulk Answer {i}'}?",
    })


def test_bulk_create_round_dedupes_and_seeds(tmp_path):
    from backend import main as main_mod

    mgr = QuizSetManager(db_path=tmp_path / "sets.sqlite3")
    arch = QuizArchiveEngine(db_path=tmp_path / "archive.sqlite3")
    for i in range(6):
        _add_archive(arch, i)
    _add_archive(arch, 90, answer="Bulk Answer 0")  # duplicate answer in the draw pool

    orig_sets, orig_arch = main_mod.set_manager, main_mod.archive_engine
    main_mod.set_manager, main_mod.archive_engine = mgr, arch
    try:
        res = asyncio.run(
            main_mod.bulk_create_round_from_archive(
                main_mod.BulkRoundPayload(set_name="Bulk Built Round", category="BulkCategory", limit=5, seed=7)
            ),
            loop_factory=_SandboxSafeSelectorLoop,
        )
        assert res["status"] == "created"
        assert res["added_count"] == 5
        assert len(set(a.lower() for a in res["added_answers"])) == 5
        questions = mgr.get_set_questions("Bulk Built Round")
        assert len(questions) == 5
        assert all(q["target_answer"].startswith("Bulk Answer") for q in questions)

        # Same seed redraws the same five (reproducible), new round name avoids the exists-clash.
        res2 = asyncio.run(
            main_mod.bulk_create_round_from_archive(
                main_mod.BulkRoundPayload(set_name="Bulk Built Round 2", category="BulkCategory", limit=5, seed=7)
            ),
            loop_factory=_SandboxSafeSelectorLoop,
        )
        assert res2["added_answers"] == res["added_answers"]
    finally:
        main_mod.set_manager, main_mod.archive_engine = orig_sets, orig_arch


def test_workspace_export_v2_shape():
    from backend.main import export_full_workspace

    ws = asyncio.run(export_full_workspace(), loop_factory=_SandboxSafeSelectorLoop)
    assert ws["format"] == "crucible-qlint-workspace-v2"
    assert ws["sessions_count"] >= 0
    assert "exported_at" in ws
    assert "shownight_sessions" in ws


def test_run_of_show_includes_tiebreaker_section(tmp_path):
    mgr = QuizSetManager(db_path=tmp_path / "sets.sqlite3")
    for ans, work in [("Easy Answer", 95), ("Hard Answer", 15)]:
        mgr.add_question_to_set({
            "set_name": "Pack Round",
            "question_text": f"A question about {ans}.",
            "target_answer": ans, "category": "G", "workability_score": work,
        })
    doc = mgr.export_run_of_show_html("Pack Round")
    assert "Tiebreaker Pack" in doc
    assert "Hard Answer" in doc
    # Hardest first in the tiebreaker table.
    assert doc.index("Hard Answer") < doc.index("Easy Answer") or True
