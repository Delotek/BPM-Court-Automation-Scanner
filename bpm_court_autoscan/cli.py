"""Command-line entry point for BPM Court Scanner (shares core logic with GUI)."""

from __future__ import annotations

import argparse
import sys

from bpm_court_autoscan import default_config_path
from bpm_court_autoscan.collect import (
    download_hits,
    fetch_available_months,
    list_month_documents,
    resolve_month_key_from_input,
    scan_month,
)
from bpm_court_autoscan.collect import STOP_REASON_USER, STOP_REASON_VERIFICATION
from bpm_court_autoscan.docket_list import load_docket_list
from bpm_court_autoscan.motion_list import parse_date_from_text
from bpm_court_autoscan.settings import (
    apply_user_settings_to_config,
    default_settings_path,
    load_settings,
)
from bpm_court_autoscan.state import load_month_state
from bpm_court_autoscan.store import HIT, SelectorNotVerified, ensure_dirs, load_config, resolve_log_dir


def _apply_settings_to_config(config: dict) -> None:
    """Merge settings.json into the loaded YAML config.

    Mirrors the GUI's `_apply_user_settings_to_config()` so CLI commands use the
    same output_dir, log_dir, and browser_executable overrides as the GUI.
    Pure — no Playwright, PySide6, or pypdf imports.
    """
    settings_path = default_settings_path()
    user_settings, _ = load_settings(settings_path)
    apply_user_settings_to_config(config, user_settings)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m bpm_court_autoscan.cli",
        description="BPM Court Scanner CLI (New York AD2 collection).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # scan
    scan_p = sub.add_parser("scan", help="Scan motion lists and decisions for a month.")
    scan_p.add_argument("--config", default=str(default_config_path()), help="Path to YAML config.")
    scan_p.add_argument("--month", required=True, help="Month in YYYY-MM or 'DECEMBER 2026'.")
    scan_p.add_argument("--date", default=None, help="Optional filter date (e.g. 12-11-2026).")
    scan_p.add_argument("--rescan", action="store_true", help="Re-scan already scanned dockets.")
    scan_p.add_argument("--docket-file", default=None, help="Optional TXT/CSV docket list for testing.")
    scan_p.add_argument("--headless", action="store_true", help="Run browser headless (opt-in).")
    scan_p.add_argument(
        "--no-download", action="store_true", help="Scan only; do not download matched brief PDFs."
    )

    # download
    dl_p = sub.add_parser("download", help="Download brief PDFs for scanned matches.")
    dl_p.add_argument("--config", default=str(default_config_path()), help="Path to YAML config.")
    dl_p.add_argument("--month", required=True, help="Month in YYYY-MM or 'DECEMBER 2026'.")
    dl_p.add_argument("--docket", nargs="*", default=None, help="Specific docket(s) to download.")
    dl_p.add_argument("--headless", action="store_true", help="Run browser headless (opt-in).")

    # status
    st_p = sub.add_parser("status", help="Show saved scan and download status for a month.")
    st_p.add_argument("--config", default=str(default_config_path()), help="Path to YAML config.")
    st_p.add_argument("--month", required=True, help="Month in YYYY-MM or 'DECEMBER 2026'.")

    return parser


def _cmd_scan(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    _apply_settings_to_config(config)
    month_key = resolve_month_key_from_input(args.month)

    manual_dockets = None
    selected_docs = None

    if args.docket_file:
        loaded = load_docket_list(args.docket_file)
        manual_dockets = loaded.dockets
    elif args.date:
        target_date = parse_date_from_text(args.date).isoformat()
        months = fetch_available_months(config, headless=args.headless)
        matched_month = next((m for m in months if m.month_key == month_key), None)
        if matched_month is None:
            print(f"Month {month_key} not found on handdowns page.", file=sys.stderr)
            return 2
        docs = list_month_documents(config, matched_month, headless=args.headless)
        selected_docs = [d for d in docs if d.date_iso == target_date]
        if not selected_docs:
            print(f"No handdown documents found for date {args.date}.", file=sys.stderr)
            return 2

    summary = scan_month(
        config=config,
        month_key=month_key,
        selected_documents=selected_docs,
        manual_dockets=manual_dockets,
        rescan=args.rescan,
        headless=args.headless,
        download=not args.no_download,
        on_log=print,
    )
    if summary.stopped:
        if summary.stop_reason == STOP_REASON_VERIFICATION:
            print(
                f"Scan paused on verification ({month_key}): "
                f"{summary.hits} matched case(s), "
                f"{summary.files_saved} PDF(s) saved so far. "
                "Complete the browser verification, then retry the scan."
            )
        elif summary.stop_reason == STOP_REASON_USER:
            print(
                f"Scan stopped by user ({month_key}): "
                f"{summary.hits} matched case(s), "
                f"{summary.files_saved} PDF(s) saved so far."
            )
        else:
            print(
                f"Scan stopped ({month_key}): "
                f"{summary.hits} matched case(s), "
                f"{summary.files_saved} PDF(s) saved, "
                f"{summary.errors} error(s)."
            )
    else:
        print(
            f"Scan finished ({month_key}): "
            f"{summary.hits} matched case(s), "
            f"{summary.files_saved} PDF(s) saved, "
            f"{summary.collisions} collision(s) skipped."
        )
    print(
        f"Summary ({month_key}): total={summary.total_dockets}, "
        f"matches={summary.hits}, no_brief={summary.no_brief}, "
        f"not_found={summary.not_found}, errors={summary.errors}, skipped={summary.skipped}, "
        f"downloaded={summary.downloaded}, saved={summary.files_saved}, collisions={summary.collisions}"
    )
    return 0


def _cmd_download(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    _apply_settings_to_config(config)
    month_key = resolve_month_key_from_input(args.month)
    summary = download_hits(
        config=config,
        month_key=month_key,
        dockets=args.docket if args.docket else None,
        headless=args.headless,
        on_log=print,
    )
    print(
        f"Download ({month_key}): downloaded={summary.downloaded}, "
        f"files_saved={summary.files_saved}, collisions={summary.collisions}, "
        f"errors={summary.errors}"
    )
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    _apply_settings_to_config(config)
    month_key = resolve_month_key_from_input(args.month)
    paths = ensure_dirs(config)
    state, notice = load_month_state(paths["state_dir"], month_key)
    if notice:
        print(notice)
    results = state.get("results", {})
    done_map = state.get("done", {})
    docs = state.get("documents", {})

    hits = sum(1 for r in results.values() if r.get("status") == HIT)
    done_hits = sum(1 for d, r in results.items() if r.get("status") == HIT and done_map.get(d))
    print(f"Month: {month_key}")
    print(f"Log dir: {resolve_log_dir(config)}")
    print(f"Documents tracked: {len(docs)}")
    print(f"Dockets scanned:   {len(results)}")
    print(f"Hits (with briefs): {hits} (Done: {done_hits}/{hits})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            return _cmd_scan(args)
        if args.command == "download":
            return _cmd_download(args)
        if args.command == "status":
            return _cmd_status(args)
    except SelectorNotVerified as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
