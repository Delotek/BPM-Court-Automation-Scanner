# BPM Job Aid v2.20.2025 Rules Engine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the ad-hoc Auto-Process decision core with a rule-ID-addressed engine implementing every §1–§12 rule from the BPM Job Aid (2/20/2025): section-tagged audit records, required sticky-note metadata, page deletions, Excel-driven duplicates, and non-destructive naming — so every "why excluded" answer is answerable by rule ID.

**Architecture:** A pure `rules_engine.py` (stdlib + PyYAML at module level only) consumes per-file context (page-1 text/layout via PyMuPDF, pypdf-per-page text, existing audit fields) and emits a structured record per PDF: `{decision: INCLUDE|EXCLUDE|REVIEW, rules:[rule IDs], sticky_notes:[strings], page_deletions:[ints], redactions:[…], rename_suffix: str}`. Grouping passes (amended/consolidated) run after per-file audit; the Excel duplicate check runs as an auto-discover pass (Option 3 — visible degradation). `config/bpm_rules.yaml` holds rule IDs + jurisdiction-tagged title patterns next to `config/ny_ad2.yaml`. Wired into `include_exclude_process/pipeline.py` Stage [2/5], Stage [4/5] page/sticky execution, `bpm_court_autoscan/gui/auto_process_tab.py` results table, and `bpm_court_autoscan/gui/worker.py` unchanged.

**Tech Stack:** Python 3.12 stdlib only for `rules_engine.py` (pypdf/pymupdf imported lazily inside functions per CLAUDE.md rule 10), PyYAML for `config/bpm_rules.yaml`, existing `pypdf`/`pymupdf` venv deps. Tests: pytest with pymupdf synthetic PDFs built in `tmp_path` (no binary fixtures in repo).

**Spec:** `docs/superpowers/specs/2026-12-25-bpm-job-aid-rules-engine-design.md` (the design carries rule IDs, automations, and the REVIEW-vs-automated split; this plan carries the implementation order and tests).

## Global Constraints

- Strict boundary: engine code in `bpm_court_autoscan/include_exclude_process/`; rule config at `config/bpm_rules.yaml` next to `config/ny_ad2.yaml`.
- Pure-module rule (CLAUDE.md #10): `rules_engine.py` imports only stdlib + PyYAML at module level; pymupdf/pypdf lazy inside functions.
- Folder names stay `INCLUDED/EXCLUDED/NEEDS_REVIEW/AI_REVIEW` (user-confirmed); decisions map `INCLUDE→INCLUDED`, `EXCLUDE→EXCLUDED`, `REVIEW→NEEDS_REVIEW`.
- GUI layout lock: no new widgets; only results-table columns change (`setWordWrap(True)`, `ResizeToContents`, no clipping).
- Non-destructive: Safe Copy default; collision-safe `_next_available`; `EXCLUDED` files never edited or annotated; workbook never mutated (row-removal list goes to run report).
- Every rule tagged with its spec section number (§1–§12) in code/comments for PDF audit later.

## Review Focus

Input classes/failure modes most likely to bite that no single task's obvious tests cover; each gets a pinned test in its owning task:

1. **openpyxl missing at runtime** — engine must degrade with a visible log line, not crash (Task 10).
2. **Theme-color red vs RGB red ambiguity in Excel** (marked `TODO(verify)`) — match both fonts and fills, degrade if workbook can't parse (Task 10).
3. **Footer page-number sequence tolerance for roman numerals** — TOC/gap detection must not false-positive on legal front matter (Task 5).
4. **Body-vs-stamp margin band classification (60pt edges)** — must not treat full-bleed headers as stamps (Task 3).
5. **Address regex: house-number detection vs partial street+city** — full address EXCLUDE, partial allowed (Task 6).

---

### Task 1: Rule config + engine skeleton

**Files:**
- Create: `config/bpm_rules.yaml`
- Create: `bpm_court_autoscan/include_exclude_process/rules_engine.py`
- Create: `tests/test_rules_engine_skeleton.py`

**Interfaces:**
- Consumes: nothing external.
- Produces: `load_rules() -> dict` (rule IDs with jurisdiction tags + title patterns) and `RuleEngine` class with `__init__(rules, *, ctx: dict)` and `.evaluate() -> dict` stub returning `{decision, rules, sticky_notes, page_deletions, redactions, rename_suffix}` with empty defaults.

- [ ] **Step 1:** Write failing test: `test_rules_engine_skeleton.py` asserts `load_rules()` returns non-empty dict keyed by section-tagged IDs and `RuleEngine({...}).evaluate()` returns the record shape with default `decision == "REVIEW"`.
- [ ] **Step 2:** Run: `pytest tests/test_rules_engine_skeleton.py -q` → FAIL (module not found).
- [ ] **Step 3:** Implement `config/bpm_rules.yaml` (§1–§12 rule IDs with title patterns & jurisdiction tags) + `rules_engine.py` skeleton.
- [ ] **Step 4:** Run: `pytest tests/test_rules_engine_skeleton.py -q` → PASS.
- [ ] **Step 5:** Commit `config/bpm_rules.yaml`, `rules_engine.py`, `tests/test_rules_engine_skeleton.py`.

### Task 2: §1–§3 jurisdiction & document-type classification

**Files:**
- Modify: `bpm_court_autoscan/include_exclude_process/rules_engine.py`
- Test: `tests/test_rules_engine_types.py`

**Interfaces:**
- Consumes: `ctx` keys `page1_text`, `page1_text_blocks` (layout), `filename`, `jurisdiction` (from `detect_court_mode` / court text).
- Produces: `evaluate()` appends rule IDs and sets `decision`:
  - `J1_LOWER_COURT` → EXCLUDE (court ∉ {Supreme Court, Court of Appeals, Appellate Division, Appellate Court})
  - `J2_*` → allow when title matches §2 patterns (jurisdiction-tagged special titles only for their jurisdiction)
  - `J3_NOT_BRIEF` / `J3_*` specific → EXCLUDE per §3 specific titles first
  - `J3_GENERIC_DISALLOWED` → EXCLUDE when no §2 match remains

- [ ] **Step 1:** Write failing tests: `test_rule_j1_lower_court_exclude`, `test_rule_j2_special_title_ohio`, `test_rule_j3_motion_to_dismiss_exclude`, `test_rule_j3_not_a_brief_default_exclude`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement §1–§3 detector functions + wire into `evaluate()`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `rules_engine.py`, `tests/test_rules_engine_types.py`.

### Task 3: §4 five required pieces of court information (body vs stamp)

**Files:**
- Modify: `rules_engine.py`
- Test: `tests/test_rules_engine_fields.py`

**Interfaces:**
- Consumes: `ctx` keys `page1_text`, `page1_text_blocks` (PyMuPDF blocks with rects), plus existing audit `docket/court/parties/title/date`.
- Produces: rule IDs `F1_STAMP_ONLY_{DOCKET,COURT,PARTIES,TITLE}` / `F1_MISSING_DATE` / `F1_UNVERIFIABLE_ME`; margin-band helper `is_stamp_only(rect)` (edges ≤ 60pt); date fallbacks stamp→filename→metadata.

- [ ] **Step 1:** Write failing tests: stamp-only docket → EXCLUDE `F1_STAMP_ONLY_DOCKET`; missing fields in Maine → EXCLUDE `F1_UNVERIFIABLE_ME`; missing fields in NY → REVIEW `F1_MISSING_DATE`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement body-vs-stamp classification + date fallback chain.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `rules_engine.py`, `tests/test_rules_engine_fields.py`.

### Task 4: §5 special jurisdiction & sticky-note exceptions

**Files:**
- Modify: `rules_engine.py`
- Test: `tests/test_rules_engine_exceptions.py`

**Interfaces:**
- Consumes: fields from Task 3 + `filename` vs document-district text.
- Produces: `X5_DISTRICT_DISCREPANCY` (INCLUDE via filename district, sticky note), `X5_IN_NO_DOCKET` (INCLUDE override; sticky `DOCKET NUMBER: "There is no docket number for this case. Please use No_Docket_in_Original."`), `X5_SC_STAMP_MISMATCH` (INCLUDE; sticky `COURT NAME: "Follow the stamp."`) — exceptions override §4 excludes.

- [ ] **Step 1:** Write failing tests for all three exceptions incl. exact sticky strings.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement override logic + sticky-note record emission.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `rules_engine.py`, `tests/test_rules_engine_exceptions.py`.

### Task 5: §6 first-page appendix + §7 quality checks

**Files:**
- Modify: `rules_engine.py`
- Test: `tests/test_rules_engine_quality.py`

**Interfaces:**
- Consumes: `page1_text` (for "Contents of Appendix"), per-page text/footer blocks, filename, OCR/low-text flag.
- Produces: `A6_APPENDIX_FIRST_PAGE` → EXCLUDE; `Q7_TOC_PAGE_GAP`/`Q7_NON_SUBSTANTIVE`/`Q7_JOINDER` → EXCLUDE; `Q7_STRICKEN`/`Q7_SEALED` → EXCLUDE; `Q7_ILLEGIBLE` → REVIEW.

- [ ] **Step 1:** Write failing tests: "Contents of Appendix" on p.1 → EXCLUDE; stricken/sealed → EXCLUDE; low-text image-only → REVIEW; roman-numeral front matter not flagged as gap.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement appendix-page-1 check, footer sequence, substantive-body heuristics, stricken/sealed detectors.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `rules_engine.py`, `tests/test_rules_engine_quality.py`.

### Task 6: §8 sensitive & restricted case types

**Files:**
- Modify: `rules_engine.py`
- Test: `tests/test_rules_engine_sensitive.py`

**Interfaces:**
- Consumes: `page1_text`, `caption` (from parties/text), `jurisdiction`.
- Produces: `S8_ADOPTION`/`S8_TPR`/`S8_JUVENILE` → EXCLUDE; `S8_SEXUAL_VICTIM_NAME`/`S8_GA_VICTIM` → EXCLUDE (GA: full name OR initials + criminal); `S8_GRAPHIC_ABUSE` → REVIEW/EXCLUDE; `S8_FULL_ADDRESS` → EXCLUDE (house number); partial street+city allowed.

- [ ] **Step 1:** Write failing tests: adoption EXCLUDE; Georgia victim initials criminal EXCLUDE; full address EXCLUDE; partial address allowed.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement §8 detectors.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `rules_engine.py`, `tests/test_rules_engine_sensitive.py`.

### Task 7: §9 confidential / unredacted info (appendix deletion + body redaction)

**Files:**
- Modify: `rules_engine.py`, `bpm_court_autoscan/include_exclude_process/pdf_cleaner.py`
- Test: `tests/test_rules_engine_confidential.py`

**Interfaces:**
- Consumes: per-page text (pypdf).
- Produces: `C9_APPENDIX_CONFIDENTIAL` → page-deletion list (extensible tokens: SSN/SSS, TIN, SID, DL, bank account, medical); `C9_BODY_CONFIDENTIAL` → `redactions[]` (PyMuPDF `add_redact_annot` targets) or EXCLUDE if image page; `C9_ALREADY_REDACTED` → INCLUDE.

- [ ] **Step 1:** Write failing tests: SSN on appendix page → deletion list; medical record in body → redaction target; `[REDACTED]` document → INCLUDE.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement per-page confidential scan + extend `pdf_cleaner.py` restricted tokens (SID #, bank account) to surface deletion page numbers.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit both files + test.

### Task 8: §10 duplicates & amended versions (post-audit grouping)

**Files:**
- Modify: `rules_engine.py` (add grouping entry points)
- Test: `tests/test_rules_engine_duplicates.py`

**Interfaces:**
- Consumes: full result list + per-record docket/caption.
- Produces: `D10_AMENDED_SUPERSEDED` (older → EXCLUDE, webstar-ticket flag), `D10_CONSOLIDATED_DUP` (one copy INCLUDED), `D10_LEXIS_DUP` (optional existing stage handoff).

- [ ] **Step 1:** Write failing tests: amended version supersedes older (older EXCLUDED + webstar flag); consolidated duplicate EXCLUDED.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement grouping passes after per-file evaluate().
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `rules_engine.py`, `tests/test_rules_engine_duplicates.py`.

### Task 9: §11 excluded file naming convention

**Files:**
- Modify: `bpm_court_autoscan/include_exclude_process/pipeline.py`
- Test: `tests/test_rules_engine_naming.py`

**Interfaces:**
- Consumes: EXCLUDED record `reason` slug.
- Produces: filename `<stem> <reason-slug>.pdf` (e.g. `not a brief`, `dupindupcheckingexcel`), collision-safe via `_next_available`, no content edits / no notes.

- [ ] **Step 1:** Write failing tests: `EXCLUDED` record with reason "not a brief" → final name `<stem> not a brief.pdf`; duplicate → `dupindupcheckingexcel`; collision-safe.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Wire reason-suffix naming into pipeline rename for EXCLUDED rows.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `pipeline.py`, `tests/test_rules_engine_naming.py`.

### Task 10: §12 cleanup pages + Excel duplicate check (Option 3, visible degrade)

**Files:**
- Modify: `rules_engine.py`, `bpm_court_autoscan/include_exclude_process/pipeline.py`
- Test: `tests/test_rules_engine_excel_dup.py`, `tests/test_rules_engine_cleanup.py`

**Interfaces:**
- Consumes: per-page restricted-page scan (extends Task 7 tokens with Westlaw/medical), optional workbook path.
- Produces: `P12_WESTLAW_PAGES`/`P12_MEDICAL_PAGES`/`P12_CONFIDENTIAL_PAGES` → page deletions; `D10_EXCEL_DUP` → EXCLUDE + `dupindupcheckingexcel` suffix + row index in report; visible log line when Excel missing/unparseable; workbook never mutated.

- [ ] **Step 1:** Write failing tests: Westlaw page → deletion list; matching red-flag Excel row → EXCLUDE + suffix; no Excel found → log line + continue (no crash).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement Excel auto-discover (`*Duplicate Checking*.xlsx` in source + parent), openpyxl red-font/fill matching (with `TODO(verify)` for theme-color edge cases), and page-deletion pass into pipeline Stage [4/5].
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `rules_engine.py`, `pipeline.py`, both tests.

### Task 11: GUI results table columns + word wrap

**Files:**
- Modify: `bpm_court_autoscan/gui/auto_process_tab.py`

**Interfaces:**
- Consumes: record fields `decision`, `rules[]`, `sticky_notes[]`, `page_deletions[]` from pipeline report.
- Produces: results-table columns `["Decision", "Rules", "Sticky Notes", "Deleted Pages", "Final Filename"]` with `setWordWrap(True)`, `ResizeToContents`, no clipping; selection detail box unchanged.

- [ ] **Step 1:** Write failing test (headless GUI-free if possible, else import-only smoke): table header labels contain all five columns; items set with word wrap.
- [ ] **Step 2:** Run → FAIL (headers missing).
- [ ] **Step 3:** Modify `_refresh_results_table`-area to emit new columns wrapped.
- [ ] **Step 4:** Run → PASS; `python -m compileall -q bpm_court_autoscan`.
- [ ] **Step 5:** Commit `auto_process_tab.py`.

### Task 12: Unit test sweep + docs (PROJECT_STATUS.md, CLAUDE.md, workflow guide)

**Files:**
- Modify: `tests/test_rules_engine_*.py` (gap fill), `docs/PROJECT_STATUS.md`, `bpm_court_autoscan/CLAUDE.md` (or repo CLAUDE.md), create `docs/workflow_guide/Auto-Process Rules Guide.md`
- Test: run full existing suite + new rule tests.

**Interfaces:** none new — verification only.

- [ ] **Step 1:** Write any missing per-rule tests identified by self-review gaps.
- [ ] **Step 2:** Run: `python -m pytest -q` (targeted non-GUI subset if GUI hangs, as prior) → PASS.
- [ ] **Step 3:** Update `PROJECT_STATUS.md` handoff; add Auto-Process rules note to CLAUDE.md; write user guide doc.
- [ ] **Step 4:** Commit docs + any test gap fills.

### Task 13: End-to-end verification

**Files:** none (verification task)

**Interfaces:** real pipeline `run_auto_process` on a folder with synthetic INCLUDE/EXCLUDE/REVIEW/Excel-dup scenarios built in `tmp_path`.

- [ ] **Step 1:** Build synthetic test folder exercising every automated rule + §5 exceptions + Excel red-flag row.
- [ ] **Step 2:** Run `run_auto_process` end-to-end; assert per-file decisions match expected rule IDs exactly; assert `EXCLUDED/` files have zero annotations and suffixed names.
- [ ] **Step 3:** Run: `python -m compileall -q bpm_court_autoscan tools` → clean; `pytest tests/test_rules_engine_*.py tests/test_collect_core.py -q --tb=short` → PASS.
- [ ] **Step 4:** Commit (no test fixtures committed).

---

## Self-review

1. **Spec coverage:** Every §1–§12 rule has at least one task: §1 (T2), §2 (T2), §3 (T2), §4 (T3), §5 (T4), §6 (T5), §7 (T5), §8 (T6), §9 (T7), §10 (T8 + Excel in T10), §11 (T9), §12 (T7 + T10). None skipped or merged.
2. **Step scan:** Each step has exactly one test/code/command/commit unit. No step body is auto-generated from signature+tests (only signatures + exact spec values given). One omission risk: exact roman-numeral tolerance in T5 — pinned as a test assertion to remove ambiguity.
3. **Type consistency:** `evaluate()` record shape defined in T1 (`{decision, rules, sticky_notes, page_deletions, redactions, rename_suffix}`); all later tasks append to that same dict — consistent.
4. **Review Focus:** all five input classes pinned to owning tasks (T3: 1? no — T3 owns 4; T5 owns 3; T6 owns 5; T10 owns 1+2).
5. **Proportion: plan is smaller than the spec it implements — no transcript bodies.

**Plan complete and saved to `docs/superpowers/plans/2026-12-25-bpm-job-aid-rules-engine.md`. Please review the plan. Does it capture what you want, and which execution approach should we use?**

- **Subagent-driven** — fresh implementer + fresh reviewer per task; most thorough, costs a context per task/review.
- **Native** — I implement every task myself in this session, then one fresh reviewer checks the whole branch; cheapest/fastest, no independent review until end.

I recommend **Native** for this plan: the tasks are tightly chained through one shared `evaluate()` record shape (subagent hand-offs would repeatedly re-read the same interfaces), and a shipped mistake here (mis-EXCLUDED briefs) costs re-verification anyway, so one end review of the finished branch is the right gate.
