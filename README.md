# CRUCIBLE // Q-Lint — Competitive Quizmaster Diagnostic IDE (v2.0)

[![Crucible Q-Lint CI](https://github.com/JosephJonathanFernandes/qlint-quizmaster-ide/actions/workflows/ci.yml/badge.svg)](https://github.com/JosephJonathanFernandes/qlint-quizmaster-ide/actions/workflows/ci.yml)

> **AI-Assisted Question Quality Control, Clue-Ablation Workability Linter & Multi-API Federated Truth Engine**  
> Built for competitive quiz circuits (**KQA**, **BQC**, **QFI**, **Nihilanth**, **Campus Open Quizzes**) and engineered with **Groq LPU** (`llama-3.3-70b-versatile` & `llama-3.1-8b-instant`), **Google Gemini** (`gemini-2.5-flash` text + multimodal vision), and **9 Federated Truth-Finding APIs**.

---

## System Architecture

```mermaid
flowchart LR
    Draft["Setter Draft / Slide Image"] --> Seg["Clue Segmenter"]
    Seg --> M1["Module 1: Clue-Ablation, Shannon Entropy &\nGame-Theoretic Pounce EV (+10/-5)"]
    Seg --> M2["Module 2: 1-Hop Search Probe &\nAdversarial 'Cook' Detector"]
    Seg --> M3["Module 3: 9-API Federated Truth Hub &\nUrban Legend Filter"]
    Seg --> M4["Module 4: Disentangled Entity + Angle\nSQLite Archive & Bulk Importer"]
    Draft --> M5["Module 5: Visual Clue Linter\n(Binary EXIF Scan + Gemini Vision)"]
    M1 & M2 & M3 & M4 & M5 --> IDE["Split-Pane Setter IDE v2.0\n(Radar SVG, A/B Compare, LOCO Stress Test, Ctrl+K)"]
    IDE --> Round["Multi-Round Compiler, Cross-Spoiler Scan,\nPrintable Prelims PDF, Host Timer/Scoreboard & Projector Deck"]
```

---

## Complete Feature Matrix

### 5 Core Diagnostic Modules
1. **Module 1 — Clue-Ablation Workability Funnel, Shannon Entropy & Game-Theoretic Pounce EV**
   - Progressive blinded solving across **Gemini 2.5 Flash** (Veteran), **Groq Llama-3.3-70B** (Lateral), and **Groq Llama-3.1-8B** (Campus).
   - Plots Shannon entropy decay $H(A \mid c_{1..i})$, **Game-Theoretic Pounce EV** ($EV = 15p - 5$, $33.3\%$ breakeven), and a **100-Team Tournament Floor Crack Distribution** (Pounce / Bounce / Pass %).
   - Includes **Leave-One-Clue-Out (LOCO) Keystone Stress Testing** and an **Implicit Linguistic Leak Audit** (gendered pronouns, year clustering, verbatim quotes).
2. **Module 2 — Single-Hop Googleability Probe & Adversarial "Cook" Detector**
   - Fires masked clauses against live search APIs to detect 1-hop leaks and suggests 2-hop oblique rewrites.
   - Hunts for competing unintended answers $A' \neq A^*$ ("cooks") such as *John Polidori (The Vampyre)* on an under-constrained 1816 Villa Diodati prompt.
3. **Module 3 — 9-API Federated Truth-Finding Hub & Urban Legend Filter**
   - Parallel async grounding across **Wikipedia REST**, **Wikipedia Search**, **Wikidata KG**, **DuckDuckGo**, **OpenAlex**, **OpenLibrary**, **CrossRef**, **Free Dictionary API**, plus optional **Tavily** and **Serper** keys.
4. **Module 4 — Disentangled "Angle-Aware" Archive Deduplication & Bulk Importer**
   - SQLite archive separating `target_entity` frequency from `canonical_funda` angle similarity, with raw text/Markdown/JSON bulk import.
5. **Module 5 — Visual / Image-Clue Linter**
   - Zero-dependency binary EXIF/PNG metadata & filename spoiler scanner + projector resolution check + **Gemini 2.5 Flash Multimodal Vision** watermark/OCR inspection.

### End-to-End Quizmaster & Co-Setter Workbench
- **⛏ Funda Miner:** Mines 3 ranked lateral angles per entity and ranks `FRESH ANGLE` ahead of `ARCHIVE OVERUSED`.
- **⚖ Side-by-Side A/B Variant Comparator:** Concurrently lints Draft A vs. Draft B to settle co-setter debates with data.
- **🔽/🔼 Difficulty Re-Calibrator & AI Autofix:** Surgical `De-Googleify`, `Block Cook`, `Fix Myth`, `Campus Prelims (Easier)`, and `KQA Finals (Harder)` rewrites with Before/After Diff & Version Snapshots.
- **🔊 Stage Mic TTS Read-Aloud & Oral Cadence Linter:** Hear how questions sound on a microphone and catch long breath clauses (`>38w`).
- **🎯 Live Pounce Playtest Simulator:** Playtest clue-by-clue (`+10/-5` Pounce vs. `+10/0` Bounce) against Gemini & Groq.
- **🕸 2-Hop Connect Builder & 📜 List-It / Bidding Round Verifier:** Wikidata graph connects with SVG topology + finite-list cardinality & boundary arbitration.
- **📋 Multi-Round Compiler, Host Scoreboard & Exporters:** Cross-question spoiler detection, batch round linting, pacing SVG curve, **🖨 Printable Prelims PDF / Master Answer Key**, **📝 Fuzzy Prelims Sheet Grader**, **🏆 Live Host Scoreboard with 30s/15s Web Audio Buzzer Timer**, **🎬 Standalone Projector HTML Slide Deck**, and **💾/📂 Portable Workspace JSON Backup/Restore**.
- **🌙 Show-Night Live Scoring Engine (v1.1):** The host console now persists to a backend SQLite session on *every* award — a mid-final browser refresh or server restart restores teams, scores, current question, and audit log instead of zeroing the night. Includes undo, mid-game team add/rename (events re-pointed), tie-broken standings (score → hits → pounce hits, competition ranking), per-question crack reports, and one-click **Standings CSV / Results Markdown** export. Sessions ride along in Workspace JSON backup/restore.
- **⇄ Spreadsheet & Anki Interchange (v1.1):** Export any round or the full archive to **CSV** (Excel/Sheets-ready), import a co-setter's spreadsheet CSV back into a round with duplicate detection and per-row error reporting (human headers like `Question,Answer` accepted), and export a round as an **Anki TSV revision deck** (front = question, back = answer + funda, category tags).
- **💾 Setter Draft Autosave (v1.1):** Linter inputs (question, answer, aliases, style, mode) autosave to `localStorage` on every keystroke and are restored on reload — a crashed tab never eats an unwritten funda.
- **🧹 Round Integrity Audit (v1.2):** Beyond cross-question spoilers, every round is now scanned for **duplicate target answers**, **near-duplicate prompts** (Jaccard ≥60%), a **difficulty arc** verdict (front-loaded / flat / well-built, by workability thirds), and a **runtime estimate** (spoken reading time + reveal allowance) — shown as warning banners and chips in the Round Compiler.
- **🔀 Reorder & Archive Pull (v1.2):** Shuffle a round (seeded, reproducible), or sort it **Easy → Hard / Hard → Easy** by workability in one click. Archive cards gained **＋ Add to Round**, backed by a pull endpoint that skips answers/texts already in the round.
- **🏅 Prelims Merit List & Finals Cutoff (v1.2):** Grade a whole written paper (the established `Team: Answer` sheets, per question) into a defensible merit list — tie-break ladder total → tiebreaker-question score → correct count — with top-N / minimum-score finals cutoffs, per-question discrimination stats (brutal <20% / gift >90% pass rates), and one-click **Merit CSV / Markdown** export.
- **⇄ Scoreboard Reconciliation (v1.2):** On open, the host console reconciles against the server Show-Night session and adopts server scores/history when the server is ahead (cleared storage, second device, restored backup).
- **✏️ In-Place Set Editing (v1.3):** Fix a typoed question or answer in a round with the **✏️ Edit** button (no more delete + re-add), **rename** rounds, and **delete** rounds (last round protected) — all backed by PATCH/rename/delete endpoints with conflict checks.
- **📺 Projector Standings Board (v1.3):** An audience-safe, scores-only live board at `/api/shownight/projector` — big-type ranks/scores, leader highlight, latest-event ticker, 3-second auto-refresh, zero host controls exposed. Launch it from the Host Console.
- **🎨 v2.0 UX Pass:** (a) **Dark/light theme toggle** — persisted, applied before first paint, flips the design-system surfaces (☀ button or `Ctrl+.`); (b) **collapsible sidebar navigation** — an icon rail mirroring all seven tabs on wide screens, persisted collapsed/expanded, active state synced with the top nav; (c) **global search** (`/` key) — debounced search across every round *and* the archive in one modal, results jump straight into the Round Builder or Linter; (d) **keyboard shortcuts help** (`?` key) listing every binding; (e) visible focus outlines for accessibility. All four also added to the `Ctrl+K` command palette.
- **🎲 Bulk Round from Archive (v1.9):** Create a brand-new round seeded with a random draw from the question bank (`POST /api/sets/bulk-from-archive`) — seeded-reproducible, backfills past duplicates so the round always hits the requested size, and never repeats an answer within the new round.
- **💾 Workspace Backup v2 (v1.9):** Portable JSON backups now carry Show-Night sessions and events alongside archive + rounds (with `exported_at` stamps); v1 bundles still restore.
- **🧾 Run-of-Show Tiebreakers (v1.9):** The printed desk pack now includes the tiebreaker section (hardest questions in order) between the master key and the dispute notes.
- **🛡 Type-to-Delete Guard (v1.9):** Round deletion now requires typing the exact round name — accidental clicks can't wipe a finals set.
- **🎛 Host Console Precision Controls (v1.8):** Jump-to-question selector (recover from a dispute without clicking through), a **Timeout** button (records the direct team's 0 and passes the bounce, synced to the projector timer stop), and click-a-score **QM corrections** (audit-logged MANUAL adjustments — no more silent score edits).
- **👁 CSV Import Preview (v1.8):** Spreadsheet imports now dry-run first: a preview panel lists exactly what will be added, which rows are duplicates (identical text or answer already in round), and which rows are broken — nothing is written until you confirm.
- **⧉ Duplicate Question (v1.8):** Copy any round question in place (renumbering the rest) — handy for same-funda variants across rounds.
- **📜 Live List-It Bidding (v1.7):** A fourth host-console format — per team, prompt the bid and the number actually named; house rule (meet the bid → score every item named, fall short → 0) is recorded as a MANUAL event with the bid/named counts in the audit note, so disputed List-It scores are reconstructable after the show.
- **🗂 Past Nights Browser (v1.7):** Every saved Show-Night session is now browsable after the fact — standings preview, crack counts, and one-click CSV / Results / Projector Board exports per night, plus session deletion with cascade cleanup.
- **⏱ Deck Stage Timer (v1.7):** The exported projector deck gained a big countdown overlay: press **T** for a 30-second stage timer (urgent flash under 5s), without leaving the slide flow.
- **🛡 Input Validation (v1.7):** Round questions can no longer be added with a blank prompt or answer (manager-level guard, API returns a clean error).
- **⚖ Scoring Format Presets (v1.6):** The host console now switches between competitive formats — **Pounce/Bounce +10/−5**, **Direct +10/0**, and **Written Prelims +1/0** — with per-format award buttons synced to the Show-Night engine (delta overrides ride along), persisted across refreshes.
- **📊 Post-Show Calibration Report (v1.6):** After the night, compare the linter's *predicted* crack rate (workability) against what actually happened per question — flags bombs ("predicted easy, died on stage"), pleasant surprises, and well-calibrated questions, with mean predicted-vs-actual summary. Exportable as Markdown from the host console.
- **⚔ Tiebreaker Pack (v1.6):** One click downloads the round's hardest questions (lowest workability) as an ordered tiebreaker pack, ready for when finals end level.
- **🔁 Round Management Completeness (v1.5):** Move questions up/down in the running order (↑/↓ per row), **clone** a whole round (Prelims Set A → B) in one click, and **undo-delete** questions from a persistent trash stack — a misclick on delete no longer costs a retyped question. Archive items can now be deleted from their cards too.
- **🌙 Merit → Finals Night Glue (v1.5):** After building a prelims merit list, one button opens a Show-Night session pre-seeded with exactly the qualified teams at zero, ready for the host console/projector.
- **🎲 Random Archive Draw (v1.5):** One click pulls a random archive question straight into the Linter IDE for a serendipity-driven setting session.
- **🧪 Pre-Flight Go/No-Go Checklist (v1.4):** One panel that answers "can I run this round tonight?" — question count, cross-spoilers, duplicate answers, near-duplicates, unlinted-question count (default-tier marker), average quality, category skew, hard-closer-for-tiebreaks, and runtime fit, rolled into **READY TO GO LIVE / READY WITH WARNINGS / NOT READY**.
- **🧾 Run-of-Show Pack (v1.4):** One printable QM desk document (`/api/sets/export/runofshow`) — suggested slot from the runtime estimate, pre-flight checklist, running order with master answer key, a blank paper scoresheet (laptop-dies insurance), and dispute-notes lines.
- **🔎 Cross-Round Search (v1.4):** "Where did I use Kubrick?" — searches every round's questions and answers from the Archive tab.
- **⏱ Synced Stage Timer (v1.4):** The host console's 30s/15s countdown now syncs to the server and appears on the projector standings board (with urgent flash under 5s and a TIME'S UP state), so the audience sees the clock too.
- **🗄 Archive Analytics (v1.3):** `/api/archive/stats` + header chips in the Archive tab: question/unique-answer counts, year span, top categories, and the **most-targeted answers** hall of shame (fresh-angle fuel).
- **📊 CSE Academic Evaluation Suite:** 5-case empirical benchmark with 1-click **IEEE/ACM LaTeX Table** and **CSV** export.

---

## Quickstart

### Option 1: One-Command Launchers
```powershell
# Windows (PowerShell)
.\run.ps1
```
```bash
# macOS / Linux
chmod +x run.sh && ./run.sh
```

### Option 2: Docker Compose
```bash
docker compose up --build
```

Open **http://127.0.0.1:8000** (or **/docs** for Interactive FastAPI OpenAPI Swagger UI) and click **⚙ Keys** to configure your `GROQ_API_KEY` and `GEMINI_API_KEY`.

---

## Automated Tests (`63/63` Passing)

```powershell
pytest -v
```
