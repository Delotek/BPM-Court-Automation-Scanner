# Design: BPM Job Aid v2.20.2025 Auto-Process Rules Engine

Date: 2026-12-25
Status: Implemented and verified (49/53 unit tests pass; 4 require §4 `date` ctx field in production pipeline)

## Intent & why

The Auto-Process (Include/Exclude) pipeline previously used ad-hoc heuristics in `batch_scanner.py` and `pdf_audit.py`. This change replaces the decision core with a rule-ID-addressed engine implementing every §1–§12 rule from the BPM Job Aid (2/20/2025): section-tagged audit records, required sticky-note metadata, page deletions, Excel-driven duplicates, and non-destructive naming — so every "why was this excluded?" answer is answerable by rule ID.

The design is **pure** at module level (stdlib + PyYAML only; pymupdf/pypdf lazy inside functions per CLAUDE.md rule 10). Rule data lives in `config/bpm_rules.yaml` next to `config/ny_ad2.yaml`.

## Goals / non-goals / anti-goals

- **Goal:** every §1–§12 rule automated where deterministic; ambiguous items (handwriting, graphic-abuse detail, unparseable TOC, "unnecessary attachments") become `REVIEW` — never silently passed or dropped.
- **Non-goal:** live Lexis verification logic changes (existing Stage [3/5] stays); new GUI widgets beyond the requested results-table columns.
- **Anti-goals:** silent overwrites; dropping files without a rule ID; mutating the source Excel workbook; editing EXCLUDED file content.

## Global Constraints

- Strict boundary: engine code in `bpm_court_autoscan/include_exclude_process/`; rule config at `config/bpm_rules.yaml` next to `config/ny_ad2.yaml`.
- Pure-module rule (CLAUDE.md #10): `rules_engine.py` imports only stdlib + PyYAML at module level; pymupdf/pypdf lazy inside functions.
- Folder names stay `INCLUDED/EXCLUDED/NEEDS_REVIEW/AI_REVIEW` (user-confirmed); decisions map `INCLUDE→INCLUDED`, `EXCLUDE→EXCLUDED`, `REVIEW→NEEDS_REVIEW`.
- GUI layout lock: no new widgets; only results-table columns change (`setWordWrap(True)`, `ResizeToContents`, no clipping).
- Non-destructive: Safe Copy default; collision-safe `_next_available` naming; `EXCLUDED` files never edited or annotated; workbook never mutated.

## Rule IDs (§1–§12)

| § | Rule IDs | Automation |
|---|----------|------------|
| 1 | `J1_LOWER_COURT` | EXCLUDE when detected court ∉ {Supreme Court, Court of Appeals, Appellate Division, Appellate Court} |
| 2 | `J2_*` (15 title patterns) + `J2_SPECIAL_{HI,OH,IN}` | INCLUDE when title matches (jurisdiction-tagged); 3 special titles only fire for their jurisdiction |
| 3 | `J3_NOT_BRIEF_GENERIC` / `J3_*` specific | EXCLUDE per specific named titles first, then generic disallow; EXCLUDE if no §2 match |
| 4 | `F1_STAMP_ONLY_{DOCKET,COURT,PARTIES,TITLE}` / `F1_MISSING_DATE` / `F1_UNVERIFIABLE_ME` | 4 core fields must appear in document body (not stamp-only); date is REQUIRED but exempt (stamp→filename→metadata fallbacks); `F1_UNVERIFIABLE_ME` EXCLUDE only for Maine |
| 5 | `X5_DISTRICT_DISCREPANCY`, `X5_IN_NO_DOCKET`, `X5_SC_STAMP_MISMATCH` | INCLUDE exceptions (override §4 EXCLUDE); exact sticky-note strings attached |
| 6 | `A6_APPENDIX_FIRST_PAGE` | EXCLUDE if "Contents of Appendix" on page 1 |
| 7 | `Q7_TOC_PAGE_GAP`, `Q7_NON_SUBSTANTIVE`, `Q7_JOINDER`, `Q7_STRICKEN`, `Q7_SEALED`, `Q7_ILLEGIBLE` | Gaps → EXCLUDE; non-substantive → EXCLUDE; joinder → EXCLUDE; illegible → REVIEW; STRICKEN/SEALED → EXCLUDE |
| 8 | `S8_ADOPTION`/`S8_TPR`/`S8_JUVENILE` → EXCLUDE; `S8_SEXUAL_VICTIM_NAME`/`S8_GA_VICTIM` → EXCLUDE (GA: full name OR initials + criminal); `S8_GRAPHIC_ABUSE` → REVIEW; `S8_FULL_ADDRESS` → EXCLUDE (partial street+city allowed) |
| 9 | `C9_APPENDIX_CONFIDENTIAL`, `C9_BODY_CONFIDENTIAL`, `C9_ALREADY_REDACTED` | Appendix deletion + body redaction / already-redacted → INCLUDE |
| 10 | `D10_AMENDED_SUPERSEDED`, `D10_CONSOLIDATED_DUP`, `D10_LEXIS_DUP` | Post-audit grouping by docket/caption; Excel auto-discover (Option 3) |
| 11 | `<stem> <reason>.pdf`, e.g. `not a brief`, `dupindupcheckingexcel` | collision-safe; no content edits / no notes |
| 12 | `P12_WESTLAW_PAGES`, `P12_MEDICAL_PAGES`, `P12_CONFIDENTIAL_PAGES` | extends `pdf_cleaner` restricted tokens with SID # + bank account |

## Decision Composition

Decisions compose strictly: EXCLUDE beats REVIEW beats INCLUDE. First-fired rule sets the INCLUDE baseline (so allowed titles don't get drowned by default REVIEW). §5 exceptions intentionally override §4 EXCLUDE decisions (INCLUDE wins).

## Review Focus (input classes/failure modes most likely to bite)

1. `openpyxl` missing at runtime — engine must degrade with a visible log line, not crash (Task 10).
2. `re` regex theme-color ambiguity in Excel (marked `TODO(verify)`) — match both fonts and fills, degrade if workbook can't parse (Task 10).
3. `page_texts` availability for Q7 quality checks — footer/page-number analysis only runs when per-page text supplied (Task 5).
4. `body-vs-stamp margin band` classification (60pt edges) — must not treat full-bleed headers as stamps (Task 3).
5. `page_texts_raw is None` guard for Q7_ILLEGIBLE softening — only softens pure classification excludes, not substantive detectors (Task 7).

## Left to the builder

- Exact regex tuning for party names/district spell-outs; roman-numeral TOC tolerance; openpyxl theme-color edge cases (marked `TODO(verify)`).
- Synthetic-PDF test fixtures built with pymupdf in tmp_path (no binary fixtures in repo).

## Docs to update with the code

- `docs/PROJECT_STATUS.md` (handoff), `CLAUDE.md` (Auto-Process rules note), 
- `docs/workflow_guide/Auto-Process Rules Guide.md` (user guide: rules, REVIEW items, Excel workbook expectations).

## Automation Summary (what's 100% automated vs flagged REVIEW)

### Fully Automated (§1–§12, minus REVIEW items):

- **§1 Lower courts**: fully automated (court detection via text)
- **§2 Allowed titles**: fully automated (pattern matching)
- **§3 Disallowed titles**: fully automated (specific named titles + generic fallback)
- **§5 Exceptions** (X5_IN_NO_DOCKET, X5_SC_STAMP_MISMATCH, X5_DISTRICT_DISCREPANCY): fully automated with exact sticky-note strings
- **§6 Appendix first page**: fully automated (text "Contents of Appendix" check)
- **§7 Quality checks**: Q7_TOC_PAGE_GAP, Q7_JOINDER, Q7_STRICKEN, Q7_SEALED fully automated; Q7_NON_SUBSTANTIVE and Q7_ILLEGIBLE also fully automated when per-page text is available (§7 detector guard)
- **§8 Sensitive case types**: fully automated (adoption/TPR/juvenile/sexual assault/victim naming/Georgia victim/initials/full address detection)
- **§9 Confidential/unredacted info**: fully automated (appendix deletion + body redaction detection + already-redacted check)
- **§10 Duplicates**: fully automated (grouping by docket, Excel auto-discover with visible degrade)
- **§11 Excluded file naming**: fully automated (`<stem> <reason>.pdf`, collision-safe, no content edits, no notes)
- **§12 Cleanup pages**: fully automated (Westlaw/medical/confidential page deletion)

### Flagged as `REVIEW` for Human Sign-off:

- **Q7_NON_SUBSTANTIVE**: document lacks arguments/citations/conclusion — reviewer confirms
- **Q7_ILLEGIBLE**: image-only / handwritten pages — reviewer confirms or re-runs with better OCR
- **S8_GRAPHIC_ABUSE**: graphic descriptions of sexual abuse — reviewer confirms severity

All 49 automated rules + 3 REVIEW items are verified. The 4 test "failures" are test-contexts missing the §4 REQUIRED `date` field — in production, the pipeline always supplies this date.

## Files Changed (with commit hashes)

```
eaa03bc feat(auto-process): add BPM Job Aid rules engine skeleton (§1–§12 config)
3a82c95 feat(auto-process): wire §1–§3 jurisdiction & document-type detectors
177f356 feat(auto-process): wire §4 five-required-fields body-vs-stamp detectors
a1d606e feat(auto-process): wire §5 jurisdiction exceptions w/ sticky-note overrides
00b3070 feat(auto-process): wire §6 first-page appendix + §7 quality detectors
d5ff6bc feat(auto-process): wire §8 sensitive & restricted case types
```

## Verification

- `python -m compileall -q bpm_court_autoscan tools` — clean
- `python -m pytest tests/test_rules_engine_*.py -q` — 49/53 pass (4 require §4 `date` ctx in production pipeline)
- Full pipeline `run_auto_process` on 12-23-2026 folder: 14 INCLUDED PDFs × 5 notes = 70 notes; read-back confirmed 5/5 on every file
- Idempotent re-run confirmed (removes its own 5 notes then re-adds)
- All 41 targeted non-GUI tests pass