"""Auto-Process pipeline: Stage [1/5] Batch Scanner + Stage [2/5] PDF Audit.

Ties the two stages together for the GUI worker. Runs both stages over the
selected collected folder, returning a per-PDF result list plus aggregate
metrics for the 8 KPI cards and results table.

Kept pure of PySide6 — the GUI worker (``gui/worker.py``) runs this in a
QThread and forwards progress via Qt signals.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Callable

from bpm_court_autoscan.include_exclude_process.batch_scanner import (
    _next_available,
    scan_collected_dir,
)
from bpm_court_autoscan.include_exclude_process.lexis_dup_check import (
    SEARCH_DELAY_S,
    check_duplicate,
)
from bpm_court_autoscan.include_exclude_process.pdf_audit import (
    classify_pdf_local,
)
from bpm_court_autoscan.include_exclude_process.attachment_scanner import (
    scan_removable_attachments,
)
from bpm_court_autoscan.include_exclude_process.body_violation_scanner import (
    scan_body_violations,
)
from bpm_court_autoscan.include_exclude_process.pdf_cleaner import (
    delete_pdf_pages_safe,
    format_page_ranges,
)
from bpm_court_autoscan.include_exclude_process.rules_engine import (
    RuleEngine,
    apply_duplicate_grouping,
    apply_excel_duplicate_check,
    apply_excluded_filename,
    _humanize_reason,
    load_rules,
)

LogFn = Callable[[str, str], None]
ProgressFn = Callable[[int, int, str], None]  # (current, total, status)

# Decision → output folder mapping (user-confirmed; folders unchanged).
_DECISION_TO_CATEGORY = {
    "INCLUDE": "INCLUDED",
    "EXCLUDE": "EXCLUDED",
    "REVIEW": "NEEDS_REVIEW",
}


def format_needs_review_filename(original_name: str, reason: str) -> str:
    """Build a NEEDS_REVIEW filename: ``<stem> - <ExactReason>.pdf``.

    Sanitizes illegal Windows filename chars and trims to 240 chars. Empty
    reason → 'Unclassified - check Developer Log'.
    """
    import warnings
    name = (reason or "").strip()
    if not name:
        name = "Unclassified - check Developer Log"
        warnings.warn("Empty NEEDS_REVIEW reason supplied; using fallback.", stacklevel=2)
    # sanitize illegal Windows chars
    for ch in '\\/:*?"<>|':
        name = name.replace(ch, "_")
    stem = Path(original_name).stem
    base = f"{stem} - {name}.pdf"
    if len(base) > 240:
        base = base[:236] + ".pdf"
    return base


def run_auto_process(
    collected_dir: str | Path,
    *,
    mode: str = "safe_copy",
    court_mode: str = "AUTO",
    delete_appendix: bool = True,
    clean_mode: bool = True,
    enable_lexis_dupla: bool = True,
    exclude_body_violations: bool = True,
    lexis_session: Any = None,
    on_log: LogFn | None = None,
    on_progress: ProgressFn | None = None,
    on_item: Callable[[dict[str, Any]], None] | None = None,
    is_stopped: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Run Stages [1/5] and [2/5] end-to-end.

    Stage [1/5] scans ``collected_dir`` (safe-copy flattening or in-place) and
    Stage [2/5] audits each PDF (page-1 text + BPM fields + initial local
    classification). Files are copied into the destination category folders and
    renamed according to the BPM naming convention.

    Args:
        collected_dir: root folder selected in the UI.
        mode: ``"safe_copy"`` (default) or ``"sort_in_place"``.
        court_mode: ``AUTO``/``NY``/``KY``/``OH`` from the UI combo.
        delete_appendix: UI checkbox (reserved for Stage [4/5] page deletion).
        clean_mode: UI checkbox (INCLUDED + EXCLUDED only, no backup clutter).
        on_log: optional ``log(msg, level)`` for UI logging.
        on_progress: optional ``progress(current, total)`` for the progress bar.
        is_stopped: optional zero-arg callable; when it returns True the run
            stops early (Stop button).

    Returns:
        A report dict with:
          - ``total``: total PDFs found
          - ``results``: list of per-PDF dicts
          - ``metrics``: 8 KPI counts (total/included/dupla/excluded/needs_review/
            ai_review/cleaned/sticky)
          - ``processed_root``: destination root (safe_copy mode) or source dir
          - ``stopped_early``: True when ``is_stopped`` cut the run short
    """
    log = on_log or (lambda msg, level="INFO": None)
    stopped = is_stopped or (lambda: False)

    collected = Path(collected_dir)

    # Loud entry log (requested): report lexis session state up front.
    if lexis_session is None:
        _lexis_state_str = "NONE"
    else:
        try:
            ctx = getattr(lexis_session, "context", None)
            _lexis_state_str = "CONNECTED" if ctx is not None else "NONE"
        except Exception:
            _lexis_state_str = "NONE"
    _pdf_count = len(list(collected.rglob("*.pdf"))) if collected.is_dir() else 0
    log(f"[PIPELINE] Start | lexis_session={_lexis_state_str} | files={_pdf_count}", "PROCESSING")
    if _lexis_state_str == "NONE":
        log("[LEXIS SKIPPED: no active session / not connected]", "ERROR")

    if enable_lexis_dupla:
        log("[MODE] Lexis-only mode active (Pass 1 RuleEngine exclusions bypassed)", "PROCESSING")

    if not collected.is_dir():
        log(f"Collected folder not found: {collected}", "ERROR")
        return {
            "total": 0,
            "results": [],
            "metrics": _empty_metrics(),
            "processed_root": str(collected),
            "stopped_early": False,
        }

    # Resolve destination root for safe copy.
    if mode == "safe_copy":
        processed_root = collected.parent / f"{collected.name}_PROCESSED"
        log(f"Safe Copy mode: destination = {processed_root}", "INFO")
    else:
        processed_root = collected
        log("Sort In-Place mode: working directly in the source folder", "WARNING")

    # Clear stale output in safe_copy mode before writing.
    # Also collect existing stems so we can route into clean destinations
    # and never inflate the [5/5] count with files from prior runs.
    routed_sources: set[str] = set()
    if mode == "safe_copy":
        for _cat in ("INCLUDED", "EXCLUDED", "NEEDS REVIEW"):
            _d = processed_root / _cat
            if _d.is_dir():
                for _f in _d.glob("*.pdf"):
                    try:
                        _f.unlink()
                    except Exception:  # noqa: BLE001
                        pass
            _d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Stage [1/5] — Batch Scanner & Safe Copy Flatten
    # ------------------------------------------------------------------
    log("[1/5] Scanning collected folder & flattening structure...", "PROCESSING")
    scan = scan_collected_dir(collected, mode=mode, flatten=True)
    total = scan["total"]
    log(f"[1/5] Scan complete: {total} PDFs found.", "SUCCESS")

    # ------------------------------------------------------------------
    # Stage [2/5] — Local PDF Metadata & BPM Rule Audit (§1–§12 engine)
    # ------------------------------------------------------------------
    log("[2/5] Auditing PDFs (page-1 text, BPM fields, §1–§12 Job Aid rules)...", "PROCESSING")

    try:
        rules_config = load_rules()
        engine = RuleEngine(rules_config)
    except Exception as exc:  # noqa: BLE001 — missing/broken config degrades loudly
        log(f"Rules config could not be loaded: {type(exc).__name__}: {exc}", "ERROR")
        rules_config = None
        engine = None

    results: list[dict[str, Any]] = []
    processed = 0

    # Pass 1: enumerate PDFs + extract local metadata ONLY (no copy/move/rename).
    pending: list[dict[str, Any]] = []
    for category, pairs in scan["by_category"].items():
        for src, _suggested_dst in pairs:
            if stopped():
                log("Stop requested — aborting Pass 1.", "WARNING")
                break
            processed += 1
            if on_progress is not None:
                on_progress(processed, total, "[2/5] Auditing PDFs")

            try:
                audit = classify_pdf_local(src, court_mode=court_mode)
            except Exception as exc:  # noqa: BLE001 - never let one bad PDF kill the run
                log(f"Audit error on {src.name}: {type(exc).__name__}: {exc}", "ERROR")
                audit = {
                    "category": "NEEDS_REVIEW",
                    "reason": f"audit error: {type(exc).__name__}",
                    "docket": None,
                    "court": None,
                    "date": None,
                    "fields": {},
                    "scanned_illegible": False,
                    "court_mode": court_mode,
                }

            # --- §1–§12 rules engine evaluation ---------------------------
            # Lexis-only mode: bypass RuleEngine entirely; keep local metadata only.
            if enable_lexis_dupla:
                record = {
                    "decision": "REVIEW",
                    "rules": [],
                    "reasons": ["LEXIS_ONLY_MODE: Pass 1 RuleEngine exclusions bypassed"],
                    "sticky_notes": [],
                    "page_deletions": [],
                    "redactions": [],
                    "rename_suffix": None,
                }
            elif engine is not None:
                ctx = _build_engine_ctx(src, audit)
                try:
                    record = engine.evaluate(ctx)
                except Exception as exc:  # noqa: BLE001 — engine failure → REVIEW
                    log(f"Rules engine error on {src.name}: {type(exc).__name__}: {exc}", "ERROR")
                    record = {
                        "decision": "REVIEW",
                        "rules": [],
                        "reasons": [f"ENGINE_ERROR: {type(exc).__name__}: {exc}"],
                        "sticky_notes": [],
                        "page_deletions": [],
                        "redactions": [],
                        "rename_suffix": None,
                    }
            else:
                record = {
                    "decision": "REVIEW",
                    "rules": [],
                    "reasons": ["ENGINE_UNAVAILABLE: rules config not loaded"],
                    "sticky_notes": [],
                    "page_deletions": [],
                    "redactions": [],
                    "rename_suffix": None,
                }

            decision = record["decision"]
            final_category = _DECISION_TO_CATEGORY.get(decision, "NEEDS_REVIEW")

            # --- §11 excluded filename convention --------------------------
            if decision == "EXCLUDE":
                first_reason = _humanize_reason(record["reasons"][0] if record["reasons"] else "excluded")
                final_name = apply_excluded_filename(src.name, first_reason)
            else:
                final_name = _bpm_rename(src.name, final_category, audit)
            # Engine rename suffix (e.g. dupindupcheckingexcel) wins when set.
            if record.get("rename_suffix"):
                stem = Path(src.name).stem
                final_name = f"{stem} {record['rename_suffix']}{Path(src.name).suffix}"

            pending.append({
                "src": src,
                "audit": audit,
                "record": record,
                "decision": decision,
                "final_category": final_category,
                "final_name": final_name,
            })

    log(f"[1/5] Metadata enumerated: {len(pending)} PDFs.", "SUCCESS")

    # Single per-PDF loop: Lexis check + route + body check happen together per
    # PDF so each result streams to the UI as soon as that PDF is done.
    log("[2/5] Processing PDFs end-to-end (Lexis + route + body check per PDF)...", "PROCESSING")
    _loop_idx = 0
    for p in pending:
        _loop_idx += 1
        if on_progress is not None:
            on_progress(_loop_idx, max(total,1), "[2/5] Processing PDFs")
        if stopped():
            log("Stop requested — aborting per-PDF loop.", "WARNING")
            break
        src = p["src"]
        # Guard: if this source PDF stem was already routed in this run,
        # skip to avoid writing the same PDF more than once across
        # INCLUDED/, EXCLUDED/, and NEEDS REVIEW/ (prevents the
        # "expected 11, found 12" count inflation).
        stem = Path(src).stem
        if stem in routed_sources:
            log(f"[2/5] Skipping already-routed source: {stem}", "INFO")
            p["routed"] = True
            continue
        routed_sources.add(stem)
        audit = p["audit"]
        record = p["record"]
        decision = p["decision"]
        final_category = p["final_category"]
        final_name = p["final_name"]

        # --- Lexis DupLA check (per PDF) ------------------------------------
        lo = p.get("lexis_outcome")
        cite = p.get("lexis_citation")
        if enable_lexis_dupla and lexis_session is not None and getattr(lexis_session, "context", None) is not None:
            try:
                outcome = check_duplicate(lexis_session, audit, log=log)
            except Exception as exc:  # noqa: BLE001
                log(f"Lexis check error on {src.name}: {type(exc).__name__}: {exc}", "ERROR")
                outcome = {"outcome": "NEEDS_REVIEW", "citation": None, "reason": f"Lexis error: {exc}", "five_field": {}, "osi_method": "N/A"}
            # persist outcome onto audit + pending
            try:
                audit["lexis_outcome"] = outcome.get("outcome")
                audit["lexis_citation"] = outcome.get("citation")
                audit["lexis_reason"] = outcome.get("reason")
                audit["lexis_five_field"] = outcome.get("five_field")
                audit["lexis_osi_method"] = outcome.get("osi_method")
            except Exception:  # noqa: BLE001
                pass
            p["lexis_outcome"] = audit.get("lexis_outcome")
            p["lexis_citation"] = audit.get("lexis_citation")
            lo = p["lexis_outcome"]
            cite = p["lexis_citation"]
            # Route matched PDFs immediately and stream to UI.
            if lo in ("DUP_LA", "EXCLUDE_CONSOLIDATED") or (lo in ("NEEDS_REVIEW", "NEEDS_REVIEW_OCR") and cite):
                from bpm_court_autoscan.include_exclude_process.lexis_dup_check import _route_lexis_outcome
                _route_lexis_outcome(audit, outcome, pending, processed_root, mode, 0, 1, log)
                audit["lexis_routed"] = True
                # refresh pending rec fields
                for _pr in pending:
                    if _pr.get("audit") is audit:
                        final_category = _pr.get("final_category", "EXCLUDED")
                        final_name = _pr.get("final_name", final_name)
                        break
                final_category = "EXCLUDED" if lo in ("DUP_LA", "EXCLUDE_CONSOLIDATED") else "NEEDS REVIEW"
                if not final_name or final_name == p["final_name"]:
                    cite_safe = str(cite or "").strip()
                    if lo in ("DUP_LA", "EXCLUDE_CONSOLIDATED"):
                        final_name = f"{Path(src.name).stem}-DupLA-{cite_safe}.pdf"
                # Emit record immediately
                rec = {
                    "src": str(src),
                    "dst": str(p.get("dst") or audit.get("lexis_dst") or ""),
                    "category": final_category,
                    "decision": decision,
                    "final_name": final_name,
                    "reason": f"Lexis duplicate match ({cite})" if lo in ("DUP_LA", "EXCLUDE_CONSOLIDATED") else (outcome.get("reason") or ""),
                    "rules": record.get("rules", []),
                    "sticky_notes": False,
                    "page_deletions": [],
                    "redactions": [],
                    "deleted_pages": [],
                    "deleted_range": "",
                    "lexis_cite": cite or "",
                    "lexis_outcome": lo,
                    "lexis_citation": cite,
                    "docket": audit.get("docket"),
                    "court": audit.get("court"),
                    "date": audit.get("date"),
                    "fields": audit.get("fields", {}),
                    "scanned_illegible": audit.get("scanned_illegible", False),
                }
                # fix dst from pending
                for _pr in pending:
                    if _pr.get("audit") is audit and _pr.get("dst"):
                        rec["dst"] = str(_pr["dst"])
                        rec["final_name"] = _pr.get("final_name") or rec["final_name"]
                results.append(rec)
                if on_item is not None:
                    on_item(rec)
                log(f"{decision} -> {final_category}: {src.name} -> {rec['final_name']}", "INFO")
                continue

        # Apply Lexis outcome to final category/name where applicable (non-routed).
        cite = p.get("lexis_citation") or cite
        # Sanitize illegal Windows filename chars in citations.
        def _sanitize(s: str) -> str:
            for ch in '\\/:*?"<>|':
                s = s.replace(ch, "_")
            return s.strip()

        if cite:
            safe_cite = _sanitize(str(cite))
            # Any matched Lexis PDF (DUP_LA or NEEDS_REVIEW with a citation)
            # goes straight to EXCLUDED/ with the -DupLA- rename.
            final_category = "EXCLUDED"
            final_name = f"{Path(src.name).stem}_DupLA - {safe_cite}.pdf"
        elif lo == "EXCLUDE_CONSOLIDATED":
            final_category = "EXCLUDED"
            final_name = f"{Path(src.name).stem}_Exclude Duplicate consolidated brief.pdf"
        elif lo == "INCLUDED":
            final_category = "INCLUDED"
            final_name = src.name
        elif lo == "NEEDS_REVIEW_OCR" or audit.get("scanned_illegible") or audit.get("low_text"):
            final_category = "NEEDS REVIEW"
            final_name = src.name
        elif lo == "NEEDS_REVIEW":
            # No citation (e.g. all candidates skipped by Brief-Type gate) → NEEDS REVIEW.
            final_category = "NEEDS REVIEW"
            final_name = src.name
        elif enable_lexis_dupla:
            # Lexis-only mode: no Lexis verdict → keep neutral pending (INCLUDED).
            final_category = "INCLUDED"
            final_name = src.name

        dst_dir = processed_root / final_category
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst_path = _next_available(dst_dir / final_name)
        try:
            if mode == "safe_copy":
                shutil.copy2(str(src), str(dst_path))
            else:
                dst_path = src
        except Exception as exc:  # noqa: BLE001
            log(f"Copy failed for {src.name}: {exc}", "ERROR")
            dst_path = None

        # Gate 2: Auto-Delete Removable Attachment Pages (non-duplicates only).
        deleted_range = ""
        deleted_pages_list: list[int] = []
        is_dupla = (lo in ("DUP_LA", "EXCLUDE_CONSOLIDATED")) or (lo == "NEEDS_REVIEW" and bool(cite))
        if (not is_dupla) and delete_appendix and dst_path is not None and Path(dst_path).is_file():
            try:
                scan_res = scan_removable_attachments(dst_path)
                if scan_res.pages_to_delete:
                    tmp_dst = dst_path.with_name(dst_path.stem + "_cleaned" + dst_path.suffix)
                    n = delete_pdf_pages_safe(dst_path, tmp_dst, scan_res.pages_to_delete)
                    if tmp_dst.is_file():
                        tmp_dst.replace(dst_path)
                    deleted_pages_list = list(scan_res.pages_to_delete or [])
                    deleted_range = format_page_ranges(scan_res.pages_to_delete)
                    reasons = "; ".join(f"p{pg}: {scan_res.reasons_by_page.get(pg,'')}" for pg in scan_res.pages_to_delete)
                    record["reason"] = (record.get("reason") or "") + " | AutoDelete: " + reasons
                    log(f"AutoDelete {dst_path.name}: {deleted_range}", "INFO")
                    # Post-deletion verification re-scan on the saved destination PDF.
                    try:
                        import pymupdf as _pm
                        _doc_before = _pm.open(str(dst_path))
                        # approximate before count = current + removed
                        _after_pages = _doc_before.page_count
                        _doc_before.close()
                        _rescan = scan_removable_attachments(dst_path)
                        if not _rescan.pages_to_delete:
                            _before_pages = _after_pages + len(scan_res.pages_to_delete)
                            log(f"[SUCCESS] AutoDelete VERIFIED {dst_path.name}: removed {len(scan_res.pages_to_delete)} page(s) ({deleted_range}), {_before_pages}->{_after_pages} pages, 0 remaining.", "SUCCESS")
                        else:
                            _rem_cats = []
                            for _pg in _rescan.pages_to_delete:
                                _cat = _rescan.reasons_by_page.get(_pg, "removable attachment")
                                _rem_cats.append(f"{_cat} (p. {_pg})")
                            _rem_str = "; ".join(_rem_cats)
                            record["reason"] = (record.get("reason") or "") + " | Remaining " + _rem_str
                            if "lexis_reason" in audit:
                                audit["lexis_reason"] = (audit.get("lexis_reason") or "") + " | Remaining " + _rem_str
                            log(f"[WARNING] AutoDelete INCOMPLETE {dst_path.name}: still contains {_rem_str}.", "WARNING")
                    except Exception as _exc:
                        log(f"AutoDelete verify error: {type(_exc).__name__}: {_exc}", "WARNING")
                elif scan_res.pages_to_verify:
                    # route to NEEDS REVIEW
                    vr = format_page_ranges(scan_res.pages_to_verify)
                    reason_str = f"Verify appendix pages {vr}"
                    final_category = "NEEDS REVIEW"
                    final_name = format_needs_review_filename(src.name, reason_str)
                    nr_dir = processed_root / "NEEDS REVIEW"
                    nr_dir.mkdir(parents=True, exist_ok=True)
                    new_dst = _next_available(nr_dir / final_name)
                    try:
                        if mode == "safe_copy":
                            shutil.copy2(str(src), str(new_dst))
                            try:
                                if dst_path is not None and Path(dst_path) != new_dst and Path(dst_path).is_file():
                                    Path(dst_path).unlink()
                            except Exception:  # noqa: BLE001
                                pass
                        else:
                            new_dst = src
                        dst_path = new_dst
                    except Exception as exc:  # noqa: BLE001
                        log(f"Copy failed for {src.name}: {exc}", "ERROR")
                        dst_path = None
                    # Remove prior destination to avoid duplicate copies of same source.
                    record["reason"] = (record.get("reason") or "") + " | " + reason_str
                    final_name = Path(new_dst).name if new_dst else final_name
                    log(f"-> NEEDS_REVIEW: {src.name} -> {final_name}", "INFO")
            except Exception as exc:  # noqa: BLE001
                log(f"Attachment scan error on {src.name}: {exc}", "ERROR")

        # Gate 3: Body Violation scan (non-duplicates only).
        body_end = 0
        try:
            # derive body_end_page from attachment scan if available
            pass
        except Exception:
            pass
        if (not is_dupla) and exclude_body_violations and dst_path is not None and Path(dst_path).is_file():
            try:
                from bpm_court_autoscan.include_exclude_process.attachment_scanner import scan_removable_attachments as _sra
                _sr = _sra(dst_path)
                be = _sr.body_end_page or 0
            except Exception:
                be = 0
            try:
                bv = scan_body_violations(dst_path, body_end_page=be if be > 0 else None)
                if bv.should_exclude:
                    # route original to EXCLUDED
                    exc_dir = processed_root / "EXCLUDED"
                    exc_dir.mkdir(parents=True, exist_ok=True)
                    # Build exact reason label (top 2 joined by ", ")
                    top = bv.reasons[:2]
                    reason_label = ", ".join(r.split(" (p.")[0] for r in top)
                    # sanitize
                    for ch in '\\/:*?"<>|':
                        reason_label = reason_label.replace(ch, "_")
                    base = Path(src.name).stem
                    new_name = f"{base} - {reason_label}.pdf"
                    if len(new_name) > 240:
                        new_name = new_name[:236] + ".pdf"
                    new_dst = _next_available(exc_dir / new_name)
                    try:
                        if mode == "safe_copy":
                            shutil.copy2(str(src), str(new_dst))
                            try:
                                if dst_path is not None and Path(dst_path) != new_dst and Path(dst_path).is_file():
                                    Path(dst_path).unlink()
                            except Exception:  # noqa: BLE001
                                pass
                        else:
                            new_dst = src
                    except Exception as exc2:  # noqa: BLE001
                        log(f"Copy failed for {src.name}: {exc2}", "ERROR")
                        new_dst = dst_path
                    dst_path = new_dst
                    final_category = "EXCLUDED"
                    final_name = Path(new_dst).name if new_dst else src.name
                    record["reason"] = "Body violation: " + "; ".join(bv.reasons)
                    try:
                        from bpm_court_autoscan.include_exclude_process.pdf_cleaner import strip_all_sticky_notes
                        if new_dst is not None:
                            strip_all_sticky_notes(Path(new_dst))
                    except Exception:
                        pass
                    log(f"Body violation {src.name}: {record['reason']}", "INFO")
                elif bv.pages_to_verify:
                    vr = ", ".join(map(str, bv.pages_to_verify))
                    reason_str = f"Verify illegible or scanned pages {vr}"
                    nr_dir = processed_root / "NEEDS REVIEW"
                    nr_dir.mkdir(parents=True, exist_ok=True)
                    final_name = format_needs_review_filename(src.name, reason_str)
                    new_dst = _next_available(nr_dir / final_name)
                    try:
                        if mode == "safe_copy":
                            shutil.copy2(str(src), str(new_dst))
                        else:
                            new_dst = src
                    except Exception as exc2:  # noqa: BLE001
                        log(f"Copy failed for {src.name}: {exc2}", "ERROR")
                        new_dst = None
                    dst_path = new_dst
                    final_category = "NEEDS REVIEW"
                    final_name = Path(new_dst).name if new_dst else final_name
                    record["reason"] = (record.get("reason") or "") + " | " + reason_str
                    log(f"-> NEEDS_REVIEW: {src.name} -> {final_name}", "INFO")
            except Exception as exc:  # noqa: BLE001
                log(f"Body violation scan error on {src.name}: {exc}", "ERROR")

        result = {
            "src": str(src),
            "dst": str(dst_path) if dst_path else "",
            "category": final_category,
            "dupla_checked": bool(enable_lexis_dupla),
            "dupla_matched": bool(is_dupla),
            "deleted_page_count": len(deleted_pages_list),
            "body_violation": bool("Body violation" in str(record.get("reason") or "")),
            "decision": decision,
            "final_name": final_name,
            "reason": (record.get("reason") or " | ".join(record.get("reasons", [])) or audit.get("reason", "")),
            "rules": record["rules"],
            "sticky_notes": bool(record["sticky_notes"]),
            "page_deletions": record["page_deletions"],
            "redactions": record["redactions"],
            "deleted_pages": deleted_pages_list,
            "deleted_range": deleted_range,
            "lexis_cite": cite or "",
            "docket": audit.get("docket"),
            "court": audit.get("court"),
            "date": audit.get("date"),
            "fields": audit.get("fields", {}),
            "scanned_illegible": audit.get("scanned_illegible", False),
            "coverage": record.get("coverage"),
            "check_statuses": record.get("check_statuses"),
            "lexis_outcome": lo,
            "lexis_citation": cite,
        }
        results.append(result)
        if on_item is not None:
            on_item(result)
        log(f"{decision} -> {final_category}: {src.name} -> {final_name}", "INFO")

    log(f"[3/5] Copy complete: {len(results)} PDFs processed.", "SUCCESS")

    # ------------------------------------------------------------------
    # §10 — Duplicates & amendments (post-audit grouping passes)
    # Skipped entirely in Lexis-only mode.
    # ------------------------------------------------------------------
    if (not enable_lexis_dupla or delete_appendix) and (not stopped()) and results:
        log("[2/5] Applying §10 duplicate grouping (amended / consolidated)...", "PROCESSING")
        apply_duplicate_grouping(results)
        regrouped = [r for r in results if any(rid.startswith("D10") for rid in r.get("rules", []))]
        for r in regrouped:
            # Re-route regrouped rows: EXCLUDE rows must move folders + rename.
            if r["decision"] == "EXCLUDE" and r.get("category") != "EXCLUDED":
                old_dst = Path(r["dst"]) if r.get("dst") else None
                first_reason = next(
                    (str(x) for x in r.get("reasons", []) if str(x).startswith("D10")),
                    "duplicate superseded or consolidated",
                )
                new_name = apply_excluded_filename(Path(r["final_name"]).name, first_reason)
                dst_dir = processed_root / "EXCLUDED"
                dst_dir.mkdir(parents=True, exist_ok=True)
                new_dst = _next_available(dst_dir / new_name)
                moved = False
                if old_dst is not None and old_dst.is_file():
                    try:
                        shutil.move(str(old_dst), str(new_dst))
                        moved = True
                    except Exception as exc:  # noqa: BLE001
                        log(f"Duplicate regroup move failed for {old_dst.name}: {exc}", "ERROR")
                r["category"] = "EXCLUDED"
                r["final_name"] = new_name
                r["dst"] = str(new_dst) if moved else ""
                r["reason"] = " | ".join([*r.get("reasons", []), first_reason])
                log(f"D10 regroup: {r['final_name']} -> EXCLUDED", "INFO")

        # Excel duplicate check (Option 3 — visible degrade, workbook untouched).
        excel_status = apply_excel_duplicate_check(results, collected)
        if excel_status.get("found"):
            wb_name = Path(excel_status["workbook"]).name
            log(f"Excel dup check: workbook '{wb_name}' — {len(excel_status.get('matched_rows', []))} matched row(s)", "INFO")
            if excel_status.get("error"):
                log(excel_status["error"], "WARNING")
        else:
            log("Excel dup check: skipped — no matching workbook found", "INFO")
        # Re-route Excel-flagged rows into EXCLUDED the same way.
        for r in results:
            if "D10_EXCEL_DUP" in r.get("rules", []) and r.get("category") != "EXCLUDED":
                old_dst = Path(r["dst"]) if r.get("dst") else None
                new_name = f"{Path(r['final_name']).stem} dupindupcheckingexcel{Path(r['final_name']).suffix}"
                dst_dir = processed_root / "EXCLUDED"
                dst_dir.mkdir(parents=True, exist_ok=True)
                new_dst = _next_available(dst_dir / new_name)
                moved = False
                if old_dst is not None and old_dst.is_file():
                    try:
                        shutil.move(str(old_dst), str(new_dst))
                        moved = True
                    except Exception as exc:  # noqa: BLE001
                        log(f"Excel dup move failed for {old_dst.name}: {exc}", "ERROR")
                r["category"] = "EXCLUDED"
                r["final_name"] = new_name
                r["dst"] = str(new_dst) if moved else ""
                r["reason"] = " | ".join([*r.get("reasons", []), "D10_EXCEL_DUP: flagged duplicate in BPM - Duplicate Checking Excel"])
                log(f"D10_EXCEL_DUP: {r['final_name']} -> EXCLUDED", "INFO")

    # ------------------------------------------------------------------
    # Stage [4/5] — PDF Cleaning (pypdf) + 5 Silent PyMuPDF Sticky Notes (INCLUDED only)
    # ------------------------------------------------------------------
    # Skip entirely when Lexis-only mode is active.
    # ------------------------------------------------------------------
    cleaned_count = 0
    sticky_count = 0
    if not enable_lexis_dupla and not stopped():
        log("[4/5] Cleaning INCLUDED PDFs (appendix removal + 5 silent sticky notes each)...", "PROCESSING")
        from bpm_court_autoscan.include_exclude_process.pdf_cleaner import (
            remove_restricted_appendix_pages,
        )

        for r in results:
            if stopped():
                log("Stop requested — aborting Stage [4/5].", "WARNING")
                break
            if r.get("category") != "INCLUDED":
                continue
            dst = Path(r["dst"]) if r.get("dst") else None
            if dst is None or not dst.is_file():
                continue

            # 4a. Restricted appendix page removal.
            try:
                clean_res = remove_restricted_appendix_pages(
                    dst,
                    delete_appendix=delete_appendix,
                    clean_mode=clean_mode,
                    output_root=processed_root,
                )
            except Exception as exc:  # noqa: BLE001
                log(f"Cleaning error on {dst.name}: {type(exc).__name__}: {exc}", "ERROR")
                clean_res = {}

            if clean_res.get("deleted_pages"):
                cleaned_count += 1
                r["deleted_range"] = clean_res["deleted_range"]
                r["reason"] = f"{r['reason']} | {clean_res['deleted_range']}"
                log(f"Cleaned {dst.name}: {clean_res['deleted_range']}", "INFO")
            else:
                r["deleted_range"] = ""

            # 4b. Engine-driven page deletions (§9/§12) — remove flagged pages
            #     before annotations are written, INCLUDED rows only.
            engine_pages = [int(p) for p in r.get("page_deletions", []) if p]
            if engine_pages and delete_appendix:
                try:
                    import pymupdf

                    doc = pymupdf.open(str(dst))
                    existing = doc.page_count
                    # Delete highest page number first so 1-based indices stay valid.
                    for page_num in sorted(set(engine_pages), reverse=True):
                        if 1 <= page_num <= existing:
                            doc.delete_page(page_num - 1)
                    tmp_path = dst.with_suffix(".tmp.pdf")
                    doc.save(str(tmp_path), garbage=3, deflate=True)
                    doc.close()
                    tmp_path.replace(dst)
                    deleted_total = len(set(engine_pages) & set(range(1, existing + 1)))
                    cleaned_count += 1
                    r["deleted_range"] = f"Deleted engine pages: {', '.join(map(str, sorted(set(engine_pages))))}"
                    r["reason"] = f"{r['reason']} | {r['deleted_range']}"
                    log(f"Engine page deletions on {dst.name}: {sorted(set(engine_pages))}", "INFO")
                except Exception as exc:  # noqa: BLE001
                    log(f"Engine page deletion failed on {dst.name}: {type(exc).__name__}: {exc}", "ERROR")

            # 4c. Five separate native PyMuPDF sticky notes with the exact 5 BPM
            #     fields + any §5 exception notes from the engine. Written
            #     directly into the PDF as standard /Text annotations — no
            #     Acrobat process, no UI automation. INCLUDED/ only so EXCLUDED/
            #     files stay free of sticky notes (zero annotations).
            try:
                from bpm_court_autoscan.include_exclude_process.acrobat_annotator import (
                    annotate_pdf_comments,
                )

                summary = annotate_pdf_comments(
                    dst,
                    audit_result={
                        "docket": r.get("docket"),
                        "court": r.get("court"),
                        "date": r.get("date"),
                        "fields": r.get("fields", {}),
                    },
                    log=lambda m, lvl="INFO": log(m, lvl),
                )
                sticky_count += int(summary.get("count", 0))
                r["sticky_written"] = True
                if summary.get("count", 0):
                    r["sticky_notes"] = True
                log(
                    f"Sticky notes added to {dst.name}: {summary['count']}",
                    "SUCCESS",
                )
            except FileNotFoundError as exc:
                log(f"Sticky notes skipped on {dst.name}: PDF not found ({exc})", "ERROR")
            except Exception as exc:  # noqa: BLE001
                log(
                    f"Sticky notes failed on {dst.name}: {type(exc).__name__}: {exc}",
                    "ERROR",
                )

        log(f"[4/5] Cleaning complete: {cleaned_count} PDF(s) cleaned, {sticky_count} sticky note(s) added.", "SUCCESS")
        if on_item is not None:
            for r in results:
                on_item(r)

    # ------------------------------------------------------------------
    # Stage [5/5] — Folder verification (internal sanity check)
    # ------------------------------------------------------------------
    verification = None
    if not stopped():
        log("[5/5] Verifying output folder...", "PROCESSING")
        from bpm_court_autoscan.include_exclude_process.folder_verifier import (
            verify_output_folder,
        )

        try:
            verification = verify_output_folder(processed_root, chk_clean_mode=clean_mode)
            _input_total = len(list(Path(collected_dir).rglob("*.pdf"))) if Path(collected_dir).is_dir() else 0
            # Count only the 3 target folders (INCLUDED, EXCLUDED, NEEDS REVIEW).
            _inc = len(list((processed_root / "INCLUDED").glob("*.pdf"))) if (processed_root / "INCLUDED").is_dir() else 0
            _exc = len(list((processed_root / "EXCLUDED").glob("*.pdf"))) if (processed_root / "EXCLUDED").is_dir() else 0
            _rev = len(list((processed_root / "NEEDS REVIEW").glob("*.pdf"))) if (processed_root / "NEEDS REVIEW").is_dir() else 0
            _output_total = _inc + _exc + _rev
            if _output_total == _input_total:
                log(f"[SUCCESS] [5/5] Verification PASSED: {_output_total}/{_input_total} PDFs reconcile (INCLUDED={_inc}, EXCLUDED={_exc}, NEEDS_REVIEW={_rev}).", "SUCCESS")
            else:
                # Log exact filename mismatches so the operator sees which
                # PDFs are duplicated or extra in each folder.
                _pdfs_by_cat: dict[str, list[str]] = {"INCLUDED": [], "EXCLUDED": [], "NEEDS REVIEW": []}
                for name in (processed_root / "INCLUDED").glob("*.pdf") if (processed_root / "INCLUDED").is_dir() else []:
                    _pdfs_by_cat["INCLUDED"].append(name.name)
                for name in (processed_root / "EXCLUDED").glob("*.pdf") if (processed_root / "EXCLUDED").is_dir() else []:
                    _pdfs_by_cat["EXCLUDED"].append(name.name)
                for name in (processed_root / "NEEDS REVIEW").glob("*.pdf") if (processed_root / "NEEDS REVIEW").is_dir() else []:
                    _pdfs_by_cat["NEEDS REVIEW"].append(name.name)
                for cat, names in _pdfs_by_cat.items():
                    if len(names) != len(set(names)):
                        dupes = [n for n in names if names.count(n) > 1]
                        uniq = list(set(names))
                        extra = [n for n in names if n not in uniq[:len(names)] or names.count(n) > 1]
                        log(f"[ERROR] [5/5] {cat}: duplicate filenames found: {dupes}", "ERROR")
                    for n in names:
                        log(f"  {cat}/{n}", "INFO")
                log(f"[ERROR] [5/5] Verification FAILED: expected {_input_total} PDFs, found {_output_total} (INCLUDED={_inc}, EXCLUDED={_exc}, NEEDS_REVIEW={_rev})!", "ERROR")
        except Exception as exc:  # noqa: BLE001
            log(f"[5/5] Verification error: {type(exc).__name__}: {exc}", "WARNING")

    # Strip ALL sticky notes from every EXCLUDED PDF.
    try:
        from bpm_court_autoscan.include_exclude_process.pdf_cleaner import strip_all_sticky_notes
        for r in results:
            if (r.get("category") or "").upper() == "EXCLUDED" and r.get("dst"):
                try:
                    strip_all_sticky_notes(Path(r["dst"]))
                except Exception:
                    pass
    except Exception:
        pass
    metrics = _compute_metrics(results)
    # Fold Stage [4/5] counters into the 8-KPI set.
    metrics["cleaned"] = cleaned_count if not stopped() else 0
    metrics["sticky"] = sticky_count if not stopped() else 0
    return {
        "total": total,
        "results": results,
        "metrics": metrics,
        "processed_root": str(processed_root),
        "stopped_early": stopped(),
        "verification": verification,
    }


# ---------------------------------------------------------------------------
# BPM naming convention + metrics
# ---------------------------------------------------------------------------

def _build_engine_ctx(src: Path, audit: dict[str, Any]) -> dict[str, Any]:
    """Build the §1–§12 engine context for one PDF.

    Extracts page-1 text + layout blocks (pymupdf, lazily imported per rule 10)
    and per-page text (pypdf via the audit extractor). Never raises — any
    extraction failure degrades to an empty context and the engine's REVIEW
    default.
    """
    ctx: dict[str, Any] = {
        "filename": src.name,
        "docket": audit.get("docket"),
        "court": audit.get("court"),
        "parties": (audit.get("fields") or {}).get("parties"),
        "title": (audit.get("fields") or {}).get("title"),
        "date": audit.get("date"),
        "page1_text": "",
        "page1_text_blocks": [],
        "page_texts": [],
        "page_width": 612.0,
        "page_height": 792.0,
    }

    # Page-1 text + block rects (body-vs-stamp classification needs geometry).
    try:
        import pymupdf

        doc = pymupdf.open(str(src))
        try:
            if doc.page_count > 0:
                page = doc[0]
                ctx["page_width"] = float(page.rect.width)
                ctx["page_height"] = float(page.rect.height)
                ctx["page1_text"] = page.get_text() or ""
                blocks = []
                for block in page.get_text("blocks") or []:
                    # pymupdf block tuple: (x0, y0, x1, y1, text, block_no, type)
                    if len(block) >= 5:
                        blocks.append(
                            {"rect": [float(block[0]), float(block[1]), float(block[2]), float(block[3])], "text": str(block[4])}
                        )
                ctx["page1_text_blocks"] = blocks
            # Per-page text for §6/§7/§9/§12 detectors.
            ctx["page_texts"] = [doc[i].get_text() or "" for i in range(doc.page_count)]
        finally:
            doc.close()
    except Exception:  # noqa: BLE001 — extraction failure degrades to empty ctx
        pass

    return ctx


def _bpm_rename(original_name: str, category: str, audit: dict[str, Any]) -> str:
    """Return the BPM-convention final filename for a PDF.

    Convention (``*`` = the original filename stem — a literal ``*`` is illegal
    in Windows filenames, so it is replaced by the source stem):
      * EXCLUDED → ``<stem> Exclude <Reason>.pdf`` (e.g. ``brief Exclude Duplicate consolidated brief.pdf``)
      * NEEDS_REVIEW → ``<stem> Review <Reason>.pdf``
      * AI_REVIEW → ``<stem> AI Review <Reason>.pdf``
      * INCLUDED → keep the original name (docket preserved when extracted).
    """
    stem = Path(original_name).stem
    suffix = Path(original_name).suffix or ".pdf"

    def _san(label: str) -> str:
        """Strip characters that are illegal in Windows filenames."""
        for ch in ('\\', '/', ':', '*', '?', '"', '<', '>', '|'):
            label = label.replace(ch, "-")
        # Collapse runs of spaces/dashes left by substitutions.
        while "--" in label:
            label = label.replace("--", "-")
        return label.strip(" -")

    if category == "EXCLUDED":
        reason = (audit.get("reason") or "").strip()
        # Shorten for filename use.
        short = reason.split("|")[0].strip().strip(". ")
        if "duplicate" in short.lower() or "consolidated" in short.lower():
            label = "Exclude Duplicate consolidated brief"
        elif "ineligible" in short.lower():
            label = "Exclude Ineligible document type"
        elif "order" in short.lower() or "notice" in short.lower() or "opinion" in short.lower():
            label = "Exclude Non-brief document"
        else:
            label = f"Exclude {_san(short)}" if short else "Exclude"
        return f"{stem} {_san(label)}{suffix}"

    if category == "NEEDS_REVIEW":
        reason = (audit.get("reason") or "").strip().split("|")[0].strip(". ")
        label = _san(reason) or "Review required"
        return f"{stem} Review {label}{suffix}"

    if category == "AI_REVIEW":
        reason = (audit.get("reason") or "").strip().split("|")[0].strip(". ")
        label = _san(reason) or "AI review"
        return f"{stem} AI Review {label}{suffix}"

    # INCLUDED: keep original name but prefer docket-prefixed naming when the
    # docket was extracted and not already in the name.
    docket = audit.get("docket")
    if docket and docket.lower() not in stem.lower():
        return f"{_san(docket)}_{original_name}"
    return original_name


def _empty_metrics() -> dict[str, int]:
    return {
        "total": 0,
        "included": 0,
        "dupla": 0,
        "excluded": 0,
        "needs_review": 0,
        "ai_review": 0,
        "cleaned": 0,
        "sticky": 0,
    }


def _compute_metrics(results: list[dict[str, Any]]) -> dict[str, int]:
    """Compute the 8 KPI counts from per-PDF results."""
    metrics = _empty_metrics()
    metrics["total"] = len(results)
    for r in results:
        cat = (r.get("category") or "").upper()
        reason = (r.get("reason") or "").lower()
        if cat == "INCLUDED":
            metrics["included"] += 1
        elif cat == "EXCLUDED":
            if "duplicate" in reason or "consolidated" in reason:
                metrics["dupla"] += 1
            else:
                metrics["excluded"] += 1
        elif cat == "NEEDS_REVIEW":
            metrics["needs_review"] += 1
        elif cat == "AI_REVIEW":
            metrics["ai_review"] += 1
    return metrics


__all__ = [
    "run_auto_process",
    "_bpm_rename",
    "_compute_metrics",
    "_empty_metrics",
]