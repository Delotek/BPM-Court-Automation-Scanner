# Lexis Automation — Actual Code Execution (Audit)

Read-only audit of the live code paths. Source of truth: `bpm_court_autoscan/include_exclude_process/lexis_dup_check.py`, `lexis_browser.py`, `pipeline.py`, `gui/worker.py`, `gui/auto_process_tab.py`.

## 1. Exact Call Flow (UI → File Output)

1. `gui/auto_process_tab.py` starts `ProcessorWorker` (`gui/worker.py` `ProcessorWorker.run()`).
2. `ProcessorWorker.run()` constructs a `FixedPortCDPBrowserSession(port=lexis_port=9222, channel="chrome", ...)` (no profile_dir → default `lexis_profile_dir()`). If construction/attach fails, logs `[LEXIS SKIPPED: ...]` and sets `lexis_session=None`. Otherwise `lexis_session=session` (client stays alive during the run; `shutdown_client()` in finally).
3. Calls `run_auto_process(collected_dir, ..., lexis_session=lexis_session, ...)` (`pipeline.py`).
4. Stage [1/5] `scan_collected_dir`; Stage [2/5] per-PDF `classify_pdf_local` + rules engine; copies into INCLUDED/EXCLUDED/NEEDS_REVIEW.
5. Stage [3/5] gate (`pipeline.py` ~L243-257):
   - `if not stopped() and results:`
   - `if lexis_session is None:` → log `[LEXIS SKIPPED: no active session / not connected]` ERROR.
   - else `ready = getattr(lexis_session, "is_ready", None)`; `is_ready = ready() if callable(ready) else bool(lexis_session)`. Note `FixedPortCDPBrowserSession`/`CDPBrowserSession` has no `is_ready` method → `callable(None)` False → `is_ready = bool(session)` (truthy) → proceeds.
   - `if not is_ready:` → `[LEXIS SKIPPED: session not ready]` ERROR.
   - else calls `run_lexis_dup_stage(lexis_session, results, on_log=log, is_stopped=stopped)` (note: `results` is the full post-audit list, not filtered to INCLUDED).
   - Any exception → `[LEXIS SKIPPED: {type}: {exc}]` ERROR.
6. `run_lexis_dup_stage` (`lexis_dup_check.py` ~L233-258) iterates `candidates` (= `results`), calls `check_duplicate(session, audit, log=log)` per row, writes `audit["lexis_outcome"/"lexis_citation"/"lexis_reason"/"lexis_five_field"/"lexis_osi_method"]` (mutating the in-memory result dict). Sleeps `SEARCH_DELAY_S=2.0` between rows. Does NOT move files or rename based on Lexis outcome — Stage [3] only annotates.
7. Stage [4/5] cleans INCLUDED PDFs only (appendix removal + sticky notes). Stage [5/5] folder verification.
8. File output: INCLUDED/EXCLUDED/NEEDS_REVIEW folders under `{collected}_PROCESSED`; Lexis outcomes are recorded in the in-memory result rows emitted via `on_item`, not as file moves in Stage 3.

## 2. Real Filter & Search Execution

- `apply_lexis_filters(page)` (`lexis_browser.py` ~L321-343): asserts `LEXIS_FILTER_STARTIN_TEXT` in label inner_text; checks KY checkbox `input#jurisdiction-select-jur\\:1\\:40` and asserts `text=Narrow by: Kentucky` chip; checks `#remember-my-filters-checkbox`.
- `lexis_search(page, query)` (`lexis_browser.py` ~L345-373): clicks `#searchTerms`, Ctrl+A, Backspace, `press_sequentially(query, delay=30)`, Escape, sleep 0.3, Enter; waits up to 20s for `Briefs, Pleadings and Motions\s*\((\d+)\)` header or "no results"/"0 results".
- In `check_duplicate`: filters re-applied only if `page.locator("text=Narrow by: Kentucky").count() == 0` (plus try/except fallback re-apply).
- Query: `_strip_mr(docket)` — strips `-MR` and quotes. No party-name fallback (build_party_query returns None; search_party returns no_duplicate). Docket-only search.
- `#searchTerms` reused on results page for PDFs 2..N via `lexis_search` (re-types into same input).

## 3. Candidate Open, 5-Field Check & OSI

- Iterates `for ri in range(count)` (`lexis_dup_check.py` ~L158-215), selector `a#title_sr{ri}`.
- Skips rows where selector count==0; reads inner_text; clicks title link; `wait_for_timeout(7000)`; reads `body.inner_text()`.
- `_parse_doc_view(body)` regexes:
  - court: present iff "COURT OF APPEALS OF KENTUCKY" in body.
  - docket: regex `(?:NO\.?|Case No\.?|CONSOLIDATED CASE NOS\.?)\s*[:]*\s*([0-9]{4}-CA-[0-9]+(?:-MR)?...)` (greedy-ish, allows "and"/"," consolidated lists). Empty if no match.
  - parties: `([A-Z][A-Z .,'&-]+?)\s+v\.?\s+([A-Z][A-Z .,'&-]+?)(?=\n)` — requires uppercase party names and a newline after respondent; empty if no match or mixed case.
  - title: `Title\s*\n\s*(.+?)(?:\n|$)` — first line after "Title"; empty if no match.
  - date: first `Month D, YYYY` match anywhere in body.
  - cite: `XXXX KY APP. CT. BRIEFS LEXIS NNNN`.
- OSI: `LEXIS_OSI_ANCHOR = 'a[data-name="OriginalSourceImage"]'` is queried (`count`, `get_attribute("href")`) but NEVER clicked. `osi_method = "document-view-text-only"` (Method B).
- Consolidated detection: `consolidated=True` if lexis docket contains "," or " and ", OR if lexis docket != docket but docket in lexis docket.
- `_five_field_match(local, lexis)` (`lexis_dup_check.py` ~L90-117):
  - court: `bool(local_court and lexis["court"] and (_norm(local_court) in _norm(lexis["court"]) or _norm(lexis["court"]) == _norm(local_court)))` — note operator precedence: `and` binds tighter than `or`, so effectively `(local_court and lexis_court and (local in lexis)) or (lexis_court == local_court)`. If lexis court is None, `_norm(None)` → "" and equality may be True when local_court empty → silent pass risk.
  - docket: `bool(local_docket and lexis_docket_base and local_docket.lower() in lexis_docket_base.lower())`.
  - parties: substring either direction if both present; else False.
  - title: substring either direction OR any token (len>3) in lexis title.
  - date: exact normalized equality.
- `all_yes = all(ff.values())`. Candidate selection: `if best is None or all_yes: best = candidate`; breaks loop on all_yes. So first all-yes wins; otherwise last row's candidate overwrites? Actually best updated whenever all_yes True (breaks) or best is None only — so if no all-yes, best stays first candidate. Wait: condition `if best is None or all_yes` → after first candidate best set; subsequent non-all_yes candidates don't replace best. Correct: best = first candidate unless an all-yes appears (then break).

## 4. Classification & Rename (as implemented)

Outcomes returned by `check_duplicate`:
- `NEEDS_REVIEW` (reason "Scanned/low-text PDF — needs OCR/manual review") when `audit["scanned_illegible"]` or `audit["low_text"]` truthy. Note: audit dict uses `scanned_illegible` (from pipeline audit); `low_text` key may not exist → falsy. OK.
- `NEEDS_REVIEW` "Lexis not ready: ..." if `ensure_lexis_ready` raises.
- `NEEDS_REVIEW` "No docket extracted" if no docket.
- `NEEDS_REVIEW` "Lexis search error: ..." on search exception.
- `INCLUDED` "No duplicate found on Lexis (0 results)" when count==0.
- `NEEDS_REVIEW` "No openable result rows" if best is None.
- `EXCLUDE_CONSOLIDATED` "Consolidated appeal duplicate" when `best["consolidated"] and not best["all_yes"]`.
- `DUP_LA` "Duplicate found on Lexis: {cite}" when `best["all_yes"] and cite`.
- `NEEDS_REVIEW` "Partial/missing 5-field match — manual review" otherwise.
- Note: `DUP_LA` requires cite truthy; if all_yes but no cite → falls to NEEDS_REVIEW.

Rename/folder impact: Stage [3] does NOT move/rename files. The Lexis outcome is stored on the result row (`lexis_outcome`, etc.) but `_DECISION_TO_CATEGORY` mapping and folder moves happen in Stage [2] before Lexis runs. So `DUP_LA`/`EXCLUDE_CONSOLIDATED` outcomes do not automatically move files into EXCLUDED. (GAP: see §6.)

## 5. Logging & Checkpoint

- Logs via `lg = log or (lambda m, lvl="INFO": None)` → pipeline's `log` (writes to Developer Scan Log and file logger).
- Messages: "filter apply failed: ...", "open row {ri} failed: ...", "Stop requested - aborting Lexis duplicate check.", plus pipeline-level "[3/5] Running Lexis duplicate check...", "[3/5] Lexis duplicate check complete.", skip messages.
- No per-row outcome log in `check_duplicate` itself (outcomes only stored on audit dict). `run_lexis_dup_stage` does not log per-PDF result.
- Checkpoint: none explicit — outcomes held in-memory in `results` list and emitted via `on_item` after Stage [2] (not re-emitted after Lexis). Stage [4] re-emits `on_item` for all results after cleaning. So Lexis outcome changes after Stage [2] item_processed emission are only visible in the final report.

## 6. Gaps vs. Spec

1. Stage [3] annotates but does not move/rename: `DUP_LA`/`EXCLUDE_CONSOLIDATED` outcomes are stored on result rows but files already placed in INCLUDED/NEEDS_REVIEW in Stage [2] are not moved to EXCLUDED. Spec Stage 3 implies classification should affect output. (`pipeline.py` ~L243-257; `lexis_dup_check.py` ~L245-252).
2. `run_lexis_dup_stage` iterates ALL results (including EXCLUDED/NEEDS_REVIEW from Stage 2), running Lexis searches on non-INCLUDED PDFs. Likely should filter to INCLUDED only. (`lexis_dup_check.py` ~L237).
3. `is_ready` attribute absent on session → `bool(session)` always truthy; a stale/closed browser may not be detected. (`pipeline.py` ~L248-249).
4. `_five_field_match` court equality branch: `_norm(lexis.get("court")) == _norm(local_court)` can be True when both empty → silent pass. (`lexis_dup_check.py` ~L100).
5. `_parse_doc_view` parties regex requires uppercase; mixed-case party names yield empty → parties field fails (may be intended strict). (`lexis_dup_check.py` ~L75).
6. `low_text` key checked but audit uses `scanned_illegible`; if a row has low_text without scanned_illegible it still triggers NEEDS_REVIEW — OK but key name mismatch with audit. (`lexis_dup_check.py` ~L124).
7. `ProcessorWorker` constructs session with default profile (no `profile_dir`), while `LexisConnectWorker` uses `lexis_profile_dir()`. Port reuse check `_is_chrome_on_port` may attach to a different profile. (`worker.py` ~L912-916).
8. No per-row logging of Lexis outcome; outcomes only in final report. (`lexis_dup_check.py` run_lexis_dup_stage).
9. `_parse_doc_view` docket regex allows consolidated lists; `consolidated` detection uses comma/" and " in docket string — but regex group already captures them. OK but note `best["consolidated"] and not best["all_yes"]` means an all-yes consolidated match is treated as DUP_LA, not consolidated. (`lexis_dup_check.py` ~L223-229).
10. `ensure_lexis_ready` READY_WAIT_S=30s; but `wait_for_lexis_ready` (used by connect flow) waits indefinitely. Inconsistent timeouts. (`lexis_dup_check.py` ~L34, ~L45-61).

## Summary of skipped paths

- Lexis skipped entirely if `lexis_session is None` or `is_ready` falsy (but is_ready is effectively always truthy for this session class).
- Per-PDF: low-text/scanned → NEEDS_REVIEW without search; no docket → NEEDS_REVIEW; search error → NEEDS_REVIEW; 0 results → INCLUDED; no openable rows → NEEDS_REVIEW.
- `DUP_LA` requires all 5 fields YES AND cite present; otherwise NEEDS_REVIEW.
- `EXCLUDE_CONSOLIDATED` requires consolidated flag AND not all-yes.
- Lexis outcomes do not move files; they only annotate result rows.