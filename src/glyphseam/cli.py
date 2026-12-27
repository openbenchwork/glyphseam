"""Command-line interface for glyphseam."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .analysis import detect
from .benchmark import REPRO_CONFIG_IDS, build_browser_cases, run_benchmark
from .browser import BrowserSetupError, run_browser_validation
from .cmap import brief_ranges, coverage_for_ranges, missing_cmap_ranges
from .collection import CollectionError, FontCollection
from .css import CssParseError, parse_font_faces
from .fontio import load_font_file
from .fonts import FONT_PINS, ensure_font, ensure_fonts, fonts_dir
from .relations import extract_relations
from .report import write_benchmark_reports, write_repro_pages
from .subsets import build_collection
from .suite import FONT_KEYS, build_benchmark_specs


def _cmd_fonts(args: argparse.Namespace) -> int:
    paths = ensure_fonts(download=not args.check)
    for key, pin in FONT_PINS.items():
        print(f"{key}\t{pin.sha256}\t{pin.size}\t{paths[key]}")
    ensure_font("ofl-noto", download=not args.check)
    print(f"license\t{fonts_dir() / 'OFL-Noto.txt'}")
    return 0


def _cmd_parse_css(args: argparse.Namespace) -> int:
    text = Path(args.css).read_text(encoding="utf-8")
    faces = parse_font_faces(text)
    rows = [
        {
            "order": face.order,
            "family": face.family,
            "src": face.src,
            "weight": face.weight,
            "style": face.style,
            "unicode_range": face.ranges_text,
            "unicode_range_explicit": face.unicode_range_explicit,
        }
        for face in faces
    ]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            print(
                f"@{row['order']} {row['family']!r} src={row['src']} weight={row['weight']} "
                f"style={row['style']} unicode-range={row['unicode_range'] if row['unicode_range_explicit'] else '(default full)'}"
            )
    return 0


def _cmd_coverage(args: argparse.Namespace) -> int:
    css_path = Path(args.css)
    collection = FontCollection.from_css(
        css_path.read_text(encoding="utf-8"),
        base_dir=args.base_dir or css_path.parent,
        family=args.family,
    )
    rows = []
    for face, font in zip(collection.faces, collection.fonts):
        report = coverage_for_ranges(font.cmap, face.unicode_range)
        missing = missing_cmap_ranges(font.cmap, face.unicode_range)
        rows.append(
            {
                "family": face.family,
                "src": face.src,
                "unicode_range": face.ranges_text,
                "cmap_codepoints": report.cmap_codepoints,
                "advertised_codepoints": report.advertised_codepoints,
                "available_cmap_in_range": report.covered_cmap_codepoints,
                "advertised_missing_from_cmap": report.missing_from_cmap,
                "cmap_outside_advertised_range": report.cmap_outside_range,
                "missing_examples": brief_ranges(missing, max_ranges=4),
            }
        )
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            print(
                f"{row['src']}: cmap={row['cmap_codepoints']} advertised={row['advertised_codepoints']} "
                f"in_range={row['available_cmap_in_range']} missing_from_cmap={row['advertised_missing_from_cmap']} "
                f"outside_range={row['cmap_outside_advertised_range']}"
            )
            print(f"  unicode-range: {row['unicode_range']}")
            if row["advertised_missing_from_cmap"]:
                print(f"  advertised without glyph (bounded by cmap): {row['missing_examples']}")
    return 0


def _cmd_detect(args: argparse.Namespace) -> int:
    css_path = Path(args.css)
    collection = FontCollection.from_css(
        css_path.read_text(encoding="utf-8"),
        base_dir=args.base_dir or css_path.parent,
        family=args.family,
    )
    paths = ensure_fonts([args.font])
    full = load_font_file(paths[args.font])
    relations = extract_relations(full)
    result = detect(
        full,
        collection,
        relations,
        max_per_group=args.max_per_group,
        max_per_kind=args.max_per_kind,
        include_within=not args.cross_only,
        minimize=not args.no_minimize,
    )
    payload = {
        "collection": args.css,
        "full_font": args.font,
        "fonts": [{"src": face.src, "unicode_range": face.ranges_text} for face in collection.faces],
        "summary": result.to_summary(),
        "witnesses": [
            witness.as_dict(full) for witness in result.witnesses[: args.max_witnesses]
        ],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        summary = result.to_summary()
        print(
            f"{'DIFFERENCE FOUND' if result.detected else 'no difference'}: "
            f"{summary['witnesses']} witnesses from {summary['candidates_tested']} candidates "
            f"({len(collection.faces)} faces)"
        )
        for witness in result.witnesses[: args.max_witnesses]:
            d = witness.diff.summary()
            print(
                f"  [{witness.kind}] {witness.minimal_text!r} "
                f"U+{ord(witness.minimal_text[0]):04X}... faces={witness.face_indices} "
                f"advance_delta={d['advance_delta']} glyph_delta={d['glyph_count_delta']} "
                f"fields={','.join(d['fields_changed'])} ({witness.mechanism})"
            )
            print(f"    ranges: {witness.face_ranges}")
    return 0 if not args.fail_on_difference or not result.detected else 1


def _cmd_list_configs(args: argparse.Namespace) -> int:
    paths = ensure_fonts(list(FONT_KEYS))
    fulls = {key: load_font_file(paths[key]) for key in FONT_KEYS}
    relations = {key: extract_relations(fulls[key]) for key in FONT_KEYS}
    specs = build_benchmark_specs({key: fulls[key].cmap for key in FONT_KEYS}, relations)
    for spec in specs:
        probe = f" probe={spec.probe!r}" if spec.probe is not None else ""
        print(f"{spec.config_id}\t{spec.kind}\t{spec.font_key}\tsubsets={len(spec.subsets)}{probe}\t{spec.description}")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    paths = ensure_fonts(list(FONT_KEYS))
    fulls = {key: load_font_file(paths[key]) for key in FONT_KEYS}
    relations = {key: extract_relations(fulls[key]) for key in FONT_KEYS}
    specs = build_benchmark_specs({key: fulls[key].cmap for key in FONT_KEYS}, relations)
    by_id = {spec.config_id: spec for spec in specs}
    if args.config_id not in by_id:
        print(f"unknown configuration {args.config_id!r}; use `glyphseam list-configs`", file=sys.stderr)
        return 2
    spec = by_id[args.config_id]
    pin = FONT_PINS[spec.font_key]
    built = build_collection(spec, fulls[spec.font_key], pin.sha256, out_dir=Path(args.out))
    for artifact in built.artifacts:
        print(f"{artifact.woff2_path.name}\t{artifact.woff2_sha256}\t{artifact.woff2_size}")
    print(f"css\t{Path(args.out) / 'glyphseam.css'}")
    print(f"family\t{built.family}")
    return 0


def _cmd_benchmark(args: argparse.Namespace) -> int:
    run = run_benchmark(max_per_group=args.max_per_group, max_per_kind=args.max_per_kind)
    out_dir = Path(args.output_dir)
    paths = write_benchmark_reports(run, out_dir)
    browser_report = None
    browser_cases = None
    if args.with_browser:
        browser_cases = build_browser_cases(run)
        browser_report = run_browser_validation(browser_cases, repeats=args.repeats)
        (out_dir / "browser_validation.json").write_text(
            json.dumps(browser_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    repros = write_repro_pages(run, out_dir, browser_report=browser_report, browser_cases=browser_cases)
    print(f"benchmark: {paths['json']}, {paths['csv']}, {paths['summary']}, {len(repros)} repro pages")
    return 0


def _cmd_repro_ids(_args: argparse.Namespace) -> int:
    for config_id in REPRO_CONFIG_IDS:
        print(config_id)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="glyphseam", description="Detect shaping breakage at CSS unicode-range subset boundaries")
    parser.add_argument("--version", action="version", version=f"glyphseam {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("fonts", help="fetch and verify pinned fonts")
    p.add_argument("action", nargs="?", choices=["fetch"], default="fetch", help="fetch (default) pinned fonts into .runtime/fonts")
    p.add_argument("--check", action="store_true", help="only verify existing files (no download)")
    p.set_defaults(func=_cmd_fonts)

    p = sub.add_parser("parse-css", help="parse @font-face rules and unicode-range descriptors")
    p.add_argument("css")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_parse_css)

    p = sub.add_parser("coverage", help="compare advertised unicode-range with actual subset cmap coverage")
    p.add_argument("css")
    p.add_argument("--base-dir")
    p.add_argument("--family")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_coverage)

    p = sub.add_parser("detect", help="detect cross-subset shaping differences in an existing local CSS collection")
    p.add_argument("--css", required=True, help="local CSS with @font-face rules pointing at local font files")
    p.add_argument("--font", required=True, choices=sorted(FONT_PINS), help="pinned original font key")
    p.add_argument("--base-dir", help="directory for resolving relative src URLs (default: CSS directory)")
    p.add_argument("--family", help="only consider @font-face rules of this family")
    p.add_argument("--max-per-group", type=int, default=20)
    p.add_argument("--max-per-kind", type=int, default=320)
    p.add_argument("--max-witnesses", type=int, default=8)
    p.add_argument("--cross-only", action="store_true", help="skip within-subset control candidates")
    p.add_argument("--no-minimize", action="store_true")
    p.add_argument("--fail-on-difference", action="store_true", help="exit status 1 when differences are found")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_detect)

    p = sub.add_parser("list-configs", help="list the 60 built-in benchmark configurations")
    p.set_defaults(func=_cmd_list_configs)

    p = sub.add_parser("build", help="write subset WOFF2 files and CSS for a benchmark configuration")
    p.add_argument("--config-id", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=_cmd_build)

    p = sub.add_parser("benchmark", help="run the benchmark and write reports (optionally with Chromium validation)")
    p.add_argument("--output-dir", default="reports")
    p.add_argument("--with-browser", action="store_true")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--max-per-group", type=int, default=20)
    p.add_argument("--max-per-kind", type=int, default=320)
    p.set_defaults(func=_cmd_benchmark)

    p = sub.add_parser("repro-ids", help="list configurations that have standalone HTML repros")
    p.set_defaults(func=_cmd_repro_ids)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (CssParseError, CollectionError, BrowserSetupError, FileNotFoundError, ValueError) as exc:
        print(f"glyphseam: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
