"""Prelims Merit Engine: turn per-question fuzzy grades into a defensible merit list.

Written prelims end the same way everywhere: raw scores, a pile of ties, and
the quizmaster having to defend who made the finals cut. This module
aggregates the existing fuzzy grader across a whole paper, ranks teams with
an explicit tie-break ladder (total → tiebreaker-question score → outright
correct count → name), applies a cutoff (top-N with boundary ties included,
or a minimum score), and flags the questions that did the discriminating —
plus CSV/Markdown exports of the final merit list.
"""
from __future__ import annotations

import csv
import io
from typing import Any, Dict, List, Optional, Set

from backend.answer_grader import batch_grade_prelims_answers

CORRECT_VERDICTS = ("ACCEPT", "ACCEPT_FUZZY")


def build_merit_list(
    graded_questions: List[Dict[str, Any]],
    cutoff_top_n: Optional[int] = None,
    cutoff_score: Optional[float] = None,
) -> Dict[str, Any]:
    """Aggregate graded questions into ranked teams + per-question discrimination stats.

    ``graded_questions`` items look like the output of
    :func:`backend.answer_grader.batch_grade_prelims_answers`, optionally with
    ``"is_tiebreaker": True``. Teams appearing in only some questions are
    scored 0 for the ones they missed (blank paper = wrong).
    """
    teams: Dict[str, Dict[str, Any]] = {}
    question_stats: List[Dict[str, Any]] = []

    def team_row(name: str) -> Dict[str, Any]:
        return teams.setdefault(
            name,
            {"team": name, "score": 0.0, "correct": 0, "qm_review": 0,
             "tiebreaker_score": 0.0, "answered": 0},
        )

    for qi, gq in enumerate(graded_questions, start=1):
        results = gq.get("results", [])
        total_teams = max(1, len(results))
        n_correct = sum(1 for r in results if r.get("verdict") in CORRECT_VERDICTS)
        question_stats.append({
            "position": qi,
            "target_answer": gq.get("target_answer", ""),
            "is_tiebreaker": bool(gq.get("is_tiebreaker")),
            "pass_rate_pct": round(100.0 * n_correct / total_teams, 1),
            "hardest": n_correct == 0,
        })
        for r in results:
            t = team_row(r["team"])
            score = float(r.get("score_awarded", 0.0))
            t["score"] += score
            t["answered"] += 1
            if r.get("verdict") in CORRECT_VERDICTS:
                t["correct"] += 1
            if r.get("verdict") == "QM_REVIEW":
                t["qm_review"] += 1
            if gq.get("is_tiebreaker"):
                t["tiebreaker_score"] += score

    rows = list(teams.values())
    for r in rows:
        r["score"] = round(r["score"], 1)
        r["tiebreaker_score"] = round(r["tiebreaker_score"], 1)
    rows.sort(key=lambda r: (-r["score"], -r["tiebreaker_score"], -r["correct"], r["team"].lower()))

    prev_key: Optional[tuple] = None
    prev_rank = 0
    for i, r in enumerate(rows):
        key = (r["score"], r["tiebreaker_score"], r["correct"])
        r["rank"] = prev_rank if key == prev_key else i + 1
        prev_key, prev_rank = key, r["rank"]

    for r in rows:
        qualified = True
        if cutoff_top_n is not None:
            qualified = qualified and r["rank"] <= int(cutoff_top_n)
        if cutoff_score is not None:
            qualified = qualified and r["score"] >= float(cutoff_score)
        r["qualified"] = qualified

    hardest_positions = [q["position"] for q in question_stats if q["pass_rate_pct"] < 20]
    easiest_positions = [q["position"] for q in question_stats if q["pass_rate_pct"] > 90]
    return {
        "total_questions": len(graded_questions),
        "total_teams": len(rows),
        "cutoff_top_n": cutoff_top_n,
        "cutoff_score": cutoff_score,
        "merit_list": rows,
        "qualified_teams": [r["team"] for r in rows if r["qualified"]],
        "question_stats": question_stats,
        "discrimination_notes": {
            "brutal_questions": hardest_positions,   # <20% pass — check nobody was set an impossible Q
            "gift_questions": easiest_positions,     # >90% pass — fine as openers, useless as separators
        },
    }


def grade_paper_and_build_merit(
    questions: List[Dict[str, Any]],
    cutoff_top_n: Optional[int] = None,
    cutoff_score: Optional[float] = None,
) -> Dict[str, Any]:
    """Grade a whole prelims paper (raw submissions per question) and rank it.

    Each question: ``{target_answer, acceptable_aliases?, submissions_text,
    is_tiebreaker?}`` where ``submissions_text`` uses the established
    ``Team Name: Answer`` per-line format.
    """
    graded = [
        {
            **batch_grade_prelims_answers(
                target_answer=str(q.get("target_answer", "")),
                acceptable_aliases=q.get("acceptable_aliases", []) or [],
                submissions_text=str(q.get("submissions_text", "")),
            ),
            "is_tiebreaker": bool(q.get("is_tiebreaker")),
        }
        for q in questions
    ]
    return build_merit_list(graded, cutoff_top_n=cutoff_top_n, cutoff_score=cutoff_score)


def merit_list_csv(merit: Dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["rank", "team", "score", "correct", "tiebreaker_score", "qm_review", "qualified"])
    for r in merit["merit_list"]:
        w.writerow([r["rank"], r["team"], r["score"], r["correct"],
                    r["tiebreaker_score"], r["qm_review"], "YES" if r["qualified"] else "no"])
    return buf.getvalue()


def merit_list_markdown(merit: Dict[str, Any], title: str = "Prelims Merit List") -> str:
    lines = [
        f"# {title}",
        "",
        f"- **Questions:** {merit['total_questions']} · **Teams:** {merit['total_teams']}",
        f"- **Qualified:** {len(merit['qualified_teams'])} ({', '.join(merit['qualified_teams']) or '—'})",
        "",
        "| Rank | Team | Score | Correct | Tie-break | QM Review | Qualified |",
        "|---:|---|---:|---:|---:|---:|:---:|",
    ]
    for r in merit["merit_list"]:
        lines.append(
            f"| {r['rank']} | **{r['team']}** | {r['score']} | {r['correct']} "
            f"| {r['tiebreaker_score']} | {r['qm_review']} | {'✅' if r['qualified'] else '—'} |"
        )
    stats = merit.get("question_stats") or []
    if stats:
        lines += ["", "## Question Discrimination (pass rates)", "",
                  "| Q | Answer | Pass % | Note |", "|---:|---|---:|---|"]
        for s in stats:
            note = "★ tiebreaker" if s["is_tiebreaker"] else ("BRUTAL" if s["pass_rate_pct"] < 20 else ("GIFT" if s["pass_rate_pct"] > 90 else ""))
            lines.append(f"| {s['position']} | {s['target_answer']} | {s['pass_rate_pct']}% | {note} |")
    return "\n".join(lines) + "\n"
