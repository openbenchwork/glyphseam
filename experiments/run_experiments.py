#!/usr/bin/env python3
"""Regenerate the GlyphSeam benchmark and evidence reports.

Examples:
    # HarfBuzz benchmark + JSON/CSV/Markdown + repro pages without screenshots
    uv run python experiments/run_experiments.py --output-dir reports

    # Full evidence: also run headless Chromium validation and embed before/after screenshots
    uv run python experiments/run_experiments.py --with-browser --output-dir reports
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from glyphseam.benchmark import build_browser_cases, run_benchmark
from glyphseam.browser import run_browser_validation
from glyphseam.report import write_benchmark_reports, write_repro_pages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", default="reports", help="directory for generated reports (default: reports)")
    parser.add_argument("--with-browser", action="store_true", help="run Chromium validation and embed screenshots")
    parser.add_argument("--repeats", type=int, default=3, help="browser measurement repeats (default: 3)")
    parser.add_argument("--max-per-group", type=int, default=20)
    parser.add_argument("--max-per-kind", type=int, default=320)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    out_dir = Path(args.output_dir)
    started = time.time()
    counter = {"n": 0}

    def progress(outcome) -> None:
        counter["n"] += 1
        if args.quiet:
            return
        status = "detected" if outcome.detection.detected else "clean"
        if outcome.spec.kind == "control" and outcome.detection.detected:
            status = "FLAGGED"
        if outcome.spec.kind == "broken" and not outcome.detection.detected:
            status = "MISSED"
        print(
            f"[{counter['n']:02d}/60] {outcome.spec.config_id:42s} "
            f"cand={outcome.detection.candidates_tested:3d} wit={len(outcome.detection.witnesses):3d} {status}",
            file=sys.stderr,
            flush=True,
        )

    run = run_benchmark(
        max_per_group=args.max_per_group,
        max_per_kind=args.max_per_kind,
        progress=progress,
    )
    paths = write_benchmark_reports(run, out_dir)
    print(f"wrote {paths['json']}, {paths['csv']}, {paths['summary']} in {time.time() - started:.1f}s", file=sys.stderr)

    browser_cases = None
    browser_report = None
    if args.with_browser:
        browser_cases = build_browser_cases(run)
        browser_started = time.time()
        browser_report = run_browser_validation(browser_cases, repeats=args.repeats, capture_screenshots=True)
        (out_dir / "browser_validation.json").write_text(
            json.dumps(browser_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        summary = browser_report["summary"]
        print(
            "browser: "
            f"{summary['broken_browser_visible']}/{summary['broken_cases']} broken probes browser-visible, "
            f"{summary['control_false_positives']}/{summary['control_cases']} controls flagged, "
            f"pixel_noise_max={summary['pixel_noise_max']}, "
            f"deterministic={summary['deterministic_cases']}/{summary['cases']} "
            f"({time.time() - browser_started:.1f}s)",
            file=sys.stderr,
        )
        if summary["control_false_positives"]:
            print("WARNING: browser validation flagged a control", file=sys.stderr)

    repro_paths = write_repro_pages(run, out_dir, browser_report=browser_report, browser_cases=browser_cases)
    print(f"wrote {len(repro_paths)} standalone repro pages under {out_dir / 'repros'}", file=sys.stderr)
    gate_rc = 0
    required = ("benchmark.json", "browser_validation.json", "prior_art.json")
    missing = [name for name in required if not (out_dir / name).is_file()]
    if missing:
        print(f"gate check skipped: missing {', '.join(missing)} in {out_dir}", file=sys.stderr)
    else:
        gate_script = Path(__file__).with_name("check_gate.py")
        gate_rc = subprocess.call([sys.executable, str(gate_script), "--reports-dir", str(out_dir), "--quiet"])
        print(f"gate check: {'passed' if gate_rc == 0 else 'FAILED'} ({out_dir / 'gate.json'})", file=sys.stderr)
    print(f"done in {time.time() - started:.1f}s", file=sys.stderr)
    return gate_rc


if __name__ == "__main__":
    raise SystemExit(main())
