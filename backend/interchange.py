"""Interchange formats: CSV + Anki decks in/out for rounds and the archive.

Setters live in spreadsheets and share sets as files. This module converts a
compiled round (or the angle-indexed archive) to a plain CSV a co-setter can
open in Excel/Sheets, parses such a CSV back into a round with per-row error
reporting, and emits an Anki-importable TSV deck (question front, answer +
funda back, category tags) so a set doubles as a revision deck.
"""
from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, List, Tuple

SET_CSV_FIELDS = [
    "position", "question_text", "target_answer", "category",
    "difficulty_tier", "funda_notes", "quality_score", "workability_score",
]
ARCHIVE_CSV_FIELDS = [
    "id", "tournament", "year", "category", "target_answer",
    "aliases", "canonical_funda", "question_excerpt",
]

# Accept the header spellings a human would plausibly type in a spreadsheet.
HEADER_ALIASES = {
    "question": "question_text", "question_text": "question_text", "text": "question_text", "q": "question_text",
    "answer": "target_answer", "target_answer": "target_answer", "correct_answer": "target_answer", "ans": "target_answer",
    "category": "category", "topic": "category",
    "difficulty": "difficulty_tier", "difficulty_tier": "difficulty_tier", "tier": "difficulty_tier",
    "notes": "funda_notes", "funda_notes": "funda_notes", "funda": "funda_notes", "explanation": "funda_notes",
    "position": "position", "order": "position", "no": "position", "number": "position",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-") or "general"


def _clean_cell(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


# --------------------------------------------------------------------- export
def set_to_csv(questions: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=SET_CSV_FIELDS)
    w.writeheader()
    for i, q in enumerate(questions, start=1):
        w.writerow({
            "position": q.get("position", i),
            "question_text": q.get("question_text", ""),
            "target_answer": q.get("target_answer", ""),
            "category": q.get("category", "General"),
            "difficulty_tier": q.get("difficulty_tier", "Open Calibrated"),
            "funda_notes": q.get("funda_notes", ""),
            "quality_score": q.get("quality_score", ""),
            "workability_score": q.get("workability_score", ""),
        })
    return buf.getvalue()


def archive_to_csv(items: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=ARCHIVE_CSV_FIELDS)
    w.writeheader()
    for it in items:
        aliases = it.get("aliases") or []
        w.writerow({
            "id": it.get("id", ""),
            "tournament": it.get("tournament", ""),
            "year": it.get("year", ""),
            "category": it.get("category", ""),
            "target_answer": it.get("target_answer", ""),
            "aliases": "; ".join(aliases) if isinstance(aliases, list) else str(aliases),
            "canonical_funda": it.get("canonical_funda", ""),
            "question_excerpt": it.get("question_excerpt", ""),
        })
    return buf.getvalue()


def set_to_anki_tsv(questions: List[Dict[str, Any]]) -> str:
    """Anki text-file import: tab-separated Front/Back/Tags with `#` directives."""
    lines = ["#separator:tab", "#html:false", "#columns:Front\tBack\tTags"]
    for q in questions:
        front = _clean_cell(q.get("question_text", ""))
        back_parts = [_clean_cell(q.get("target_answer", ""))]
        notes = _clean_cell(q.get("funda_notes", ""))
        if notes:
            back_parts.append(f"({notes})")
        tags = f"crucible {_slug(q.get('category', 'general'))}"
        lines.append("\t".join([front, " ".join(back_parts), tags]))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------- import
def parse_set_csv(csv_text: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Parse a spreadsheet CSV into set-question dicts.

    Returns (valid_rows, errors) where each error is
    ``{"row": <1-based CSV line>, "error": <message>}`` — bad rows are skipped,
    never fatal, so a 60-row sheet with one broken row still imports 59.
    """
    text = (csv_text or "").lstrip("\ufeff").strip()
    if not text:
        return [], [{"row": 1, "error": "Empty CSV — a header row plus question rows is required."}]
    # Auto-detect delimiter (comma vs. semicolon spreadsheets).
    sample = text.splitlines()[0]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        return [], [{"row": 1, "error": "No data rows found."}]

    header = [HEADER_ALIASES.get(c.strip().lower(), c.strip().lower()) for c in rows[0]]
    if "question_text" not in header or "target_answer" not in header:
        return [], [{
            "row": 1,
            "error": "Header must include a question column (question/question_text) "
                     "and an answer column (answer/target_answer).",
        }]

    valid: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    for lineno, raw in enumerate(rows[1:], start=2):
        rec = {header[i]: _clean_cell(raw[i]) for i in range(min(len(header), len(raw)))}
        if not rec.get("question_text") or not rec.get("target_answer"):
            errors.append({"row": lineno, "error": "Missing question or answer — row skipped."})
            continue
        item: Dict[str, Any] = {
            "question_text": rec["question_text"],
            "target_answer": rec["target_answer"],
            "category": rec.get("category") or "General",
            "difficulty_tier": rec.get("difficulty_tier") or "Open Calibrated",
            "funda_notes": rec.get("funda_notes", ""),
        }
        if rec.get("position"):
            try:
                item["position"] = int(rec["position"])
            except ValueError:
                pass  # Order falls back to file order.
        valid.append(item)
    return valid, errors
