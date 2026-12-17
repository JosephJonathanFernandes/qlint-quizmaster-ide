"""Show-Night Engine: persistent live-quiz scoring sessions for the quizmaster's stage.

The setter IDE already lints questions; this module owns the *night itself* —
team rosters, every pounce/bounce/direct award as an auditable event row,
undo, tie-broken standings, per-question crack statistics, and exportable
results. State lives in SQLite so a browser refresh (or a laptop restart)
three rounds into a final cannot wipe the scoreboard.
"""
from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent / "show_night.sqlite3"

# Canonical scoring actions. MANUAL carries a caller-supplied delta
# (e.g. +5 for a part-answer in a List-It, -10 for an unbounded-negatives round).
ACTION_DELTAS: Dict[str, int] = {
    "POUNCE_HIT": 10,
    "POUNCE_MISS": -5,
    "BOUNCE_HIT": 10,
    "DIRECT_HIT": 10,
    "PASS": 0,
    "MANUAL": 0,
}
POUNCE_ACTIONS = ("POUNCE_HIT", "POUNCE_MISS")
HIT_ACTIONS = ("POUNCE_HIT", "BOUNCE_HIT", "DIRECT_HIT")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ShowNightEngine:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS show_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    set_name TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'LIVE',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS show_teams (
                    session_id INTEGER NOT NULL,
                    team_name TEXT NOT NULL,
                    seed_order INTEGER NOT NULL,
                    PRIMARY KEY (session_id, team_name)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS show_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL,
                    team_name TEXT NOT NULL,
                    question_pos INTEGER NOT NULL DEFAULT 1,
                    action TEXT NOT NULL,
                    delta INTEGER NOT NULL,
                    note TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            # v1.4 synced stage-timer columns (idempotent migration for older DBs).
            cols = {r[1] for r in conn.execute("PRAGMA table_info(show_sessions)").fetchall()}
            if "timer_ends_at" not in cols:
                conn.execute("ALTER TABLE show_sessions ADD COLUMN timer_ends_at TEXT")
            if "timer_seconds" not in cols:
                conn.execute("ALTER TABLE show_sessions ADD COLUMN timer_seconds INTEGER DEFAULT 0")
            conn.commit()

    def set_timer(self, session_id: int, seconds: int) -> Optional[Dict[str, Any]]:
        """Arm (seconds>0) or clear (seconds<=0) the synced stage countdown."""
        seconds = int(seconds)
        ends_at = None
        if seconds > 0:
            from datetime import datetime, timedelta, timezone

            ends_at = (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
        with self._conn() as conn:
            if conn.execute(
                "SELECT 1 FROM show_sessions WHERE id = ?", (session_id,)
            ).fetchone() is None:
                return None
            conn.execute(
                "UPDATE show_sessions SET timer_ends_at = ?, timer_seconds = ? WHERE id = ?",
                (ends_at, max(0, seconds), session_id),
            )
            conn.commit()
        return self.get_session(session_id)

    # ------------------------------------------------------------------ CRUD
    def create_session(self, set_name: str, title: str, teams: List[str]) -> Dict[str, Any]:
        roster = [t.strip() for t in teams if t and t.strip()]
        if not roster:
            roster = [f"Team {i + 1}" for i in range(6)]
        # Deduplicate while preserving order.
        seen: set[str] = set()
        roster = [t for t in roster if not (t.lower() in seen or seen.add(t.lower()))]
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO show_sessions (set_name, title, status, created_at) VALUES (?, ?, 'LIVE', ?)",
                (set_name or "Untitled Round", title or set_name or "Live Night", _now()),
            )
            sid = cur.lastrowid
            conn.executemany(
                "INSERT INTO show_teams (session_id, team_name, seed_order) VALUES (?, ?, ?)",
                [(sid, name, i) for i, name in enumerate(roster)],
            )
            conn.commit()
        return self.get_session(sid)

    def list_sessions(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM show_sessions ORDER BY id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_session(self, session_id: int) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM show_sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return None
            teams = [
                r["team_name"]
                for r in conn.execute(
                    "SELECT team_name FROM show_teams WHERE session_id = ? ORDER BY seed_order",
                    (session_id,),
                ).fetchall()
            ]
            events = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM show_events WHERE session_id = ? ORDER BY id ASC",
                    (session_id,),
                ).fetchall()
            ]
        session = dict(row)
        session["teams"] = teams
        session["events"] = events
        session["standings"] = self._standings(session_id, teams, events)
        session["question_stats"] = self._question_stats(events)
        return session

    def add_team(self, session_id: int, team_name: str) -> Optional[Dict[str, Any]]:
        name = (team_name or "").strip()
        if not name:
            return self.get_session(session_id)
        with self._conn() as conn:
            exists = conn.execute(
                "SELECT 1 FROM show_sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if exists is None:
                return None
            nxt = conn.execute(
                "SELECT COALESCE(MAX(seed_order), -1) + 1 FROM show_teams WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
            conn.execute(
                "INSERT OR IGNORE INTO show_teams (session_id, team_name, seed_order) VALUES (?, ?, ?)",
                (session_id, name, nxt),
            )
            conn.commit()
        return self.get_session(session_id)

    def rename_team(self, session_id: int, old_name: str, new_name: str) -> Optional[Dict[str, Any]]:
        """Rename a roster team and retroactively re-point its events (standings stay intact)."""
        new = (new_name or "").strip()
        if not new or new == old_name:
            return self.get_session(session_id)
        with self._conn() as conn:
            if conn.execute(
                "SELECT 1 FROM show_sessions WHERE id = ?", (session_id,)
            ).fetchone() is None:
                return None
            conn.execute(
                "UPDATE show_teams SET team_name = ? WHERE session_id = ? AND team_name = ?",
                (new, session_id, old_name),
            )
            conn.execute(
                "UPDATE show_events SET team_name = ? WHERE session_id = ? AND team_name = ?",
                (new, session_id, old_name),
            )
            conn.commit()
        return self.get_session(session_id)

    def delete_session(self, session_id: int) -> bool:
        with self._conn() as conn:
            conn.execute("DELETE FROM show_events WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM show_teams WHERE session_id = ?", (session_id,))
            cur = conn.execute("DELETE FROM show_sessions WHERE id = ?", (session_id,))
            conn.commit()
            return cur.rowcount > 0

    def close_session(self, session_id: int) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            conn.execute(
                "UPDATE show_sessions SET status = 'CLOSED' WHERE id = ?", (session_id,)
            )
            conn.commit()
        return self.get_session(session_id)

    # --------------------------------------------------------------- events
    def record_event(
        self,
        session_id: int,
        team_name: str,
        question_pos: int,
        action: str,
        delta: Optional[int] = None,
        note: str = "",
    ) -> Optional[Dict[str, Any]]:
        action = (action or "").strip().upper()
        if action not in ACTION_DELTAS:
            raise ValueError(f"Unknown scoring action: {action!r}. Valid: {sorted(ACTION_DELTAS)}")
        applied = ACTION_DELTAS[action] if delta is None else int(delta)
        with self._conn() as conn:
            if conn.execute(
                "SELECT 1 FROM show_sessions WHERE id = ?", (session_id,)
            ).fetchone() is None:
                return None
            # Auto-register late teams (host typed a new name mid-round).
            nxt = conn.execute(
                "SELECT COALESCE(MAX(seed_order), -1) + 1 FROM show_teams WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
            conn.execute(
                "INSERT OR IGNORE INTO show_teams (session_id, team_name, seed_order) VALUES (?, ?, ?)",
                (session_id, team_name, nxt),
            )
            cur = conn.execute(
                """
                INSERT INTO show_events (session_id, team_name, question_pos, action, delta, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, team_name, max(1, int(question_pos)), action, applied, note or "", _now()),
            )
            event_id = cur.lastrowid
            conn.commit()
        return {
            "id": event_id,
            "session_id": session_id,
            "team_name": team_name,
            "question_pos": max(1, int(question_pos)),
            "action": action,
            "delta": applied,
            "note": note or "",
        }

    def undo_last(self, session_id: int) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM show_events WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                (session_id,),
            ).fetchone()
            if row is None:
                return None
            conn.execute("DELETE FROM show_events WHERE id = ?", (row["id"],))
            conn.commit()
        return dict(row)

    # ------------------------------------------------------------ analytics
    @staticmethod
    def _standings(
        session_id: int, teams: List[str], events: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        agg: Dict[str, Dict[str, Any]] = {
            t: {
                "team_name": t,
                "session_id": session_id,
                "score": 0,
                "hits": 0,
                "pounce_attempts": 0,
                "pounce_hits": 0,
                "events": 0,
            }
            for t in teams
        }
        for ev in events:
            a = agg.setdefault(
                ev["team_name"],
                {
                    "team_name": ev["team_name"],
                    "session_id": session_id,
                    "score": 0,
                    "hits": 0,
                    "pounce_attempts": 0,
                    "pounce_hits": 0,
                    "events": 0,
                },
            )
            a["score"] += int(ev["delta"])
            a["events"] += 1
            if ev["action"] in HIT_ACTIONS:
                a["hits"] += 1
            if ev["action"] in POUNCE_ACTIONS:
                a["pounce_attempts"] += 1
            if ev["action"] == "POUNCE_HIT":
                a["pounce_hits"] += 1
        rows = list(agg.values())
        for r in rows:
            r["pounce_accuracy_pct"] = (
                round(100.0 * r["pounce_hits"] / r["pounce_attempts"], 1)
                if r["pounce_attempts"]
                else 0.0
            )
        # Tie-break: score, then total hits, then pounce hits, then name.
        rows.sort(
            key=lambda r: (-r["score"], -r["hits"], -r["pounce_hits"], r["team_name"].lower())
        )
        # Competition ranking ("1224"): equal score+hits+pounce_hits share a rank.
        prev_key: Optional[tuple] = None
        prev_rank = 0
        for i, r in enumerate(rows):
            key = (r["score"], r["hits"], r["pounce_hits"])
            r["rank"] = prev_rank if key == prev_key else i + 1
            prev_key, prev_rank = key, r["rank"]
        return rows

    @staticmethod
    def _question_stats(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        by_pos: Dict[int, Dict[str, Any]] = {}
        for ev in events:
            s = by_pos.setdefault(
                int(ev["question_pos"]),
                {"question_pos": int(ev["question_pos"]), "attempts": 0, "hits": 0,
                 "pounce_misses": 0, "cracked": False, "scoring_teams": []},
            )
            if ev["action"] in HIT_ACTIONS or ev["action"] in POUNCE_ACTIONS:
                s["attempts"] += 1
            if ev["action"] in HIT_ACTIONS:
                s["hits"] += 1
                s["cracked"] = True
                if ev["team_name"] not in s["scoring_teams"]:
                    s["scoring_teams"].append(ev["team_name"])
            if ev["action"] == "POUNCE_MISS":
                s["pounce_misses"] += 1
        return [by_pos[k] for k in sorted(by_pos)]

    def latest_session_id(self) -> Optional[int]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id FROM show_sessions WHERE status = 'LIVE' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row is None:
                row = conn.execute("SELECT id FROM show_sessions ORDER BY id DESC LIMIT 1").fetchone()
        return row[0] if row else None

    def projector_html(self, session_id: int) -> Optional[str]:
        """Audience-safe standalone standings board: big type, scores only,
        no host controls, poll-refreshes from the session JSON every 3s."""
        session = self.get_session(session_id)
        if session is None:
            return None
        import html as _html
        import json as _json

        title = _html.escape(session["title"])
        payload = _json.dumps({"session_id": session_id}).replace("<", "\\u003c")
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>{title} — Live Standings</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: radial-gradient(circle at top right, #1e1b4b, #060911 70%); color: #f8fafc; font-family: -apple-system, "Segoe UI", Roboto, sans-serif; min-height: 100vh; padding: 40px 56px; }}
  h1 {{ font-size: 40px; background: linear-gradient(90deg,#818cf8,#22d3ee); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }}
  .sub {{ color: #94a3b8; font-size: 16px; margin: 6px 0 28px; }}
  .row {{ display: flex; align-items: center; justify-content: space-between; padding: 14px 22px; margin-bottom: 10px; border-radius: 16px; background: rgba(15,23,42,.85); border: 1px solid #1e293b; }}
  .row.leader {{ border-color: #f59e0b; box-shadow: 0 0 24px rgba(245,158,11,.25); }}
  .rank {{ font-size: 26px; font-weight: 800; color: #fbbf24; width: 72px; }}
  .team {{ font-size: 28px; font-weight: 700; flex: 1; }}
  .meta {{ font-size: 14px; color: #94a3b8; margin-right: 24px; }}
  .score {{ font-size: 40px; font-weight: 800; font-family: ui-monospace, monospace; min-width: 110px; text-align: right; }}
  .pos {{ color: #6ee7b7; }} .neg {{ color: #fda4af; }}
  #ticker {{ margin-top: 24px; font-size: 15px; color: #cbd5e1; min-height: 22px; }}
  #timer {{ display: none; text-align: center; font-size: 64px; font-weight: 800; font-family: ui-monospace, monospace; padding: 10px; margin-bottom: 22px; border-radius: 16px; background: rgba(8,145,178,.18); border: 2px solid #0891b2; color: #67e8f9; }}
  #timer.urgent {{ background: rgba(225,29,72,.22); border-color: #e11d48; color: #fda4af; animation: pulse 1s infinite; }}
  .flash {{ animation: pulse 1.2s ease-out; }}
  @keyframes pulse {{ 0% {{ background: rgba(245,158,11,.45); }} 100% {{ background: rgba(15,23,42,.85); }} }}
</style>
</head>
<body>
  <h1>{title}</h1>
  <div class="sub">Live Standings · auto-refreshing · Crucible Show-Night</div>
  <div id="timer">0:30</div>
  <div id="board"><div class="sub">Waiting for scores…</div></div>
  <div id="ticker"></div>
  <script>
    const SESSION = {payload};
    let lastEventId = 0, firstLoad = true, timerEndsAt = null;
    function tickTimer() {{
      const el = document.getElementById('timer');
      if (!timerEndsAt) {{ el.style.display = 'none'; return; }}
      const remain = Math.max(0, Math.round((Date.parse(timerEndsAt) - Date.now()) / 1000));
      el.style.display = 'block';
      el.textContent = remain > 0 ? Math.floor(remain / 60) + ':' + String(remain % 60).padStart(2, '0') : "TIME'S UP";
      el.classList.toggle('urgent', remain <= 5);
    }}
    setInterval(tickTimer, 250);
    function esc(s) {{ return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }}
    async function refresh() {{
      try {{
        const res = await fetch('/api/shownight/sessions/' + SESSION.session_id);
        const s = await res.json();
        timerEndsAt = s.timer_ends_at || null;
        tickTimer();
        const board = document.getElementById('board');
        board.innerHTML = (s.standings || []).map((r, i) => `
          <div class="row ${{i === 0 ? 'leader' : ''}} ${{!firstLoad && r._flash ? 'flash' : ''}}">
            <span class="rank">#${{r.rank}}</span>
            <span class="team">${{esc(r.team_name)}}</span>
            <span class="meta">${{r.hits}} correct · pounce ${{r.pounce_hits}}/${{r.pounce_attempts}}</span>
            <span class="score ${{r.score >= 0 ? 'pos' : 'neg'}}">${{r.score}}</span>
          </div>`).join('') || '<div class="sub">No teams yet.</div>';
        const events = s.events || [];
        const latest = events[events.length - 1];
        if (latest && latest.id !== lastEventId) {{
          lastEventId = latest.id;
          if (!firstLoad) {{
            document.getElementById('ticker').textContent =
              'Latest: Q' + latest.question_pos + ' · ' + latest.team_name + ' · ' +
              latest.action.replace('_', ' ') + ' (' + (latest.delta >= 0 ? '+' : '') + latest.delta + ')';
          }}
        }}
        firstLoad = false;
      }} catch (e) {{ /* keep last board on transient errors */ }}
    }}
    refresh(); setInterval(refresh, 3000);
  </script>
</body>
</html>"""

    def calibration_report(
        self, session_id: int, questions: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """Post-show calibration: predicted workability vs actual on-night crack rates.

        ``questions`` are set questions in running order (position = index+1).
        A question's *actual* crack rate is hits/attempts on the night; its
        *predicted* rate is the linter's workability score / 100. The biggest
        gaps in each direction are the setter's lessons for the next set.
        """
        session = self.get_session(session_id)
        if session is None:
            return None
        events = session["events"]
        rows: List[Dict[str, Any]] = []
        for qi, q in enumerate(questions, start=1):
            q_events = [e for e in events if int(e["question_pos"]) == qi]
            attempts = sum(1 for e in q_events if e["action"] in HIT_ACTIONS or e["action"] in POUNCE_ACTIONS)
            hits = sum(1 for e in q_events if e["action"] in HIT_ACTIONS)
            predicted = round(float(q.get("workability_score", 0)) / 100.0, 2)
            actual = round(hits / attempts, 2) if attempts else None
            rows.append({
                "position": qi,
                "target_answer": q.get("target_answer", ""),
                "category": q.get("category", ""),
                "predicted_crack_rate": predicted,
                "attempts": attempts,
                "hits": hits,
                "actual_crack_rate": actual,
                "gap": round(predicted - actual, 2) if actual is not None else None,
                "verdict": (
                    "NO DATA (never attempted)"
                    if actual is None
                    else "BOMBED (predicted easy, died on stage)" if predicted - actual >= 0.35
                    else "OVER-HARD LABEL (predicted brutal, cracked anyway)" if actual - predicted >= 0.35
                    else "WELL CALIBRATED"
                ),
            })
        measured = [r for r in rows if r["actual_crack_rate"] is not None]
        summary = {
            "questions_measured": len(measured),
            "mean_predicted": round(sum(r["predicted_crack_rate"] for r in measured) / len(measured), 2) if measured else None,
            "mean_actual": round(sum(r["actual_crack_rate"] for r in measured) / len(measured), 2) if measured else None,
            "biggest_bombs": [r["target_answer"] for r in sorted(measured, key=lambda r: -(r["gap"] or 0))[:3] if (r["gap"] or 0) >= 0.35],
            "pleasant_surprises": [r["target_answer"] for r in sorted(measured, key=lambda r: (r["gap"] or 0))[:3] if (r["gap"] or 0) <= -0.35],
        }
        return {"session_id": session_id, "rows": rows, "summary": summary}

    def calibration_markdown(
        self, session_id: int, questions: List[Dict[str, Any]]
    ) -> Optional[str]:
        report = self.calibration_report(session_id, questions)
        if report is None:
            return None
        s = report["summary"]
        lines = [
            f"# Post-Show Calibration Report — Session {session_id}",
            "",
            f"- **Questions measured:** {s['questions_measured']}",
            f"- **Mean predicted crack rate:** {s['mean_predicted']}",
            f"- **Mean actual crack rate:** {s['mean_actual']}",
            f"- **Biggest bombs:** {', '.join(s['biggest_bombs']) or '—'}",
            f"- **Pleasant surprises:** {', '.join(s['pleasant_surprises']) or '—'}",
            "",
            "| Q | Answer | Predicted | Attempts | Hits | Actual | Verdict |",
            "|---:|---|---:|---:|---:|---:|---|",
        ]
        for r in report["rows"]:
            lines.append(
                f"| {r['position']} | {r['target_answer']} | {r['predicted_crack_rate']} "
                f"| {r['attempts']} | {r['hits']} | {r['actual_crack_rate'] if r['actual_crack_rate'] is not None else '—'} | {r['verdict']} |"
            )
        return "\n".join(lines) + "\n"

    def standings_csv(self, session_id: int) -> Optional[str]:
        session = self.get_session(session_id)
        if session is None:
            return None
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["rank", "team", "score", "hits", "pounce_hits", "pounce_attempts", "pounce_accuracy_pct"])
        for r in session["standings"]:
            w.writerow([r["rank"], r["team_name"], r["score"], r["hits"],
                        r["pounce_hits"], r["pounce_attempts"], r["pounce_accuracy_pct"]])
        return buf.getvalue()

    def results_markdown(self, session_id: int) -> Optional[str]:
        session = self.get_session(session_id)
        if session is None:
            return None
        lines = [
            f"# {session['title']} — Show Results",
            "",
            f"- **Round set:** {session['set_name']}",
            f"- **Status:** {session['status']}",
            f"- **Scoring events:** {len(session['events'])}",
            "",
            "| Rank | Team | Score | Hits | Pounce (H/A) | Pounce % |",
            "|---:|---|---:|---:|---:|---:|",
        ]
        for r in session["standings"]:
            lines.append(
                f"| {r['rank']} | **{r['team_name']}** | {r['score']} | {r['hits']} "
                f"| {r['pounce_hits']}/{r['pounce_attempts']} | {r['pounce_accuracy_pct']}% |"
            )
        stats = session["question_stats"]
        if stats:
            lines += ["", "## Per-Question Crack Report", "",
                      "| Q | Attempts | Hits | Pounce Misses | Cracked | Scoring Teams |",
                      "|---:|---:|---:|---:|---|---|"]
            for s in stats:
                lines.append(
                    f"| {s['question_pos']} | {s['attempts']} | {s['hits']} | {s['pounce_misses']} "
                    f"| {'YES' if s['cracked'] else 'no'} | {', '.join(s['scoring_teams']) or '—'} |"
                )
        return "\n".join(lines) + "\n"


show_night = ShowNightEngine()
