from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .config import ConfigError, HTML_TEMPLATE, JSON_TEMPLATE, load_config
from .detect import SEVERITY_RANK, compare
from .extract import extract
from .fetch import CaptureError, capture
from .report import render_markdown
from .store import SnapshotStore, StoreError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sentinel",
        description="Detect silent scraper drift and suggest evidence-backed repairs.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    capture_p = sub.add_parser("capture", help="Capture a new golden baseline")
    capture_p.add_argument("-c", "--config", default="sentinel.yml")
    capture_p.add_argument("--force", action="store_true", help="Replace an existing baseline")
    capture_p.add_argument("--json", action="store_true", help="Print snapshot JSON")

    check_p = sub.add_parser("check", help="Check the source against the latest baseline")
    check_p.add_argument("-c", "--config", default="sentinel.yml")
    check_p.add_argument("--report", help="Write a Markdown report to this path")
    check_p.add_argument("--json-out", help="Write the structured report to this path")
    check_p.add_argument(
        "--fail-on",
        choices=["low", "medium", "high", "critical", "never"],
        default="high",
        help="Exit non-zero when an issue reaches this severity (default: high)",
    )
    check_p.add_argument("--quiet", action="store_true", help="Suppress Markdown on stdout")

    accept_p = sub.add_parser("accept", help="Promote the latest capture to the new baseline")
    accept_p.add_argument("-c", "--config", default="sentinel.yml")

    status_p = sub.add_parser("status", help="Show locally stored snapshot metadata")
    status_p.add_argument("-c", "--config", default="sentinel.yml")

    init_p = sub.add_parser("init", help="Write a starter monitor configuration")
    init_p.add_argument("--format", choices=["html", "json"], default="html")
    init_p.add_argument("-o", "--output", default="sentinel.yml")
    init_p.add_argument("--force", action="store_true")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            return _cmd_init(args)
        config = load_config(args.config)
        store = SnapshotStore(config.store_dir, config.name)
        if args.command == "capture":
            return _cmd_capture(config, store, args)
        if args.command == "check":
            return _cmd_check(config, store, args)
        if args.command == "accept":
            return _cmd_accept(store)
        if args.command == "status":
            return _cmd_status(store)
    except (ConfigError, CaptureError, StoreError) as exc:
        print(f"sentinel: {exc}", file=sys.stderr)
        return 2
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    output = Path(args.output)
    if output.exists() and not args.force:
        print(f"sentinel: {output} already exists (use --force to replace)", file=sys.stderr)
        return 2
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(HTML_TEMPLATE if args.format == "html" else JSON_TEMPLATE, encoding="utf-8")
    print(f"Wrote {output}. Edit the URL and selectors, then run:")
    print(f"  sentinel capture --config {output}")
    return 0


def _capture_snapshot(config):
    captured = capture(config)
    return captured, extract(config, captured.text, captured.final_url)


def _cmd_capture(config, store: SnapshotStore, args: argparse.Namespace) -> int:
    if store.has_baseline() and not args.force:
        print(
            f"sentinel: baseline already exists for '{config.name}' "
            "(use --force to replace it)",
            file=sys.stderr,
        )
        return 2
    _captured, result = _capture_snapshot(config)
    store.save_baseline(result.snapshot)
    store.save_latest(result.snapshot)
    if args.json:
        print(json.dumps(result.snapshot.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"Captured baseline '{config.name}'")
        print(f"  captured_at: {result.snapshot.captured_at}")
        print(f"  records:     {result.snapshot.item_count}")
        for name, stats in result.snapshot.fields.items():
            print(
                f"  {name:<16} present {stats.present}/{stats.total} "
                f"types {stats.types} median {stats.numeric_median}"
            )
        print(f"  stored in:   {store.directory}")
    return 0


def _cmd_check(config, store: SnapshotStore, args: argparse.Namespace) -> int:
    baseline = store.load_baseline()
    _captured, result = _capture_snapshot(config)
    store.save_latest(result.snapshot)
    report = compare(baseline, result.snapshot, result, config)
    internal_json = store.save_report("last_report.json", report)
    markdown = render_markdown(report)
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(markdown, encoding="utf-8")
    else:
        report_path = store.directory / "last_report.md"
        report_path.write_text(markdown, encoding="utf-8")
    if args.json_out:
        json_path = Path(args.json_out)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if not args.quiet:
        print(markdown)
    else:
        print(
            f"{config.name}: {report['status']} — {report['summary']['issues']} issue(s); "
            f"report: {report_path}"
        )
    if args.fail_on == "never":
        return 0
    threshold = SEVERITY_RANK[args.fail_on]
    reached = any(SEVERITY_RANK.get(i["severity"], 0) >= threshold for i in report["issues"])
    return 1 if reached else 0


def _cmd_accept(store: SnapshotStore) -> int:
    snapshot = store.promote_latest_to_baseline()
    print(
        f"Accepted latest capture from {snapshot.captured_at} as the new baseline "
        f"for '{snapshot.monitor}'."
    )
    return 0


def _cmd_status(store: SnapshotStore) -> int:
    if not store.has_baseline():
        print(f"No baseline stored at {store.directory}")
        return 2
    baseline = store.load_baseline()
    print(f"Monitor:  {baseline.monitor}")
    print(f"Baseline: {baseline.captured_at}")
    print(f"Records:  {baseline.item_count}")
    print(f"Store:    {store.directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
