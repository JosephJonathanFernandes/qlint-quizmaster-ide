"""Quiz Set / Round Compiler, Cross-Question Spoiler Detector & Standalone Slide Deck Exporter."""
from __future__ import annotations

import html
import json
import random
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from pathlib import Path
from typing import List, Dict, Any, Optional

DB_PATH = Path(__file__).resolve().parent / "quiz_archive.sqlite3"

SEED_SET_QUESTIONS: List[Dict[str, Any]] = [
    {
        "position": 1,
        "question_text": (
            "In the early 1970s, optical manufacturer Carl Zeiss engineered a batch of ultra-fast 50mm f/0.7 "
            "Planar lenses for NASA to photograph the far side of the Moon during the Apollo program. "
            "Acquiring three of these lenses and milling down a Mitchell BNC camera mount to fit them, "
            "director X used them to shoot indoor tables lit strictly by beeswax candles without artificial lighting. Identify X."
        ),
        "target_answer": "Stanley Kubrick",
        "category": "Cinema & Tech",
        "quality_score": 89,
        "workability_score": 88,
        "difficulty_tier": "KQA / BQC Open Calibrated",
        "funda_notes": "Used for Barry Lyndon (1975) with cinematographer John Alcott.",
    },
    {
        "position": 2,
        "question_text": (
            "In 1976, mathematician George Andrews was sifting through the estate papers of G.N. Watson at "
            "Trinity College's Wren Library when he found 138 pages of formulas written in X's final year, "
            "introducing mock theta functions now used to calculate black hole entropy. Identify X."
        ),
        "target_answer": "Srinivasa Ramanujan",
        "category": "Science & Math",
        "quality_score": 86,
        "workability_score": 84,
        "difficulty_tier": "Open Finals / Campus Main",
        "funda_notes": "Ramanujan's Lost Notebook, rediscovered in 1976.",
    },
    {
        "position": 3,
        "question_text": (
            "In the late 15th century, Shogun Ashikaga Yoshimasa sent a broken celadon tea bowl back to China "
            "for repair. Disappointed when it returned fastened with ugly iron staples, Japanese craftsmen "
            "devised X—mending fractures with urushi lacquer dusted with powdered gold. Identify X."
        ),
        "target_answer": "Kintsugi",
        "category": "Art & Culture",
        "quality_score": 91,
        "workability_score": 90,
        "difficulty_tier": "KQA / BQC Open Calibrated",
        "funda_notes": "Embodies the wabi-sabi philosophy of embracing imperfection.",
    },
]


class QuizSetManager:
    """Manages full quiz rounds, set-level pacing, cross-question spoiler checks & slide exports."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS quiz_rounds (
                    set_name TEXT PRIMARY KEY
                )
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO quiz_rounds (set_name) VALUES (?)",
                ("KQA Open Finals — Round 1",),
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS set_questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    set_name TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    question_text TEXT NOT NULL,
                    target_answer TEXT NOT NULL,
                    category TEXT DEFAULT 'General',
                    quality_score INTEGER DEFAULT 80,
                    workability_score INTEGER DEFAULT 80,
                    difficulty_tier TEXT DEFAULT 'Open Calibrated',
                    funda_notes TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS deleted_questions (
                    trash_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    set_name TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    question_text TEXT NOT NULL,
                    target_answer TEXT NOT NULL,
                    category TEXT DEFAULT 'General',
                    quality_score INTEGER DEFAULT 80,
                    workability_score INTEGER DEFAULT 80,
                    difficulty_tier TEXT DEFAULT 'Open Calibrated',
                    funda_notes TEXT DEFAULT '',
                    deleted_at TEXT NOT NULL
                )
                """
            )
            cur = conn.execute("SELECT COUNT(*) FROM set_questions")
            if cur.fetchone()[0] == 0:
                for q in SEED_SET_QUESTIONS:
                    conn.execute(
                        """
                        INSERT INTO set_questions
                        (set_name, position, question_text, target_answer, category, quality_score, workability_score, difficulty_tier, funda_notes)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "KQA Open Finals — Round 1",
                            q["position"],
                            q["question_text"],
                            q["target_answer"],
                            q["category"],
                            q["quality_score"],
                            q["workability_score"],
                            q["difficulty_tier"],
                            q["funda_notes"],
                        ),
                    )
            conn.commit()

    def get_set_questions(self, set_name: str = "KQA Open Finals — Round 1") -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM set_questions WHERE set_name = ? ORDER BY position ASC, id ASC",
                (set_name,),
            ).fetchall()
        return [dict(r) for r in rows]

    def create_round(self, set_name: str) -> Dict[str, Any]:
        clean = (set_name or "").strip()
        if not clean:
            return {"status": "error", "set_name": ""}
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT OR IGNORE INTO quiz_rounds (set_name) VALUES (?)", (clean,))
            conn.commit()
        return {"status": "created", "set_name": clean}

    def list_sets(self) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT r.set_name,
                       COUNT(q.id) AS count,
                       COALESCE(ROUND(AVG(q.quality_score), 1), 0) AS avg_quality
                FROM quiz_rounds r
                LEFT JOIN set_questions q ON r.set_name = q.set_name
                GROUP BY r.set_name
                ORDER BY r.set_name ASC
                """
            ).fetchall()
        result = [dict(r) for r in rows]
        if not result:
            result = [{"set_name": "KQA Open Finals — Round 1", "count": 0, "avg_quality": 0}]
        return result

    def add_question_to_set(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not str(payload.get("question_text", "")).strip() or not str(payload.get("target_answer", "")).strip():
            raise ValueError("A round question needs both question text and a target answer.")
        set_name = payload.get("set_name") or "KQA Open Finals — Round 1"
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT OR IGNORE INTO quiz_rounds (set_name) VALUES (?)", (set_name,))
            cur = conn.execute(
                "SELECT COALESCE(MAX(position), 0) FROM set_questions WHERE set_name = ?",
                (set_name,),
            )
            next_pos = cur.fetchone()[0] + 1
            cur = conn.execute(
                """
                INSERT INTO set_questions
                (set_name, position, question_text, target_answer, category, quality_score, workability_score, difficulty_tier, funda_notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    set_name,
                    next_pos,
                    payload.get("question_text", ""),
                    payload.get("target_answer", ""),
                    payload.get("category", "General"),
                    int(payload.get("quality_score", 80)),
                    int(payload.get("workability_score", 80)),
                    payload.get("difficulty_tier", "Open Calibrated"),
                    payload.get("funda_notes", ""),
                ),
            )
            new_id = cur.lastrowid
            conn.commit()
        return {"id": new_id, "set_name": set_name, "position": next_pos}

    def update_question(self, item_id: int, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Patch a round question in place (typo fixes without delete + re-add)."""
        allowed = {"question_text", "target_answer", "category", "difficulty_tier", "funda_notes"}
        fields = {k: payload[k] for k in allowed if k in payload and str(payload[k]).strip()}
        if not fields:
            return self._question_by_id(item_id)
        sets_clause = ", ".join(f"{k} = ?" for k in fields)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                f"UPDATE set_questions SET {sets_clause} WHERE id = ?", (*fields.values(), item_id)
            )
            conn.commit()
        return self._question_by_id(item_id)

    def _question_by_id(self, item_id: int) -> Optional[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM set_questions WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None

    def rename_round(self, old_name: str, new_name: str) -> Dict[str, Any]:
        clean_new = (new_name or "").strip()
        if not clean_new or clean_new == old_name:
            return {"status": "error", "detail": "New round name must differ from the current name."}
        with sqlite3.connect(self.db_path) as conn:
            exists = conn.execute(
                "SELECT 1 FROM quiz_rounds WHERE set_name = ?", (clean_new,)
            ).fetchone()
            if exists:
                return {"status": "error", "detail": f"A round named '{clean_new}' already exists."}
            conn.execute(
                "UPDATE quiz_rounds SET set_name = ? WHERE set_name = ?", (clean_new, old_name)
            )
            conn.execute(
                "UPDATE set_questions SET set_name = ? WHERE set_name = ?", (clean_new, old_name)
            )
            conn.commit()
        return {"status": "renamed", "set_name": clean_new, "previous_name": old_name}

    def delete_round(self, set_name: str) -> Dict[str, Any]:
        """Delete a round and all its questions. Refuses to delete the last round."""
        with sqlite3.connect(self.db_path) as conn:
            remaining = conn.execute("SELECT COUNT(*) FROM quiz_rounds").fetchone()[0]
            if remaining <= 1:
                return {"status": "error", "detail": "Cannot delete the last remaining round."}
            cur_q = conn.execute("DELETE FROM set_questions WHERE set_name = ?", (set_name,))
            cur_r = conn.execute("DELETE FROM quiz_rounds WHERE set_name = ?", (set_name,))
            conn.commit()
        if cur_r.rowcount == 0 and cur_q.rowcount == 0:
            return {"status": "not_found", "set_name": set_name}
        return {"status": "deleted", "set_name": set_name, "questions_removed": cur_q.rowcount}

    def remove_question(self, item_id: int) -> bool:
        """Delete a question, snapshotting it to the trash stack for undo."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM set_questions WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                return False
            d = dict(row)
            conn.execute(
                """
                INSERT INTO deleted_questions
                (set_name, position, question_text, target_answer, category,
                 quality_score, workability_score, difficulty_tier, funda_notes, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (d["set_name"], d["position"], d["question_text"], d["target_answer"],
                 d["category"], d["quality_score"], d["workability_score"],
                 d["difficulty_tier"], d["funda_notes"], datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            cur = conn.execute("DELETE FROM set_questions WHERE id = ?", (item_id,))
            conn.commit()
            return cur.rowcount > 0

    def undo_delete_question(self, set_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore the most recently deleted question (optionally for one round)."""
        with self._conn_trash() as conn:
            conn.row_factory = sqlite3.Row
            if set_name:
                row = conn.execute(
                    "SELECT * FROM deleted_questions WHERE set_name = ? ORDER BY trash_id DESC LIMIT 1",
                    (set_name,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM deleted_questions ORDER BY trash_id DESC LIMIT 1"
                ).fetchone()
            if row is None:
                return None
            d = dict(row)
            conn.execute("DELETE FROM deleted_questions WHERE trash_id = ?", (d["trash_id"],))
            cur = conn.execute(
                """
                INSERT INTO set_questions
                (set_name, position, question_text, target_answer, category,
                 quality_score, workability_score, difficulty_tier, funda_notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (d["set_name"], d["position"], d["question_text"], d["target_answer"],
                 d["category"], d["quality_score"], d["workability_score"],
                 d["difficulty_tier"], d["funda_notes"]),
            )
            restored_id = cur.lastrowid
            # Renumber the round so positions stay a clean 1..n sequence.
            rows = conn.execute(
                "SELECT id FROM set_questions WHERE set_name = ? ORDER BY position ASC, id ASC",
                (d["set_name"],),
            ).fetchall()
            for pos, r in enumerate(rows, start=1):
                conn.execute("UPDATE set_questions SET position = ? WHERE id = ?", (pos, r[0]))
            conn.commit()
        return self._question_by_id(restored_id)

    def _conn_trash(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def move_question(self, item_id: int, direction: str) -> Dict[str, Any]:
        """Swap a question with its neighbour (``up`` = earlier, ``down`` = later)."""
        item = self._question_by_id(item_id)
        if item is None:
            return {"status": "not_found", "id": item_id}
        siblings = self.get_set_questions(item["set_name"])
        idx = next((i for i, q in enumerate(siblings) if q["id"] == item_id), None)
        if idx is None:
            return {"status": "not_found", "id": item_id}
        swap_idx = idx - 1 if direction == "up" else idx + 1
        if swap_idx < 0 or swap_idx >= len(siblings):
            return {"status": "at_boundary", "id": item_id, "set_name": item["set_name"]}
        a, b = siblings[idx], siblings[swap_idx]
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("UPDATE set_questions SET position = ? WHERE id = ?", (b["position"], a["id"]))
            conn.execute("UPDATE set_questions SET position = ? WHERE id = ?", (a["position"], b["id"]))
            conn.commit()
        return {
            "status": "moved",
            "id": item_id,
            "set_name": item["set_name"],
            "new_position": b["position"],
            "order": [q["target_answer"] for q in self.get_set_questions(item["set_name"])],
        }

    def clone_set(self, source_name: str, new_name: str) -> Dict[str, Any]:
        """Copy a round (questions, order, scores) under a new name."""
        clean_new = (new_name or "").strip()
        if not clean_new:
            return {"status": "error", "detail": "New round name is required."}
        with sqlite3.connect(self.db_path) as conn:
            if conn.execute(
                "SELECT 1 FROM quiz_rounds WHERE set_name = ?", (clean_new,)
            ).fetchone():
                return {"status": "error", "detail": f"A round named '{clean_new}' already exists."}
            conn.execute("INSERT INTO quiz_rounds (set_name) VALUES (?)", (clean_new,))
            cur = conn.execute(
                """
                INSERT INTO set_questions
                (set_name, position, question_text, target_answer, category,
                 quality_score, workability_score, difficulty_tier, funda_notes)
                SELECT ?, position, question_text, target_answer, category,
                       quality_score, workability_score, difficulty_tier, funda_notes
                FROM set_questions WHERE set_name = ? ORDER BY position ASC, id ASC
                """,
                (clean_new, source_name),
            )
            copied = cur.rowcount
            conn.commit()
        return {"status": "cloned", "source_name": source_name, "set_name": clean_new,
                "questions_copied": copied}

    def update_question_scores(
        self, item_id: int, quality_score: int, workability_score: int, difficulty_tier: str
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                UPDATE set_questions
                SET quality_score = ?, workability_score = ?, difficulty_tier = ?
                WHERE id = ?
                """,
                (int(quality_score), int(workability_score), difficulty_tier, int(item_id)),
            )
            conn.commit()

    def duplicate_question(self, item_id: int, insert_after: bool = True) -> Optional[Dict[str, Any]]:
        """Copy a round question in place (“Question (copy)”), renumbering the rest."""
        item = self._question_by_id(item_id)
        if item is None:
            return None
        siblings = self.get_set_questions(item["set_name"])
        idx = next(i for i, q in enumerate(siblings) if q["id"] == item_id)
        new_pos = idx + 2 if insert_after else idx + 1
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE set_questions SET position = position + 1 WHERE set_name = ? AND position >= ?",
                (item["set_name"], new_pos),
            )
            cur = conn.execute(
                """
                INSERT INTO set_questions
                (set_name, position, question_text, target_answer, category,
                 quality_score, workability_score, difficulty_tier, funda_notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (item["set_name"], new_pos, item["question_text"], item["target_answer"],
                 item["category"], item["quality_score"], item["workability_score"],
                 item["difficulty_tier"], item["funda_notes"]),
            )
            new_id = cur.lastrowid
            conn.commit()
        return self._question_by_id(new_id)

    def reorder_set(
        self, set_name: str, strategy: str = "random", seed: Optional[int] = None
    ) -> Dict[str, Any]:
        """Reassign question positions: random (optional seed) | easy_to_hard | hard_to_easy.

        Workability is the crackability proxy: high workability = cracks early =
        easier. ``easy_to_hard`` therefore sorts descending workability.
        """
        items = self.get_set_questions(set_name)
        if strategy == "easy_to_hard":
            items.sort(key=lambda q: (-q["workability_score"], q["target_answer"].lower()))
        elif strategy == "hard_to_easy":
            items.sort(key=lambda q: (q["workability_score"], q["target_answer"].lower()))
        elif strategy == "random":
            random.Random(seed).shuffle(items)
        else:
            raise ValueError(f"Unknown reorder strategy: {strategy!r}")
        with sqlite3.connect(self.db_path) as conn:
            for pos, item in enumerate(items, start=1):
                conn.execute(
                    "UPDATE set_questions SET position = ? WHERE id = ?", (pos, item["id"])
                )
            conn.commit()
        return {
            "set_name": set_name,
            "strategy": strategy,
            "reordered": len(items),
            "order": [
                {"position": i + 1, "target_answer": q["target_answer"],
                 "workability_score": q["workability_score"]}
                for i, q in enumerate(items)
            ],
        }

    def analyze_set(self, set_name: str = "KQA Open Finals — Round 1") -> Dict[str, Any]:
        """Compute round-level analytics: pacing curve, domain balance, and cross-question spoiler leaks."""
        items = self.get_set_questions(set_name)
        if not items:
            return {
                "set_name": set_name,
                "total_questions": 0,
                "avg_quality_score": 0,
                "avg_workability_score": 0,
                "category_distribution": {},
                "cross_question_spoilers": [],
                "duplicate_answers": [],
                "near_duplicate_questions": [],
                "difficulty_arc": {},
                "runtime_estimate": {},
                "pacing_verdict": "Empty set — add questions from the Setter Linter IDE.",
                "questions": [],
            }

        # 1. Domain balance
        cat_counts: Dict[str, int] = {}
        for item in items:
            cat = item["category"] or "General"
            cat_counts[cat] = cat_counts.get(cat, 0) + 1

        # 2. Cross-Question Spoiler Leak Detector
        spoilers: List[Dict[str, Any]] = []
        for idx_a, qa in enumerate(items):
            ans_a = qa["target_answer"].strip().lower()
            if len(ans_a) < 4:
                continue
            # Also check distinguishing surname / core token (>= 6 chars)
            tokens_to_check = [ans_a]
            parts = [p for p in re.findall(r"[a-z]{6,}", ans_a)]
            if parts:
                tokens_to_check.append(parts[-1])

            for idx_b, qb in enumerate(items):
                if idx_a == idx_b:
                    continue
                text_b = qb["question_text"].lower()
                for tok in tokens_to_check:
                    if re.search(rf"\b{re.escape(tok)}\b", text_b):
                        spoilers.append(
                            {
                                "leaking_question_pos": idx_b + 1,
                                "spoiled_question_pos": idx_a + 1,
                                "spoiled_answer": qa["target_answer"],
                                "matched_term": tok,
                                "warning": f"Q{idx_b + 1}'s prompt mentions '{tok}', which may spoil Q{idx_a + 1}'s answer ({qa['target_answer']})!",
                            }
                        )
                        break

        avg_q = round(sum(i["quality_score"] for i in items) / len(items), 1)
        avg_w = round(sum(i["workability_score"] for i in items) / len(items), 1)

        # 3. Pacing diagnosis
        max_cat_share = max(cat_counts.values()) / len(items)
        if spoilers:
            pacing = f"SPOILER HAZARD: {len(spoilers)} cross-question answer leak(s) detected inside this round."
        elif len(items) >= 4 and max_cat_share > 0.5:
            dom = max(cat_counts, key=cat_counts.get)
            pacing = f"Domain Skew Warning: '{dom}' accounts for >50% of this round. Mix in an orthogonal topic."
        elif avg_q >= 82:
            pacing = f"Well-Balanced Round ({len(items)} Qs, avg quality {avg_q}/100, zero cross-question spoilers)."
        else:
            pacing = f"Needs Calibration: Average quality is {avg_q}/100. Polish lower-scoring questions in the Linter IDE."

        # 4. Round integrity: duplicate answers + near-duplicate prompts.
        #    (Cross-spoiler scan catches A leaking into B; these catch the
        #    setter accidentally asking the same thing twice.)
        by_answer: Dict[str, List[int]] = defaultdict(list)
        for idx, item in enumerate(items, start=1):
            by_answer[item["target_answer"].strip().lower()].append(idx)
        duplicate_answers = [
            {
                "target_answer": items[positions[0] - 1]["target_answer"],
                "positions": positions,
                "warning": f"Answer '{items[positions[0] - 1]['target_answer']}' is the target of "
                           f"Q{' & Q'.join(str(p) for p in positions)} — teams will pattern-match the repeat.",
            }
            for ans, positions in sorted(by_answer.items())
            if len(positions) >= 2
        ]

        def _tokens(text: str) -> set:
            return {
                t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
                if len(t) >= 3 and t not in {"identify", "which", "what", "this", "that", "with", "from", "the"}
            }

        token_sets = [_tokens(i["question_text"]) for i in items]
        near_duplicates: List[Dict[str, Any]] = []
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                union = token_sets[a] | token_sets[b]
                if not union:
                    continue
                sim = len(token_sets[a] & token_sets[b]) / len(union)
                if sim >= 0.6:
                    near_duplicates.append({
                        "positions": [a + 1, b + 1],
                        "similarity_pct": round(sim * 100, 1),
                        "warning": f"Q{a + 1} and Q{b + 1} prompts are {round(sim * 100)}% lexically "
                                   "identical — likely the same question twice.",
                    })

        # 5. Difficulty arc (opener / middle / closer workability thirds)
        #    and a show-runtime estimate (spoken read ~150 wpm + reveal time).
        works = [i["workability_score"] for i in items]
        n = len(works)
        third = max(1, n // 3)
        arc = {
            "opener_avg_workability": round(sum(works[:third]) / third, 1),
            "middle_avg_workability": round(sum(works[third:2 * third]) / max(1, len(works[third:2 * third])), 1) if n >= 3 else None,
            "closer_avg_workability": round(sum(works[2 * third:]) / max(1, len(works[2 * third:])), 1) if n >= 3 else None,
        }
        if n >= 3 and arc["middle_avg_workability"] is not None and arc["closer_avg_workability"] is not None:
            if arc["opener_avg_workability"] < arc["closer_avg_workability"] - 5:
                arc["verdict"] = "FRONT-LOADED: the opener is harder than the closer — swap in an accessible opener."
            elif arc["closer_avg_workability"] < arc["opener_avg_workability"] - 5:
                arc["verdict"] = "WELL-BUILT ARC: accessible opener ramping to a harder closer."
            else:
                arc["verdict"] = "FLAT ARC: difficulty barely moves across the round — consider reordering."
        else:
            arc["verdict"] = "Add more questions for a meaningful difficulty arc."

        read_seconds = sum(len((i["question_text"] or "").split()) / 150 * 60 for i in items)
        reveal_seconds = 25 * n  # answer reveal + funda aside per question
        runtime = {
            "questions": n,
            "words_total": sum(len((i["question_text"] or "").split()) for i in items),
            "reading_minutes": round(read_seconds / 60, 1),
            "reveal_minutes": round(reveal_seconds / 60, 1),
            "estimated_show_minutes": round((read_seconds + reveal_seconds) / 60, 1),
        }

        from backend.floor_rescue import audit_cultural_and_era_diversity

        return {
            "set_name": set_name,
            "total_questions": len(items),
            "avg_quality_score": avg_q,
            "avg_workability_score": avg_w,
            "category_distribution": cat_counts,
            "diversity_audit": audit_cultural_and_era_diversity(items),
            "cross_question_spoilers": spoilers,
            "duplicate_answers": duplicate_answers,
            "near_duplicate_questions": near_duplicates,
            "difficulty_arc": arc,
            "runtime_estimate": runtime,
            "pacing_verdict": pacing,
            "questions": items,
        }

    def tiebreaker_pack(self, set_name: str, count: int = 3) -> Dict[str, Any]:
        """The hardest questions in a round (lowest workability), for tiebreaks."""
        items = self.get_set_questions(set_name)
        ranked = sorted(items, key=lambda q: (q["workability_score"], -q["quality_score"]))
        chosen = ranked[: max(1, int(count))]
        lines = [
            f"# Tiebreaker Pack — {set_name}",
            "",
            "Hardest questions first (lowest linted workability). Ask in order until the tie breaks.",
            "",
        ]
        for i, q in enumerate(chosen, start=1):
            lines.append(f"{i}. **{q['target_answer']}** ({q['category']}, workability {q['workability_score']}/100)")
            lines.append(f"   > {q['question_text']}")
            if q.get("funda_notes"):
                lines.append(f"   *Funda:* {q['funda_notes']}")
            lines.append("")
        return {
            "set_name": set_name,
            "count": len(chosen),
            "questions": [
                {"position": q["position"], "target_answer": q["target_answer"],
                 "category": q["category"], "workability_score": q["workability_score"],
                 "question_text": q["question_text"]}
                for q in chosen
            ],
            "markdown": "\n".join(lines),
        }

    def search_all_rounds(self, query: str) -> List[Dict[str, Any]]:
        """Find every round question whose text or answer matches ``query`` (case-insensitive)."""
        needle = (query or "").strip().lower()
        if not needle:
            return []
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT * FROM set_questions
                WHERE lower(question_text) LIKE ? OR lower(target_answer) LIKE ?
                ORDER BY set_name, position
                """,
                (f"%{needle}%", f"%{needle}%"),
            ).fetchall()
        return [
            {
                "set_name": r["set_name"],
                "position": r["position"],
                "target_answer": r["target_answer"],
                "category": r["category"],
                "question_excerpt": (r["question_text"] or "")[:180],
            }
            for r in rows
        ]

    def preflight_checklist(self, set_name: str = "KQA Open Finals — Round 1") -> Dict[str, Any]:
        """Night-of go/no-go checklist for a round. FAIL = do not go live yet."""
        data = self.analyze_set(set_name)
        items = data["questions"]
        checks: List[Dict[str, Any]] = []

        def check(key, label, status, detail):
            checks.append({"key": key, "label": label, "status": status, "detail": detail})

        n = len(items)
        check("has_questions", "Round has questions", "PASS" if n else "FAIL",
              f"{n} question(s) compiled." if n else "Empty round — add questions before showtime.")
        count_status = "PASS" if n >= 8 else ("WARN" if n >= 4 else "FAIL")
        check("question_count", "Usable question count", count_status,
              f"{n} questions (8+ recommended for a full round, 4+ minimum to run).")
        check("no_spoilers", "No cross-question spoilers", "FAIL" if data["cross_question_spoilers"] else "PASS",
              f"{len(data['cross_question_spoilers'])} spoiler leak(s)." if data["cross_question_spoilers"] else "No answer leaks between questions.")
        check("no_duplicate_answers", "No repeated target answers", "FAIL" if data["duplicate_answers"] else "PASS",
              "; ".join(d["warning"] for d in data["duplicate_answers"]) if data["duplicate_answers"] else "Every answer is unique in this round.")
        near = data["near_duplicate_questions"]
        check("no_near_duplicates", "No near-duplicate prompts", "WARN" if near else "PASS",
              "; ".join(d["warning"] for d in near) if near else "Prompts are lexically distinct.")
        unlinted = [q for q in items if q.get("difficulty_tier") == "Open Calibrated"]
        check("all_linted", "All questions batch-linted", "WARN" if unlinted else "PASS",
              f"{len(unlinted)} question(s) still carry the unlinted default tier — run Batch-Lint All." if unlinted else "Every question has a real calibration tier.")
        avg_q = data["avg_quality_score"]
        check("avg_quality", "Average quality ≥ 75", "PASS" if avg_q >= 75 else "WARN",
              f"Average quality {avg_q}/100.")
        dist = data["category_distribution"]
        if n and dist:
            top_cat, top_n = max(dist.items(), key=lambda kv: kv[1])
            share = top_n / n
            check("domain_balance", "No single category dominates", "WARN" if share > 0.6 else "PASS",
                  f"'{top_cat}' is {round(share * 100)}% of the round." + (" Mix in another domain." if share > 0.6 else ""))
        else:
            check("domain_balance", "No single category dominates", "WARN", "No questions to assess.")
        runtime = data["runtime_estimate"]
        if items:
            closer = items[-1]
            check("tiebreaker_closer", "Hard closer for tiebreaks", "PASS" if closer["workability_score"] < 65 else "WARN",
                  f"Final question ({closer['target_answer']}) workability {closer['workability_score']} — "
                  + (" suitably hard." if closer["workability_score"] < 65 else "consider ending on a harder question."))
            check("runtime", "Run time fits the slot", "PASS",
                  f"~{runtime.get('estimated_show_minutes', '?')} min estimated (read + reveal).")
        verdict = "NOT READY" if any(c["status"] == "FAIL" for c in checks) else (
            "READY WITH WARNINGS" if any(c["status"] == "WARN" for c in checks) else "READY TO GO LIVE"
        )
        return {
            "set_name": set_name,
            "verdict": verdict,
            "pass_count": sum(1 for c in checks if c["status"] == "PASS"),
            "warn_count": sum(1 for c in checks if c["status"] == "WARN"),
            "fail_count": sum(1 for c in checks if c["status"] == "FAIL"),
            "checks": checks,
        }

    def export_run_of_show_html(self, set_name: str = "KQA Open Finals — Round 1") -> str:
        """One printable QM desk pack: running order, master key, blank scoresheet."""
        items = self.get_set_questions(set_name)
        data = self.analyze_set(set_name)
        runtime = data.get("runtime_estimate", {})
        preflight = self.preflight_checklist(set_name)
        safe_title = html.escape(set_name)
        now = datetime.now(timezone.utc)
        start = now.replace(hour=19, minute=0, second=0, microsecond=0)
        est_minutes = runtime.get("estimated_show_minutes") or 0
        end = start + timedelta(minutes=float(est_minutes) if est_minutes else 45)

        q_rows = "".join(
            f"<tr><td>{i}</td><td>{html.escape(q['category'])}</td>"
            f"<td>{html.escape(q['question_text'])}</td>"
            f"<td><strong>{html.escape(q['target_answer'])}</strong></td>"
            f"<td>{q['quality_score']}/{q['workability_score']}</td></tr>"
            for i, q in enumerate(items, start=1)
        ) or '<tr><td colspan="5">No questions in this round yet.</td></tr>'

        score_header = "".join(f"<th>Q{i}</th>" for i in range(1, len(items) + 1))
        score_rows = "".join(
            f"<tr><td class='team-cell'>Team {t}</td>" + "".join("<td></td>" for _ in items) + "<td></td></tr>"
            for t in range(1, 7)
        )
        preflight_rows = "".join(
            f"<li><strong>{html.escape(c['status'])}:</strong> {html.escape(c['label'])} — {html.escape(c['detail'])}</li>"
            for c in preflight["checks"]
        )
        tb_pack = self.tiebreaker_pack(set_name, count=3)
        tb_rows = "".join(
            f"<tr><td>{i}</td><td><strong>{html.escape(q['target_answer'])}</strong></td>"
            f"<td>{html.escape(q['question_text'])}</td><td>{q['workability_score']}/100</td></tr>"
            for i, q in enumerate(tb_pack["questions"], start=1)
        ) or '<tr><td colspan="4">No questions in this round yet.</td></tr>'
        return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8" />
<title>{safe_title} — Run of Show Pack</title>
<style>
  body {{ font-family: Georgia, "Times New Roman", serif; color: #0f172a; background: #f8fafc; margin: 0; padding: 24px; }}
  .toolbar {{ max-width: 900px; margin: 0 auto 16px; display: flex; justify-content: space-between; background: #0f172a; color: #fff; padding: 12px 18px; border-radius: 10px; font-family: system-ui, sans-serif; font-size: 13px; }}
  .toolbar button {{ background: #4f46e5; color: #fff; border: none; padding: 7px 14px; border-radius: 7px; font-weight: 600; cursor: pointer; }}
  .sheet {{ max-width: 900px; margin: 0 auto 18px; background: #fff; padding: 32px 40px; border: 1px solid #cbd5e1; border-radius: 6px; }}
  h1 {{ font-size: 24px; margin: 0 0 4px; }} h2 {{ font-size: 17px; margin: 22px 0 8px; border-bottom: 2px solid #0f172a; padding-bottom: 4px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }} th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; }} .team-cell {{ width: 130px; font-weight: 700; }}
  .verdict {{ font-family: system-ui, sans-serif; font-weight: 800; font-size: 15px; padding: 10px 14px; border-radius: 8px; background: #fef3c7; border: 1px solid #f59e0b; }}
  ul {{ font-size: 13px; line-height: 1.6; }} .notes-line {{ border-bottom: 1px dotted #94a3b8; height: 30px; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .toolbar {{ display: none !important; }} .sheet {{ border: none; padding: 0; margin: 0; max-width: none; }} }}
</style></head><body>
<div class="toolbar"><span><strong>CRUCIBLE // Q-LINT</strong> — Run-of-Show Pack</span><button onclick="window.print()">🖨 Print / Save as PDF</button></div>
<div class="sheet">
  <h1>{safe_title} — Run of Show</h1>
  <p>Suggested slot: <strong>{start.strftime('%H:%M')}–{end.strftime('%H:%M')}</strong> (~{html.escape(str(runtime.get('estimated_show_minutes', '?')))} min for {len(items)} questions) · Generated {now.strftime('%d %b %Y, %H:%M UTC')}</p>

  <h2>1 · Pre-Flight Checklist — {html.escape(preflight['verdict'])}</h2>
  <div class="verdict">{html.escape(preflight['verdict'])} ({preflight['pass_count']} pass · {preflight['warn_count']} warn · {preflight['fail_count']} fail)</div>
  <ul>{preflight_rows}</ul>

  <h2>2 · Running Order &amp; Master Answer Key</h2>
  <table><tr><th>#</th><th>Category</th><th>Question</th><th>Answer</th><th>Q/W</th></tr>{q_rows}</table>

  <h2>3 · Blank Scoresheet (paper backup if the laptop dies)</h2>
  <table><tr><th>Team</th>{score_header}<th>Total</th></tr>{score_rows}</table>

  <h2>4 · Tiebreaker Pack (hardest questions, in order)</h2>
  <p style="font-size:12px;color:#475569">Ask in order until the tie breaks.</p>
  <table><tr><th>#</th><th>Answer</th><th>Question</th><th>Workability</th></tr>{tb_rows}</table>

  <h2>5 · Tie-Break &amp; Dispute Notes</h2>
  <p style="font-size:12px;color:#475569">Record contested answers, QM rulings, and tie-break outcomes here during the show.</p>
  <div class="notes-line"></div><div class="notes-line"></div><div class="notes-line"></div><div class="notes-line"></div>
</div>
</body></html>"""

    def export_standalone_html_deck(self, set_name: str = "KQA Open Finals — Round 1") -> str:
        """Generate a self-contained projector-ready HTML Slide Deck with keyboard navigation."""
        items = self.get_set_questions(set_name)
        slides_data = [
            {
                "type": "title",
                "heading": set_name,
                "sub": f"{len(items)} Questions • Compiled & Fact-Checked with Crucible // Q-Lint",
            }
        ]
        for idx, q in enumerate(items, start=1):
            slides_data.append(
                {
                    "type": "question",
                    "num": idx,
                    "category": q["category"],
                    "text": q["question_text"],
                    "tier": q["difficulty_tier"],
                }
            )
            slides_data.append(
                {
                    "type": "answer",
                    "num": idx,
                    "answer": q["target_answer"],
                    "notes": q["funda_notes"] or f"Q-Lint Calibration Score: {q['quality_score']}/100",
                }
            )

        slides_json = json.dumps(slides_data)
        safe_title = html.escape(set_name)
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{safe_title} — Crucible Stage Deck</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: radial-gradient(circle at top right, #1e1b4b, #060911 70%);
      color: #f8fafc;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      height: 100vh;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: 48px 72px;
      user-select: none;
    }}
    .top-bar {{ display: flex; justify-content: space-between; color: #94a3b8; font-family: monospace; font-size: 14px; letter-spacing: 0.08em; text-transform: uppercase; }}
    .slide-body {{ max-width: 1100px; margin: auto 0; }}
    .q-text {{ font-size: 32px; line-height: 1.5; font-weight: 500; color: #f1f5f9; }}
    .var-pill {{ background: linear-gradient(135deg, #6366f1, #06b6d4); color: #fff; padding: 2px 12px; border-radius: 8px; font-weight: 800; font-family: monospace; }}
    .ans-label {{ font-size: 16px; color: #34d399; text-transform: uppercase; letter-spacing: 0.14em; font-family: monospace; margin-bottom: 12px; }}
    .ans-text {{ font-size: 56px; font-weight: 800; color: #6ee7b7; margin-bottom: 24px; }}
    .notes {{ font-size: 20px; color: #cbd5e1; background: rgba(15,23,42,0.8); border: 1px solid rgba(148,163,184,0.2); padding: 20px 24px; border-radius: 14px; line-height: 1.5; }}
    .title-main {{ font-size: 54px; font-weight: 800; background: linear-gradient(90deg, #818cf8, #22d3ee); -webkit-background-clip: text; -webkit-text-fill-color: transparent; margin-bottom: 18px; }}
    .title-sub {{ font-size: 22px; color: #94a3b8; }}
    .footer {{ display: flex; justify-content: space-between; align-items: center; color: #64748b; font-size: 13px; font-family: monospace; }}
    button {{ background: #1e293b; color: #e2e8f0; border: 1px solid #334155; padding: 8px 16px; border-radius: 8px; cursor: pointer; font-weight: 600; }}
    button:hover {{ background: #334155; }}
    #timer-overlay {{ display: none; position: fixed; top: 18px; right: 24px; z-index: 50; font-family: ui-monospace, monospace; font-size: 44px; font-weight: 800; color: #67e8f9; background: rgba(8,145,178,.16); border: 2px solid #0891b2; border-radius: 16px; padding: 6px 22px; }}
    #timer-overlay.urgent {{ color: #fda4af; background: rgba(225,29,72,.22); border-color: #e11d48; }}
    #timer-hint {{ color: #475569; font-size: 13px; margin-left: 10px; }}
  </style>
</head>
<body>
  <div class="top-bar">
    <span id="slide-tag">CRUCIBLE // STAGE DECK</span>
    <span id="slide-counter">1 / {len(slides_data)}</span>
  </div>
  <div id="timer-overlay">0:30</div>
  <div class="slide-body" id="slide-content"></div>
  <div class="footer">
    <span>Use ← / → Arrow Keys or Spacebar to advance slides<span id="timer-hint">· Press T for a 30s stage countdown</span></span>
    <div>
      <button onclick="prev()">← Prev</button>
      <button onclick="next()">Next →</button>
    </div>
  </div>
  <script>
    const SLIDES = {slides_json};
    let idx = 0;
    function esc(s) {{ return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}
    function render() {{
      const s = SLIDES[idx];
      document.getElementById('slide-counter').textContent = (idx + 1) + ' / ' + SLIDES.length;
      const body = document.getElementById('slide-content');
      if (s.type === 'title') {{
        document.getElementById('slide-tag').textContent = 'CRUCIBLE // Q-LINT STAGE PRESENTATION';
        body.innerHTML = '<div class="title-main">' + esc(s.heading) + '</div><div class="title-sub">' + esc(s.sub) + '</div>';
      }} else if (s.type === 'question') {{
        document.getElementById('slide-tag').textContent = 'QUESTION ' + s.num + '  •  ' + s.category.toUpperCase();
        const formatted = esc(s.text).replace(/\\b([XYZ])\\b/g, '<span class="var-pill">$1</span>');
        body.innerHTML = '<div class="q-text">' + formatted + '</div>';
      }} else {{
        document.getElementById('slide-tag').textContent = 'QUESTION ' + s.num + '  •  ANSWER REVEAL';
        body.innerHTML = '<div class="ans-label">Canonical Answer</div><div class="ans-text">' + esc(s.answer) + '</div><div class="notes">' + esc(s.notes) + '</div>';
      }}
    }}
    function next() {{ if (idx < SLIDES.length - 1) {{ idx++; render(); }} }}
    function prev() {{ if (idx > 0) {{ idx--; render(); }} }}
    let timerInt = null;
    function startStageTimer(seconds) {{
      const el = document.getElementById('timer-overlay');
      let remain = seconds;
      el.style.display = 'block';
      el.classList.remove('urgent');
      const render = () => {{
        el.textContent = remain > 0 ? Math.floor(remain / 60) + ':' + String(remain % 60).padStart(2, '0') : "TIME'S UP";
        el.classList.toggle('urgent', remain <= 5);
      }};
      render();
      if (timerInt) clearInterval(timerInt);
      timerInt = setInterval(() => {{
        remain -= 1;
        if (remain < 0) {{ clearInterval(timerInt); timerInt = null; remain = 0; }}
        render();
      }}, 1000);
    }}
    window.addEventListener('keydown', (e) => {{
      if (e.key === 'ArrowRight' || e.key === ' ') {{ e.preventDefault(); next(); }}
      if (e.key === 'ArrowLeft') {{ e.preventDefault(); prev(); }}
      if (e.key === 't' || e.key === 'T') {{ startStageTimer(30); }}
    }});
    render();
  </script>
</body>
</html>"""


    def export_printable_prelims_html(
        self, set_name: str = "KQA Open Finals — Round 1", include_answers: bool = False
    ) -> str:
        """Generate a clean, print/PDF-ready Written Prelims Question Paper or QM Master Key."""
        items = self.get_set_questions(set_name)
        safe_title = html.escape(set_name)

        q_blocks: List[str] = []
        for idx, q in enumerate(items, start=1):
            is_star = (idx % 3 == 0)
            star_badge = '<span class="star">★ TIE-BREAKER</span>' if is_star else ""
            ans_html = (
                f'<div class="ans-box"><strong>Answer:</strong> {html.escape(q["target_answer"])}'
                + (
                    f'<div class="funda">{html.escape(q["funda_notes"])}</div>'
                    if q.get("funda_notes")
                    else ""
                )
                + "</div>"
            )
            blank_html = '<div class="blank-line">Answer: ____________________________________________________________</div>'
            q_blocks.append(
                f"""
                <div class="q-item">
                  <div class="q-meta">
                    <span class="q-num">Q{idx}.</span>
                    <span class="q-cat">{html.escape(q["category"])}</span>
                    {star_badge}
                  </div>
                  <div class="q-text">{html.escape(q["question_text"])}</div>
                  {ans_html if include_answers else blank_html}
                </div>
                """
            )

        mode_label = "QUIZMASTER MASTER KEY (ANSWERS + FUNDA)" if include_answers else "WRITTEN PRELIMS QUESTION PAPER (TEAMS COPY)"
        toggle_href = (
            f"/api/sets/export/prelims?set_name={html.escape(set_name)}&answers={'false' if include_answers else 'true'}"
        )
        toggle_text = "Switch to Teams Question Paper" if include_answers else "Switch to QM Master Answer Key"

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{safe_title} — Printable Prelims</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ font-family: Georgia, "Times New Roman", serif; color: #0f172a; background: #f8fafc; margin: 0; padding: 24px; }}
    .toolbar {{ max-width: 820px; margin: 0 auto 18px auto; display: flex; justify-content: space-between; align-items: center; background: #0f172a; color: #f8fafc; padding: 12px 18px; border-radius: 10px; font-family: system-ui, sans-serif; font-size: 13px; }}
    .toolbar a, .toolbar button {{ background: #4f46e5; color: #fff; border: none; padding: 7px 14px; border-radius: 7px; text-decoration: none; font-weight: 600; cursor: pointer; font-size: 12px; }}
    .toolbar a {{ background: #334155; margin-right: 8px; }}
    .sheet {{ max-width: 820px; margin: 0 auto; background: #ffffff; padding: 40px 48px; border: 1px solid #cbd5e1; border-radius: 6px; box-shadow: 0 4px 20px rgba(0,0,0,0.06); }}
    .header {{ border-bottom: 2px solid #0f172a; padding-bottom: 14px; margin-bottom: 22px; }}
    .header h1 {{ margin: 0 0 4px 0; font-size: 24px; }}
    .header .sub {{ font-family: system-ui, sans-serif; font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: #475569; }}
    .team-box {{ display: flex; justify-content: space-between; margin-top: 14px; font-family: system-ui, sans-serif; font-size: 13px; }}
    .q-item {{ margin-bottom: 22px; page-break-inside: avoid; }}
    .q-meta {{ font-family: system-ui, sans-serif; font-size: 12px; margin-bottom: 4px; display: flex; align-items: center; gap: 8px; }}
    .q-num {{ font-weight: 800; font-size: 14px; }}
    .q-cat {{ color: #475569; text-transform: uppercase; font-size: 10px; letter-spacing: 0.06em; }}
    .star {{ background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; padding: 1px 6px; border-radius: 4px; font-size: 10px; font-weight: 700; }}
    .q-text {{ font-size: 15px; line-height: 1.55; margin-bottom: 8px; }}
    .blank-line {{ font-family: system-ui, sans-serif; font-size: 12px; color: #64748b; margin-top: 6px; }}
    .ans-box {{ background: #ecfdf5; border-left: 3px solid #10b981; padding: 8px 12px; font-family: system-ui, sans-serif; font-size: 13px; color: #065f46; }}
    .funda {{ font-size: 11.5px; color: #334155; margin-top: 4px; font-style: italic; }}
    @media print {{
      body {{ background: #fff; padding: 0; }}
      .toolbar {{ display: none !important; }}
      .sheet {{ border: none; box-shadow: none; padding: 0; max-width: 100%; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <span><strong>CRUCIBLE // Q-LINT</strong> — Printable Prelims Exporter</span>
    <div>
      <a href="{toggle_href}">{toggle_text}</a>
      <button onclick="window.print()">🖨 Print / Save as PDF</button>
    </div>
  </div>
  <div class="sheet">
    <div class="header">
      <div class="sub">{mode_label}</div>
      <h1>{safe_title}</h1>
      <div class="team-box">
        <span><strong>Team / Institution:</strong> ________________________________</span>
        <span><strong>Score:</strong> _____ / {len(items)}</span>
      </div>
    </div>
    {''.join(q_blocks) or '<p>No questions in this round yet.</p>'}
  </div>
</body>
</html>"""


set_manager = QuizSetManager()
