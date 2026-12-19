"""FastAPI Entrypoint for Crucible / Q-Lint: The Competitive Quizmaster IDE & Linter."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Any, Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.config import config
from backend.models import (
    QuestionAnalyzeRequest,
    QuestionDiagnosticResponse,
    AutofixRequest,
    AutofixResponse,
    ConnectGenerateRequest,
    ConnectGenerateResponse,
)
from backend.linter_pipeline import (
    PRESET_QUESTIONS,
    CONNECT_PRESETS,
    run_full_diagnostic_pipeline,
    autofix_question,
    generate_connect_round,
    run_academic_benchmark,
)
from backend.archive_engine import archive_engine
from backend.set_manager import set_manager
from backend.funda_miner import mine_quiz_angles
from backend.visual_linter import lint_visual_clue
from backend.answer_grader import batch_grade_prelims_answers, expand_entity_aliases
from backend.stress_tester import run_question_stress_test
from backend.list_it_engine import verify_list_it_round, LIST_IT_PRESETS
from backend.pptx_exporter import build_round_pptx_bytes
from backend.variable_linter import audit_variable_bindings
from backend.floor_rescue import generate_floor_rescue_hints
from backend.show_night import show_night
from backend.prelims_merit import (
    grade_paper_and_build_merit,
    merit_list_csv,
    merit_list_markdown,
)
from backend.interchange import (
    set_to_csv,
    archive_to_csv,
    set_to_anki_tsv,
    parse_set_csv,
)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(
    title="Crucible (Q-Lint) — Competitive Quizmaster Diagnostic IDE",
    description=(
        "Dual-Engine (Groq LPU + Google Gemini) & 9-API Federated Truth-Finding Quality Control "
        "Workbench for Competitive Quiz Setters."
    ),
    version="2.0.1",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class KeyUpdatePayload(BaseModel):
    gemini_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    tavily_api_key: Optional[str] = None
    serper_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    groq_model_primary: Optional[str] = None


@app.get("/api/health")
async def health_check() -> Dict[str, Any]:
    return {"status": "ok", "service": "Crucible / Q-Lint", **config.get_status()}


@app.get("/api/config/status")
async def get_config_status() -> Dict[str, Any]:
    return config.get_status()


@app.post("/api/config/keys")
async def update_api_keys(payload: KeyUpdatePayload) -> Dict[str, Any]:
    return config.update_keys(
        gemini_api_key=payload.gemini_api_key,
        groq_api_key=payload.groq_api_key,
        tavily_api_key=payload.tavily_api_key,
        serper_api_key=payload.serper_api_key,
        gemini_model=payload.gemini_model,
        groq_model_primary=payload.groq_model_primary,
    )


@app.post("/api/config/test")
async def test_api_connections() -> Dict[str, Any]:
    """Ping Gemini, Groq LPU, and the Federated Truth Hub to verify live connectivity and latency."""
    import asyncio
    from backend.llm_router import llm_router
    from backend.truth_hub import truth_hub

    ping_sys = "Reply with JSON: {\"pong\": true}"
    ping_user = "ping"

    async def _ping_gemini():
        if not config.gemini_api_key:
            return {"service": "Google Gemini", "status": "NOT_CONFIGURED", "latency_ms": 0.0}
        _, lat, ok = await llm_router.call_gemini_json(ping_sys, ping_user, temperature=0.0)
        return {
            "service": f"Google Gemini ({config.gemini_model})",
            "status": "CONNECTED" if ok else "AUTH_OR_NET_ERROR",
            "latency_ms": lat,
        }

    async def _ping_groq():
        if not config.groq_api_key:
            return {"service": "Groq Cloud LPU", "status": "NOT_CONFIGURED", "latency_ms": 0.0}
        _, lat, ok = await llm_router.call_groq_json(
            ping_sys, ping_user, temperature=0.0, model_override=config.groq_model_fast
        )
        return {
            "service": f"Groq LPU ({config.groq_model_fast})",
            "status": "CONNECTED" if ok else "AUTH_OR_NET_ERROR",
            "latency_ms": lat,
        }

    async def _ping_truth_hub():
        ev, apis, _, lat = await truth_hub.federated_verify_query("Albert Einstein", "Albert Einstein")
        return {
            "service": f"Federated Truth Hub ({len(apis)} APIs)",
            "status": "ONLINE" if truth_hub.is_network_available() else "LOCAL_CACHE_MODE",
            "evidence_count": len(ev),
            "latency_ms": lat,
        }

    gem_res, groq_res, truth_res = await asyncio.gather(
        _ping_gemini(), _ping_groq(), _ping_truth_hub()
    )
    return {"checks": [gem_res, groq_res, truth_res]}


@app.get("/api/presets")
async def get_presets() -> Dict[str, Any]:
    return {
        "questions": PRESET_QUESTIONS,
        "connects": CONNECT_PRESETS,
    }


@app.post("/api/analyze", response_model=QuestionDiagnosticResponse)
async def analyze_question(req: QuestionAnalyzeRequest) -> QuestionDiagnosticResponse:
    return await run_full_diagnostic_pipeline(req)


@app.post("/api/stress-test")
async def stress_test_question(req: QuestionAnalyzeRequest) -> Dict[str, Any]:
    return await run_question_stress_test(req)


class ABCompareRequest(BaseModel):
    draft_a: QuestionAnalyzeRequest
    draft_b: QuestionAnalyzeRequest


@app.post("/api/compare-ab")
async def compare_ab_variants(payload: ABCompareRequest) -> Dict[str, Any]:
    """Run the 4-stage diagnostic pipeline concurrently on Draft A and Draft B for head-to-head comparison."""
    import asyncio

    diag_a, diag_b = await asyncio.gather(
        run_full_diagnostic_pipeline(payload.draft_a),
        run_full_diagnostic_pipeline(payload.draft_b),
    )

    score_a = diag_a.overall_quality_score
    score_b = diag_b.overall_quality_score
    winner = "DRAFT_A" if score_a > score_b else ("DRAFT_B" if score_b > score_a else "TIE")

    metrics = [
        {
            "metric": "Overall Quality",
            "a": score_a,
            "b": score_b,
            "delta_b_minus_a": score_b - score_a,
        },
        {
            "metric": "Workability Funnel",
            "a": diag_a.workability.workability_score,
            "b": diag_b.workability.workability_score,
            "delta_b_minus_a": diag_b.workability.workability_score - diag_a.workability.workability_score,
        },
        {
            "metric": "Google Resistance",
            "a": diag_a.uniqueness_googleability.google_resistance_score,
            "b": diag_b.uniqueness_googleability.google_resistance_score,
            "delta_b_minus_a": diag_b.uniqueness_googleability.google_resistance_score
            - diag_a.uniqueness_googleability.google_resistance_score,
        },
        {
            "metric": "Cook Safety (Uniqueness)",
            "a": diag_a.uniqueness_googleability.uniqueness_score,
            "b": diag_b.uniqueness_googleability.uniqueness_score,
            "delta_b_minus_a": diag_b.uniqueness_googleability.uniqueness_score
            - diag_a.uniqueness_googleability.uniqueness_score,
        },
        {
            "metric": "Factual Integrity",
            "a": diag_a.truth_verification.factual_integrity_score,
            "b": diag_b.truth_verification.factual_integrity_score,
            "delta_b_minus_a": diag_b.truth_verification.factual_integrity_score
            - diag_a.truth_verification.factual_integrity_score,
        },
        {
            "metric": "Angle Freshness",
            "a": diag_a.archive_dedup.originality_score,
            "b": diag_b.archive_dedup.originality_score,
            "delta_b_minus_a": diag_b.archive_dedup.originality_score - diag_a.archive_dedup.originality_score,
        },
    ]

    return {
        "winner": winner,
        "score_delta": abs(score_b - score_a),
        "verdict_a": diag_a.verdict_badge,
        "verdict_b": diag_b.verdict_badge,
        "entropy_a": [s.shannon_entropy_bits for s in diag_a.workability.ablation_steps],
        "entropy_b": [s.shannon_entropy_bits for s in diag_b.workability.ablation_steps],
        "metrics": metrics,
        "recommendation": (
            f"Draft B wins by +{score_b - score_a} pts ({diag_b.verdict_badge} vs. {diag_a.verdict_badge})."
            if winner == "DRAFT_B"
            else (
                f"Draft A wins by +{score_a - score_b} pts ({diag_a.verdict_badge} vs. {diag_b.verdict_badge})."
                if winner == "DRAFT_A"
                else "Both drafts tied on overall quality; inspect sub-metrics for circuit preference."
            )
        ),
    }


@app.get("/api/workspace/export")
async def export_full_workspace() -> Dict[str, Any]:
    """Export all archive questions and all compiled quiz rounds as a portable JSON bundle."""
    archive_items = archive_engine.list_questions()
    rounds = set_manager.list_sets()
    rounds_detail = [set_manager.analyze_set(r["set_name"]) for r in rounds]
    sessions_detail = [
        show_night.get_session(s["id"]) for s in show_night.list_sessions()
    ]
    return {
        "format": "crucible-qlint-workspace-v2",
        "exported_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "archive_count": len(archive_items),
        "rounds_count": len(rounds_detail),
        "sessions_count": len(sessions_detail),
        "archive": archive_items,
        "rounds": rounds_detail,
        "shownight_sessions": sessions_detail,
    }


@app.post("/api/workspace/import")
async def import_full_workspace(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Restore/merge archive questions and quiz rounds from a crucible workspace JSON bundle (v1 or v2)."""
    imported_archive = 0
    imported_rounds = 0
    imported_round_qs = 0

    for item in payload.get("archive", []):
        if isinstance(item, dict) and item.get("question_excerpt") and item.get("target_answer"):
            archive_engine.add_question(item)
            imported_archive += 1

    for rnd in payload.get("rounds", []):
        if not isinstance(rnd, dict) or not rnd.get("set_name"):
            continue
        set_name = str(rnd["set_name"]).strip()
        set_manager.create_round(set_name)
        imported_rounds += 1
        existing_texts = {
            q["question_text"].strip().lower()
            for q in set_manager.get_set_questions(set_name)
        }
        for q in rnd.get("questions", []):
            if not isinstance(q, dict) or not q.get("question_text") or not q.get("target_answer"):
                continue
            if q["question_text"].strip().lower() not in existing_texts:
                set_manager.add_question_to_set({**q, "set_name": set_name})
                existing_texts.add(q["question_text"].strip().lower())
                imported_round_qs += 1

    imported_sessions = 0
    for sess in payload.get("shownight_sessions", []):
        if not isinstance(sess, dict) or not sess.get("teams"):
            continue
        created = show_night.create_session(
            set_name=str(sess.get("set_name", "")),
            title=str(sess.get("title", "")),
            teams=[str(t) for t in sess["teams"]],
        )
        for ev in sess.get("events", []):
            if isinstance(ev, dict) and ev.get("team_name") and ev.get("action"):
                show_night.record_event(
                    session_id=created["id"],
                    team_name=str(ev["team_name"]),
                    question_pos=int(ev.get("question_pos", 1)),
                    action=str(ev["action"]),
                    delta=ev.get("delta"),
                    note=str(ev.get("note", "")),
                )
        if str(sess.get("status", "")).upper() == "CLOSED":
            show_night.close_session(created["id"])
        imported_sessions += 1

    return {
        "status": "restored",
        "imported_archive": imported_archive,
        "imported_rounds": imported_rounds,
        "imported_round_questions": imported_round_qs,
        "imported_shownight_sessions": imported_sessions,
    }


@app.post("/api/autofix", response_model=AutofixResponse)
async def autofix_draft(req: AutofixRequest) -> AutofixResponse:
    return await autofix_question(req)


@app.post("/api/connect/generate", response_model=ConnectGenerateResponse)
async def generate_connect(req: ConnectGenerateRequest) -> ConnectGenerateResponse:
    return await generate_connect_round(req)


@app.get("/api/list-it/presets")
async def get_list_it_presets() -> Dict[str, Any]:
    return {"presets": LIST_IT_PRESETS}


@app.post("/api/list-it/verify")
async def verify_list_it_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return await verify_list_it_round(
        prompt=str(payload.get("prompt", "")),
        items=payload.get("items", []),
        quiz_style=str(payload.get("quiz_style", "KQA Open List-It")),
    )


@app.post("/api/mine-fundae")
async def mine_fundae_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return await mine_quiz_angles(
        topic=str(payload.get("topic", "Alan Turing")),
        quiz_style=str(payload.get("quiz_style", "KQA Open")),
    )


@app.post("/api/lint-visual")
async def lint_visual_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return await lint_visual_clue(
        image_b64=str(payload.get("image_b64", "")),
        filename=str(payload.get("filename", "slide_image.png")),
        mime_type=str(payload.get("mime_type", "image/png")),
        target_answer=str(payload.get("target_answer", "")),
        aliases=payload.get("aliases", []),
        question_context=str(payload.get("question_context", "")),
    )


@app.post("/api/aliases/expand")
async def expand_aliases_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return await expand_entity_aliases(str(payload.get("target_answer", "")))


@app.post("/api/grade-prelims")
async def grade_prelims_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return batch_grade_prelims_answers(
        target_answer=str(payload.get("target_answer", "")),
        acceptable_aliases=payload.get("acceptable_aliases", []),
        submissions_text=str(payload.get("submissions_text", "")),
    )


@app.get("/api/archive/stats")
async def archive_stats() -> Dict[str, Any]:
    """Archive analytics: coverage, year span, and most-targeted entities."""
    return archive_engine.get_stats()


@app.get("/api/archive")
async def list_archive(q: str = "", category: str = "") -> Dict[str, Any]:
    items = archive_engine.list_questions(search_query=q, category=category)
    return {"total": len(items), "items": items}


@app.post("/api/archive")
async def add_archive_question(payload: Dict[str, Any]) -> Dict[str, Any]:
    created = archive_engine.add_question(payload)
    return {"status": "added", "item": created}


@app.post("/api/archive/bulk-import")
async def bulk_import_archive(payload: Dict[str, Any]) -> Dict[str, Any]:
    return archive_engine.bulk_import_raw_text(
        raw_text=str(payload.get("raw_text", "")),
        tournament=str(payload.get("tournament", "Imported Quiz Set")),
        year=int(payload.get("year", 2025)),
        category=str(payload.get("category", "General")),
    )


class BulkRoundPayload(BaseModel):
    set_name: str
    archive_ids: list = []
    category: str = ""
    limit: int = 12
    seed: Optional[int] = None


@app.post("/api/sets/bulk-from-archive")
async def bulk_create_round_from_archive(payload: BulkRoundPayload) -> Dict[str, Any]:
    """Create a brand-new round seeded from archive questions (seeded shuffle, deduped).

    This is the correct way to build a round from scratch from the question
    bank: answers are never duplicated within the new round. (The runofshow
    tiebreaker preview uses /api/sets/tiebreakers instead.)
    """
    import random as _random

    candidates = archive_engine.list_questions(category=payload.category)
    if payload.archive_ids:
        wanted = {str(i) for i in payload.archive_ids}
        candidates = [c for c in candidates if str(c["id"]) in wanted]
    if payload.seed is not None:
        _random.Random(payload.seed).shuffle(candidates)
    # Backfill: keep scanning the shuffled pool until `limit` unique questions
    # (or the pool runs dry) so a duplicate inside the first N never shortens
    # the round — the loop below enforces uniqueness.
    candidates = candidates

    create_result = set_manager.create_round(payload.set_name)
    if create_result.get("status") == "error":
        return {"status": "error", "detail": create_result.get("detail", "Could not create round.")}
    added: List[str] = []
    skipped: List[Dict[str, Any]] = []
    seen_answers: set = set()
    seen_texts: set = set()
    limit = max(0, int(payload.limit))
    for cand in candidates:
        if len(added) >= limit:
            break
        text = (cand.get("question_excerpt") or "").strip()
        answer = (cand.get("target_answer") or "").strip()
        if not text or not answer:
            skipped.append({"id": cand.get("id"), "reason": "empty question/answer in archive"})
            continue
        if answer.lower() in seen_answers or text.lower() in seen_texts:
            skipped.append({"id": cand.get("id"), "reason": "duplicate within this draw"})
            continue
        set_manager.add_question_to_set({
            "set_name": payload.set_name,
            "question_text": text,
            "target_answer": answer,
            "category": cand.get("category", "General"),
            "funda_notes": cand.get("canonical_funda", ""),
        })
        seen_answers.add(answer.lower())
        seen_texts.add(text.lower())
        added.append(answer)
    return {
        "status": "created",
        "set_name": payload.set_name,
        "seed": payload.seed,
        "added_count": len(added),
        "added_answers": added,
        "skipped": skipped,
    }


@app.post("/api/benchmark/run")
async def execute_benchmark() -> Dict[str, Any]:
    return await run_academic_benchmark()


@app.get("/api/sets/list")
async def list_quiz_sets() -> Dict[str, Any]:
    return {"sets": set_manager.list_sets()}


@app.post("/api/sets/create")
async def create_quiz_round(payload: Dict[str, Any]) -> Dict[str, Any]:
    return set_manager.create_round(str(payload.get("set_name", "")))


@app.get("/api/sets")
async def get_quiz_set(set_name: str = "KQA Open Finals — Round 1") -> Dict[str, Any]:
    return set_manager.analyze_set(set_name=set_name)


@app.post("/api/sets/questions")
async def add_to_quiz_set(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        created = set_manager.add_question_to_set(payload)
    except ValueError as exc:
        return {"status": "error", "detail": str(exc)}
    return {"status": "added", **created}


@app.delete("/api/shownight/sessions/{session_id}")
async def delete_show_night(session_id: int) -> Dict[str, Any]:
    ok = show_night.delete_session(session_id)
    return {"status": "deleted" if ok else "not_found", "id": session_id}


@app.delete("/api/sets/questions/{item_id}")
async def delete_from_quiz_set(item_id: int) -> Dict[str, Any]:
    ok = set_manager.remove_question(item_id)
    return {"status": "deleted" if ok else "not_found", "id": item_id}


class ReorderPayload(BaseModel):
    set_name: str = "KQA Open Finals — Round 1"
    strategy: str = "random"  # random | easy_to_hard | hard_to_easy
    seed: Optional[int] = None


@app.post("/api/sets/reorder")
async def reorder_quiz_set(payload: ReorderPayload) -> Dict[str, Any]:
    """Shuffle a round, or sort it into an easy-to-hard / hard-to-easy difficulty arc."""
    try:
        return set_manager.reorder_set(payload.set_name, payload.strategy, payload.seed)
    except ValueError as exc:
        return {"status": "error", "detail": str(exc)}


class PullToRoundPayload(BaseModel):
    set_name: str = "KQA Open Finals — Round 1"
    archive_ids: list = []
    category: str = ""
    limit: int = 10
    shuffle: bool = False
    seed: Optional[int] = None


@app.post("/api/archive/pull-to-round")
async def pull_archive_to_round(payload: PullToRoundPayload) -> Dict[str, Any]:
    """Pull archive questions into a round, skipping answers/texts already in it.

    Give ``archive_ids`` to pull specific cards, or a ``category`` + ``limit``
    to draw the first N matching archive questions (optionally shuffled).
    """
    import random as _random

    candidates = archive_engine.list_questions(category=payload.category)
    if payload.archive_ids:
        wanted = {str(i) for i in payload.archive_ids}
        candidates = [c for c in candidates if str(c["id"]) in wanted]
    if payload.shuffle:
        _random.Random(payload.seed).shuffle(candidates)
    candidates = candidates[: max(0, int(payload.limit))]

    set_manager.create_round(payload.set_name)
    existing = set_manager.get_set_questions(payload.set_name)
    existing_texts = {q["question_text"].strip().lower() for q in existing}
    existing_answers = {q["target_answer"].strip().lower() for q in existing}

    added: List[str] = []
    skipped: List[Dict[str, Any]] = []
    for cand in candidates:
        text = (cand.get("question_excerpt") or "").strip()
        answer = (cand.get("target_answer") or "").strip()
        if not text or not answer:
            skipped.append({"id": cand.get("id"), "reason": "empty question/answer in archive"})
            continue
        if answer.lower() in existing_answers:
            skipped.append({"id": cand.get("id"), "reason": f"answer '{answer}' already in round"})
            continue
        if text.lower() in existing_texts:
            skipped.append({"id": cand.get("id"), "reason": "identical question already in round"})
            continue
        set_manager.add_question_to_set({
            "set_name": payload.set_name,
            "question_text": text,
            "target_answer": answer,
            "category": cand.get("category", "General"),
            "funda_notes": cand.get("canonical_funda", ""),
        })
        existing_texts.add(text.lower())
        existing_answers.add(answer.lower())
        added.append(answer)
    return {
        "status": "pulled",
        "set_name": payload.set_name,
        "added_count": len(added),
        "added_answers": added,
        "skipped": skipped,
    }


class MeritPaperPayload(BaseModel):
    questions: list = []
    cutoff_top_n: Optional[int] = None
    cutoff_score: Optional[float] = None
    title: str = "Prelims Merit List"


@app.post("/api/prelims/merit")
async def build_prelims_merit(payload: MeritPaperPayload) -> Dict[str, Any]:
    """Grade a full prelims paper ('Team: Answer' sheets) into a ranked merit list
    with tie-breakers, a finals cutoff, discrimination stats, and CSV/Markdown exports."""
    merit = grade_paper_and_build_merit(
        payload.questions,
        cutoff_top_n=payload.cutoff_top_n,
        cutoff_score=payload.cutoff_score,
    )
    merit["csv"] = merit_list_csv(merit)
    merit["markdown"] = merit_list_markdown(merit, title=payload.title)
    return merit


class DuplicateQuestionPayload(BaseModel):
    insert_after: bool = True


@app.post("/api/sets/questions/{item_id}/duplicate")
async def duplicate_set_question(item_id: int, payload: DuplicateQuestionPayload) -> Dict[str, Any]:
    """Copy a round question in place (“Question (copy)”), renumbering the rest."""
    created = set_manager.duplicate_question(item_id, payload.insert_after)
    if created is None:
        return {"status": "not_found", "id": item_id}
    return {"status": "duplicated", "item": created}


@app.post("/api/sets/import/csv/preview")
async def preview_set_csv_import(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Dry-run a CSV import: what would land, what is duplicate, which rows are broken."""
    set_name = str(payload.get("set_name", "")).strip() or "KQA Open Finals — Round 1"
    valid, errors = parse_set_csv(str(payload.get("csv_text", "")))
    existing = set_manager.get_set_questions(set_name)
    existing_texts = {q["question_text"].strip().lower() for q in existing}
    existing_answers = {q["target_answer"].strip().lower() for q in existing}
    will_add, duplicates = [], []
    seen_texts: set = set()
    for item in valid:
        text_key = item["question_text"].strip().lower()
        if text_key in existing_texts or text_key in seen_texts:
            duplicates.append({"question_text": item["question_text"], "reason": "identical question already in round"})
        elif item["target_answer"].strip().lower() in existing_answers:
            duplicates.append({"question_text": item["question_text"], "reason": f"answer '{item['target_answer']}' already in round"})
        else:
            will_add.append(item)
        seen_texts.add(text_key)
    return {
        "set_name": set_name,
        "would_add_count": len(will_add),
        "would_add": will_add,
        "duplicates": duplicates,
        "duplicate_count": len(duplicates),
        "errors": errors,
    }


class MoveQuestionPayload(BaseModel):
    direction: str = "up"  # up | down


@app.post("/api/sets/questions/{item_id}/move")
async def move_set_question(item_id: int, payload: MoveQuestionPayload) -> Dict[str, Any]:
    """Swap a question with its neighbour in the running order."""
    if payload.direction not in ("up", "down"):
        return {"status": "error", "detail": "direction must be 'up' or 'down'."}
    return set_manager.move_question(item_id, payload.direction)


class UndoDeletePayload(BaseModel):
    set_name: Optional[str] = None


@app.post("/api/sets/questions/undo-delete")
async def undo_delete_set_question(payload: UndoDeletePayload) -> Dict[str, Any]:
    """Restore the most recently deleted round question from the trash stack."""
    restored = set_manager.undo_delete_question(payload.set_name)
    if restored is None:
        return {"status": "nothing_to_undo"}
    return {"status": "restored", "item": restored}


class CloneRoundPayload(BaseModel):
    source_name: str
    new_name: str


@app.post("/api/sets/clone")
async def clone_quiz_round(payload: CloneRoundPayload) -> Dict[str, Any]:
    """Copy a round (questions, order, scores) under a new name — e.g. Prelims Set A → B."""
    return set_manager.clone_set(payload.source_name, payload.new_name)


@app.delete("/api/archive/{item_id}")
async def delete_archive_question(item_id: str) -> Dict[str, Any]:
    ok = archive_engine.delete_question(item_id)
    return {"status": "deleted" if ok else "not_found", "id": item_id}


class SetQuestionPatchPayload(BaseModel):
    question_text: Optional[str] = None
    target_answer: Optional[str] = None
    category: Optional[str] = None
    difficulty_tier: Optional[str] = None
    funda_notes: Optional[str] = None


@app.patch("/api/sets/questions/{item_id}")
async def patch_set_question(item_id: int, payload: SetQuestionPatchPayload) -> Dict[str, Any]:
    """Edit a round question in place (fix a typo without delete + re-add)."""
    updated = set_manager.update_question(item_id, payload.model_dump(exclude_none=True))
    if updated is None:
        return {"status": "not_found", "id": item_id}
    return {"status": "updated", "item": updated}


class RenameRoundPayload(BaseModel):
    old_name: str
    new_name: str


@app.post("/api/sets/rename")
async def rename_quiz_round(payload: RenameRoundPayload) -> Dict[str, Any]:
    return set_manager.rename_round(payload.old_name, payload.new_name)


@app.delete("/api/sets/round")
async def delete_quiz_round(set_name: str = "KQA Open Finals — Round 1") -> Dict[str, Any]:
    """Delete a round and its questions (refuses to delete the last round)."""
    return set_manager.delete_round(set_name)


@app.get("/api/sets/preflight")
async def get_set_preflight(set_name: str = "KQA Open Finals — Round 1") -> Dict[str, Any]:
    """Night-of go/no-go checklist: spoilers, duplicates, lint coverage, balance, runtime."""
    return set_manager.preflight_checklist(set_name)


@app.get("/api/sets/search")
async def search_all_rounds(q: str = "") -> Dict[str, Any]:
    """Search every round's questions/answers ('where did I use Kubrick?')."""
    hits = set_manager.search_all_rounds(q)
    return {"query": q, "total": len(hits), "hits": hits}


@app.get("/api/sets/export/runofshow", response_class=HTMLResponse)
async def export_set_run_of_show(set_name: str = "KQA Open Finals — Round 1"):
    """Printable QM desk pack: pre-flight checklist, running order + master key, blank scoresheet."""
    return HTMLResponse(content=set_manager.export_run_of_show_html(set_name=set_name))


@app.get("/api/sets/export/slides", response_class=HTMLResponse)
async def export_set_slides(set_name: str = "KQA Open Finals — Round 1"):
    html_deck = set_manager.export_standalone_html_deck(set_name=set_name)
    return HTMLResponse(content=html_deck)


@app.get("/api/sets/export/pptx")
async def export_set_pptx(set_name: str = "KQA Open Finals — Round 1"):
    items = set_manager.get_set_questions(set_name=set_name)
    pptx_bytes = build_round_pptx_bytes(set_name=set_name, questions=items)
    safe_slug = "".join(c if c.isalnum() else "-" for c in set_name.lower()).strip("-") or "round"
    return Response(
        content=pptx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{safe_slug}-deck.pptx"'},
    )


# ============================================================================
# SHOW-NIGHT: persistent live scoring sessions (survives refresh/restart)
# ============================================================================

class ShowNightCreatePayload(BaseModel):
    set_name: str = "KQA Open Finals — Round 1"
    title: str = ""
    teams: list = []


class ShowNightEventPayload(BaseModel):
    team_name: str
    question_pos: int = 1
    action: str = "DIRECT_HIT"
    delta: Optional[int] = None
    note: str = ""


class ShowNightRenamePayload(BaseModel):
    old_name: str
    new_name: str


class ShowNightAddTeamPayload(BaseModel):
    new_name: str


@app.post("/api/shownight/sessions")
async def create_show_night(payload: ShowNightCreatePayload) -> Dict[str, Any]:
    """Open a persistent live session for the host console (roster + zeroed scores)."""
    return show_night.create_session(
        set_name=payload.set_name,
        title=payload.title or payload.set_name,
        teams=[str(t) for t in payload.teams],
    )


@app.get("/api/shownight/sessions")
async def list_show_nights() -> Dict[str, Any]:
    return {"sessions": show_night.list_sessions()}


@app.get("/api/shownight/projector", response_class=HTMLResponse)
async def show_night_projector(session_id: Optional[int] = None):
    """Audience-safe live standings board for the projector (scores only, auto-refresh).

    Registered BEFORE /sessions/{session_id} so 'projector' is not parsed as an int id.
    """
    sid = session_id if session_id is not None else show_night.latest_session_id()
    if sid is None:
        return HTMLResponse(content="<h1>No live session yet — open the Host Scoreboard first.</h1>")
    html_deck = show_night.projector_html(sid)
    if html_deck is None:
        return HTMLResponse(content="<h1>Session not found.</h1>", status_code=404)
    return HTMLResponse(content=html_deck)


@app.get("/api/shownight/sessions/{session_id}")
async def get_show_night(session_id: int) -> Dict[str, Any]:
    session = show_night.get_session(session_id)
    if session is None:
        return {"status": "not_found", "id": session_id}
    return session


@app.post("/api/shownight/sessions/{session_id}/events")
async def record_show_event(session_id: int, payload: ShowNightEventPayload) -> Dict[str, Any]:
    try:
        event = show_night.record_event(
            session_id=session_id,
            team_name=payload.team_name,
            question_pos=payload.question_pos,
            action=payload.action,
            delta=payload.delta,
            note=payload.note,
        )
    except ValueError as exc:
        return {"status": "error", "detail": str(exc)}
    if event is None:
        return {"status": "not_found", "id": session_id}
    return {"status": "recorded", "event": event}


@app.post("/api/shownight/sessions/{session_id}/undo")
async def undo_show_event(session_id: int) -> Dict[str, Any]:
    undone = show_night.undo_last(session_id)
    return {"status": "undone" if undone else "nothing_to_undo", "event": undone}


@app.post("/api/shownight/sessions/{session_id}/teams")
async def add_show_team(session_id: int, payload: ShowNightAddTeamPayload) -> Dict[str, Any]:
    session = show_night.add_team(session_id, payload.new_name)
    return session or {"status": "not_found", "id": session_id}


@app.post("/api/shownight/sessions/{session_id}/teams/rename")
async def rename_show_team(session_id: int, payload: ShowNightRenamePayload) -> Dict[str, Any]:
    session = show_night.rename_team(session_id, payload.old_name, payload.new_name)
    return session or {"status": "not_found", "id": session_id}


class ShowNightTimerPayload(BaseModel):
    seconds: int = 0


@app.post("/api/shownight/sessions/{session_id}/timer")
async def set_show_timer(session_id: int, payload: ShowNightTimerPayload) -> Dict[str, Any]:
    """Arm/clear the countdown synced to the projector board (0 = clear)."""
    session = show_night.set_timer(session_id, payload.seconds)
    if session is None:
        return {"status": "not_found", "id": session_id}
    return {"status": "timer_set", "timer_ends_at": session.get("timer_ends_at"), "timer_seconds": session.get("timer_seconds")}


@app.post("/api/shownight/sessions/{session_id}/close")
async def close_show_night(session_id: int) -> Dict[str, Any]:
    session = show_night.close_session(session_id)
    return session or {"status": "not_found", "id": session_id}


@app.get("/api/shownight/sessions/{session_id}/calibration.md")
async def export_show_calibration(session_id: int, set_name: str = "KQA Open Finals — Round 1"):
    """Post-show report: linter-predicted crack rates vs what actually happened on stage."""
    questions = set_manager.get_set_questions(set_name)
    md = show_night.calibration_markdown(session_id, questions)
    if md is None:
        return Response(content="not_found", status_code=404)
    return Response(
        content=md,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="show-{session_id}-calibration.md"'},
    )


@app.get("/api/sets/tiebreakers")
async def get_tiebreaker_pack(set_name: str = "KQA Open Finals — Round 1", count: int = 3) -> Dict[str, Any]:
    """Hardest questions in a round as a ready tiebreaker pack (JSON + markdown)."""
    return set_manager.tiebreaker_pack(set_name, count)


@app.get("/api/shownight/sessions/{session_id}/standings.csv")
async def export_show_standings_csv(session_id: int):
    csv_text = show_night.standings_csv(session_id)
    if csv_text is None:
        return Response(content="not_found", status_code=404)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="show-{session_id}-standings.csv"'},
    )


@app.get("/api/shownight/sessions/{session_id}/results.md")
async def export_show_results_markdown(session_id: int):
    md = show_night.results_markdown(session_id)
    if md is None:
        return Response(content="not_found", status_code=404)
    return Response(
        content=md,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="show-{session_id}-results.md"'},
    )


# ============================================================================
# INTERCHANGE: CSV round-trip for rounds/archive + Anki revision decks
# ============================================================================

@app.get("/api/sets/export/csv")
async def export_set_csv(set_name: str = "KQA Open Finals — Round 1"):
    items = set_manager.get_set_questions(set_name=set_name)
    safe_slug = "".join(c if c.isalnum() else "-" for c in set_name.lower()).strip("-") or "round"
    return Response(
        content=set_to_csv(items),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{safe_slug}.csv"'},
    )


@app.get("/api/sets/export/anki")
async def export_set_anki(set_name: str = "KQA Open Finals — Round 1"):
    items = set_manager.get_set_questions(set_name=set_name)
    safe_slug = "".join(c if c.isalnum() else "-" for c in set_name.lower()).strip("-") or "round"
    return Response(
        content=set_to_anki_tsv(items),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_slug}-anki.txt"'},
    )


@app.post("/api/sets/import/csv")
async def import_set_csv(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Import a spreadsheet CSV into a round; duplicates (same question text) are skipped."""
    set_name = str(payload.get("set_name", "")).strip() or "KQA Open Finals — Round 1"
    valid, errors = parse_set_csv(str(payload.get("csv_text", "")))
    set_manager.create_round(set_name)
    existing = {
        q["question_text"].strip().lower()
        for q in set_manager.get_set_questions(set_name)
    }
    imported = 0
    skipped_duplicates = 0
    for item in valid:
        if item["question_text"].strip().lower() in existing:
            skipped_duplicates += 1
            continue
        set_manager.add_question_to_set({**item, "set_name": set_name})
        existing.add(item["question_text"].strip().lower())
        imported += 1
    return {
        "status": "imported",
        "set_name": set_name,
        "imported": imported,
        "skipped_duplicates": skipped_duplicates,
        "errors": errors,
    }


@app.get("/api/archive/export/csv")
async def export_archive_csv(q: str = "", category: str = ""):
    items = archive_engine.list_questions(search_query=q, category=category)
    return Response(
        content=archive_to_csv(items),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="crucible-archive.csv"'},
    )


@app.post("/api/lint-variables")
async def lint_variables_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return audit_variable_bindings(
        question_text=str(payload.get("question_text", "")),
        target_answer=str(payload.get("target_answer", "")),
    )


@app.post("/api/floor-rescue")
async def floor_rescue_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return await generate_floor_rescue_hints(
        question_text=str(payload.get("question_text", "")),
        target_answer=str(payload.get("target_answer", "")),
        category=str(payload.get("category", "General")),
    )


@app.get("/api/sets/export/prelims", response_class=HTMLResponse)
async def export_set_prelims(
    set_name: str = "KQA Open Finals — Round 1", answers: bool = False
):
    html_sheet = set_manager.export_printable_prelims_html(
        set_name=set_name, include_answers=answers
    )
    return HTMLResponse(content=html_sheet)


@app.post("/api/sets/lint-all")
async def batch_lint_quiz_set(set_name: str = "KQA Open Finals — Round 1") -> Dict[str, Any]:
    """Run the 4-stage diagnostic linter across every question in the active round concurrently."""
    import asyncio

    items = set_manager.get_set_questions(set_name)
    if not items:
        return set_manager.analyze_set(set_name)

    async def _lint_one(item: Dict[str, Any]) -> Dict[str, Any]:
        req = QuestionAnalyzeRequest(
            question_text=item["question_text"],
            target_answer=item["target_answer"],
            category=item.get("category", "General"),
            quiz_style="KQA Open",
        )
        diag = await run_full_diagnostic_pipeline(req)
        set_manager.update_question_scores(
            item_id=item["id"],
            quality_score=diag.overall_quality_score,
            workability_score=diag.workability.workability_score,
            difficulty_tier=diag.workability.difficulty_tier,
        )
        return {
            "id": item["id"],
            "target_answer": item["target_answer"],
            "overall_score": diag.overall_quality_score,
            "workability_score": diag.workability.workability_score,
            "verdict_badge": diag.verdict_badge,
        }

    lint_summaries = await asyncio.gather(*[_lint_one(it) for it in items])
    updated_set = set_manager.analyze_set(set_name)
    updated_set["batch_lint_results"] = lint_summaries
    return updated_set


@app.get("/api/sets/export/report")
async def export_set_markdown_report(set_name: str = "KQA Open Finals — Round 1") -> Dict[str, Any]:
    """Generate a formatted Markdown Setter Audit Report for the entire round."""
    data = set_manager.analyze_set(set_name)
    lines = [
        f"# {data['set_name']} — Crucible // Q-Lint Audit Report",
        "",
        f"- **Questions:** {data['total_questions']}",
        f"- **Average Quality Score:** {data['avg_quality_score']}/100",
        f"- **Pacing Verdict:** {data['pacing_verdict']}",
        f"- **Cross-Question Spoilers:** {len(data['cross_question_spoilers'])}",
        "",
        "| # | Target Answer | Category | Quality | Workability | Difficulty Tier |",
        "|---|---|---|---:|---:|---|",
    ]
    for idx, q in enumerate(data["questions"], start=1):
        lines.append(
            f"| Q{idx} | **{q['target_answer']}** | {q['category']} | {q['quality_score']}/100 | {q['workability_score']}/100 | {q['difficulty_tier']} |"
        )
    lines.append("")
    for idx, q in enumerate(data["questions"], start=1):
        lines.append(f"### Q{idx}. {q['target_answer']} ({q['category']})")
        lines.append(f"> {q['question_text']}")
        lines.append(f"**Answer:** {q['target_answer']}")
        if q.get("funda_notes"):
            lines.append(f"*Notes:* {q['funda_notes']}")
        lines.append("")
    return {"set_name": set_name, "markdown": "\n".join(lines)}


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def serve_spa():
    index_file = FRONTEND_DIR / "index.html"
    return FileResponse(str(index_file))
