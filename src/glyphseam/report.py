"""Write JSON, CSV, Markdown and standalone HTML benchmark artifacts."""

from __future__ import annotations

import base64
import csv
import io
import json
from pathlib import Path

from .benchmark import (
    BenchmarkRun,
    benchmark_to_json,
    build_repro_specs,
)
from .fontio import to_woff2_bytes
from .repro import build_repro_html


def _display_text(text: str) -> str:
    out = []
    for ch in text:
        if ch in "|`\\":
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\x{ord(ch):02X}")
        else:
            out.append(ch)
    return "".join(out)


def _codepoints(text: str) -> str:
    return " ".join(f"U+{ord(ch):04X}" for ch in text)


def _diff_brief(summary: dict | None) -> str:
    if not summary:
        return "no difference"
    parts = []
    if summary.get("advance_delta"):
        parts.append(f"advance {summary['advance_delta']:+d}")
    if summary.get("glyph_count_delta"):
        parts.append(f"glyphs {summary['glyph_count_delta']:+d}")
    if summary.get("fields_changed"):
        parts.append("fields " + ", ".join(summary["fields_changed"]))
    return "; ".join(parts) if parts else "difference"


def render_summary_md(run: BenchmarkRun, data: dict | None = None) -> str:
    data = data or benchmark_to_json(run)
    summary = data["summary"]
    w3c = data.get("w3c_pfe_reproduction", {})
    lines: list[str] = []
    lines.append("# GlyphSeam benchmark summary")
    lines.append("")
    lines.append(
        "Generated deterministically by `experiments/run_experiments.py` from the pinned Noto fonts. "
        "Detection compares HarfBuzz shaping of the original full font with HarfBuzz shaping of simulated "
        "CSS `unicode-range` fallback runs over the generated WOFF2 subset collection. Browser validation "
        "is reported separately in [`browser_validation.json`](browser_validation.json) and "
        "[`findings.md`](findings.md)."
    )
    lines.append("")
    lines.append("## Headline")
    lines.append("")
    lines.append("| Metric | Result |")
    lines.append("|---|---|")
    lines.append(
        f"| Deliberately broken configurations detected | **{summary['broken_detected']} / {summary['broken_total']}** "
        f"({summary['broken_detection_rate'] * 100:.1f}%) |"
    )
    lines.append(
        f"| Broken probes independently confirmed by direct shaping | {summary['broken_probes_confirmed']} / {summary['broken_total']} |"
    )
    lines.append(
        f"| Intact controls flagged (false positives) | **{summary['controls_flagged']} / {summary['controls_total']}** "
        f"({summary['false_positive_rate'] * 100:.1f}%) |"
    )
    lines.append(f"| Candidate sequences shaped across all 60 configurations | {summary['candidates_tested_total']} |")
    lines.append(f"| Missed broken configurations | {', '.join(summary['missed_broken']) or 'none'} |")
    lines.append(f"| Flagged controls | {', '.join(summary['false_positive_ids']) or 'none'} |")
    lines.append("")
    if w3c.get("examples"):
        lines.append(f"### W3C PFE reproduction (`{w3c['config_id']}`)")
        lines.append("")
        lines.append(
            "Reference: W3C Progressive Font Enrichment Evaluation Report, section 2.8 "
            "(<https://www.w3.org/TR/PFE-evaluation/>), where Cyrillic text using a period from a separate "
            "Latin subset loses kerning."
        )
        lines.append("")
        lines.append("| Text | Full advance (units) | Split advance (units) | Delta (units) | Delta @ 72 px | Glyph delta | Fields changed |")
        lines.append("|---|---:|---:|---:|---:|---:|---|")
        for item in w3c["examples"]:
            delta = item["advance_delta_units"]
            lines.append(
                f"| {_display_text(item['text'])} ({_codepoints(item['text'])}) | {item['advance_full_units']} | "
                f"{item['advance_split_units']} | {delta:+d} | {item['advance_delta_px_at_72']:+.3f} px | "
                f"{item['glyph_count_delta']:+d} | {', '.join(item['fields_changed'])} |"
            )
        lines.append("")
    lines.append("## By font")
    lines.append("")
    lines.append("| Font | Broken detected | Controls flagged |")
    lines.append("|---|---:|---:|")
    for font_key, row in summary["by_font"].items():
        lines.append(
            f"| `{font_key}` | {row['broken_detected']} / {row['broken']} | {row['controls_flagged']} / {row['controls']} |"
        )
    lines.append("")
    lines.append("Witnesses by relation kind (all configs): "
                 + ", ".join(f"{kind} {count}" for kind, count in sorted(summary["witness_kinds"].items()))
                 + ".")
    lines.append("")

    lines.append("## Deliberately broken configurations (30)")
    lines.append("")
    lines.append(
        "| Configuration | Font | Mechanisms | Probe | Probe check | Detector headline witness | Candidates / witnesses | Status |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")
    for config in data["configs"]:
        if config["kind"] != "broken":
            continue
        probe = config["probe"] or ""
        probe_check = _diff_brief(config["probe_check"]["diff"] if config["probe_check"] else None)
        headline = config["headline_witness"]
        if headline:
            headline_text = (
                f"`{headline['kind']}` {_display_text(headline['minimal_text'])} "
                f"({_codepoints(headline['minimal_text'])}) — {_diff_brief(headline['diff'])}"
            )
        else:
            headline_text = "—"
        status = "detected" if config["detection"]["detected"] else "**MISSED**"
        lines.append(
            f"| `{config['id']}` | {config['font']} | {', '.join(config['mechanisms'])} | "
            f"{_display_text(probe)} ({_codepoints(probe)}) | {probe_check} | {headline_text} | "
            f"{config['detection']['candidates_tested']} / {config['detection']['witnesses']} | {status} |"
        )
    lines.append("")
    lines.append("## Intact controls (30)")
    lines.append("")
    lines.append("| Configuration | Font | Description | Subsets | Candidates | Witnesses | Flagged |")
    lines.append("|---|---|---|---:|---:|---:|---|")
    for config in data["configs"]:
        if config["kind"] != "control":
            continue
        subset_count = len(config["subsets"]) if not config["use_original"] else 0
        flagged = "**YES**" if config["detection"]["detected"] else "no"
        lines.append(
            f"| `{config['id']}` | {config['font']} | {config['description']} | {subset_count} | "
            f"{config['detection']['candidates_tested']} | {config['detection']['witnesses']} | {flagged} |"
        )
    lines.append("")
    lines.append("## Pinned fonts")
    lines.append("")
    lines.append("| Key | File | SHA-256 | Bytes | License | Source |")
    lines.append("|---|---|---|---:|---|---|")
    for key, pin in data["meta"]["environment"]["fonts"].items():
        lines.append(
            f"| `{key}` | `{pin['filename']}` | `{pin['sha256']}` | {pin['bytes']} | {pin['license']} | "
            f"[noto-fonts @ {data['meta']['environment']['noto_fonts_commit'][:12]}]({pin['url']}) |"
        )
    lines.append("")
    lines.append("## Artifacts")
    lines.append("")
    lines.append("- `benchmark.json`: full machine-readable results, subset artifact hashes and headline witness glyph records.")
    lines.append("- `benchmark.csv`: one row per configuration.")
    lines.append("- `browser_validation.json`: Chromium width/bbox/pixel validation for all 30 broken probes and 12 selected controls.")
    lines.append("- `repros/*.html`: standalone HTML reproductions with embedded WOFF2 fonts and Chromium before/after screenshots.")
    lines.append("- `findings.md`: narrative findings, prior art and limitations (hand-written, numbers kept in sync with these artifacts).")
    lines.append("")
    lines.append("## Reproduction parameters")
    lines.append("")
    params = data["meta"].get("parameters", {})
    lines.append(
        f"`max_per_group={params.get('max_per_group')}`, `max_per_kind={params.get('max_per_kind')}`, "
        f"`include_within={params.get('include_within')}`, `minimize={params.get('minimize')}`; "
        "candidate sources: " + ", ".join(params.get("candidate_sources", [])) + "."
    )
    lines.append("")
    return "\n".join(lines)


def _csv_row(config: dict) -> list:
    detection = config["detection"]
    headline = config["headline_witness"]
    probe_diff = config["probe_check"]["diff"] if config["probe_check"] else None
    subsets = config["subsets"]
    return [
        config["id"],
        config["kind"],
        config["font"],
        ";".join(config["mechanisms"]),
        config["probe"] or "",
        "" if config["probe"] is None else str(probe_diff is not None).lower(),
        str(detection["detected"]).lower(),
        str(config["kind"] == "control" and detection["detected"]).lower(),
        len(subsets),
        sum(item["cmap_codepoints"] for item in subsets),
        sum(item["woff2_bytes"] for item in subsets),
        detection["candidates_tested"],
        detection["candidates_by_kind"].get("kern", 0),
        detection["candidates_by_kind"].get("mark", 0),
        detection["candidates_by_kind"].get("ligature", 0),
        detection["witnesses"],
        "" if headline is None else headline["kind"],
        "" if headline is None else headline["minimal_text"],
        "" if headline is None else headline["diff"]["advance_delta"],
        "" if headline is None else headline["diff"]["glyph_count_delta"],
        "" if headline is None else ";".join(headline["diff"]["fields_changed"]),
        "" if not probe_diff else probe_diff["advance_delta"],
        "" if not probe_diff else probe_diff["glyph_count_delta"],
        "" if not probe_diff else ";".join(probe_diff["fields_changed"]),
    ]


CSV_HEADER = [
    "config_id",
    "kind",
    "font",
    "mechanisms",
    "probe",
    "probe_confirmed",
    "detected",
    "false_positive",
    "subset_count",
    "subset_cmap_total",
    "total_woff2_bytes",
    "candidates_tested",
    "candidates_kern",
    "candidates_mark",
    "candidates_ligature",
    "witnesses",
    "headline_kind",
    "headline_text",
    "headline_advance_delta",
    "headline_glyph_count_delta",
    "headline_fields_changed",
    "probe_advance_delta",
    "probe_glyph_count_delta",
    "probe_fields_changed",
]


def write_benchmark_reports(run: BenchmarkRun, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    data = benchmark_to_json(run)
    json_path = out / "benchmark.json"
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    csv_path = out / "benchmark.csv"
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    for config in data["configs"]:
        writer.writerow(_csv_row(config))
    csv_path.write_text(buffer.getvalue(), encoding="utf-8")

    summary_path = out / "summary.md"
    summary_path.write_text(render_summary_md(run, data), encoding="utf-8")
    return {"json": json_path, "csv": csv_path, "summary": summary_path}


def write_repro_pages(
    run: BenchmarkRun,
    out_dir: str | Path,
    *,
    browser_report: dict | None = None,
    browser_cases: list | None = None,
    only: list[str] | None = None,
) -> list[Path]:
    """Write standalone HTML reproductions (with screenshots when available)."""
    out = Path(out_dir) / "repros"
    out.mkdir(parents=True, exist_ok=True)
    baseline_woff2 = {key: to_woff2_bytes(font.sfnt) for key, font in run.full_fonts.items()}
    browser_rows: dict[str, dict] = {}
    if browser_report:
        browser_rows = {row["case_id"]: row for row in browser_report.get("cases", [])}
    shots: dict[str, dict] = {}
    if browser_cases:
        shots = {case.case_id: case.screenshots for case in browser_cases if case.screenshots}
    written: list[Path] = []
    for repro in build_repro_specs(run):
        if only is not None and repro.config_id not in only:
            continue
        row = browser_rows.get(repro.case_id)
        shot = shots.get(repro.case_id)
        embedded_pngs = None
        if shot:
            embedded_pngs = {
                "baseline": "data:image/png;base64," + base64.b64encode(shot["baseline"]).decode("ascii"),
                "split": "data:image/png;base64," + base64.b64encode(shot["split"]).decode("ascii"),
            }
        page = build_repro_html(
            repro,
            baseline_woff2=baseline_woff2.get(repro.built.spec.font_key),
            browser_row=row,
            screenshots=embedded_pngs,
        )
        path = out / f"{repro.config_id}.html"
        path.write_text(page, encoding="utf-8")
        written.append(path)
    return written
