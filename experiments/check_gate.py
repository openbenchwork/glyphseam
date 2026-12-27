#!/usr/bin/env python3
"""Evaluate the pre-registered GlyphSeam gate from checked-in evidence.

Reads reports/benchmark.json, reports/browser_validation.json and
reports/prior_art.json, computes every success and kill criterion from those
artifacts, and writes reports/gate.json.  Observed values are never
hardcoded; thresholds are the ones documented in GATE.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

THRESHOLDS = {
    "S1": {
        "ru_min_advance_delta_units": 100,
        "g_min_advance_delta_units": 50,
        "browser_min_width_delta_px": 5.0,
        "required_fields_changed": ["x_advance"],
    },
    "S2": {
        "expected_broken_total": 30,
        "min_detection_rate": 0.90,
        "required_probes_confirmed": 30,
    },
    "S3": {
        "min_confirmed_regressions": 5,
        "min_distinct_font_families": 3,
    },
    "S4": {
        "max_false_positive_rate_exclusive": 0.05,
        "expected_hb_controls": 30,
        "min_browser_controls": 10,
    },
    "K1": {"max_repeat_pixel_noise": 0},
    "K2": {"min_evaluated_configs": 50, "min_confirmed_regressions": 2},
    "K3": {"max_tools_covering_both_capabilities": 0},
}

EVIDENCE_FILES = ("benchmark.json", "browser_validation.json", "prior_art.json")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(reports_dir: Path, filename: str) -> dict:
    path = reports_dir / filename
    if not path.is_file():
        raise FileNotFoundError(f"required gate evidence is missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _criterion(cid: str, description: str, threshold: str, observed: dict, passed: bool) -> dict:
    return {
        "id": cid,
        "description": description,
        "threshold": threshold,
        "observed": observed,
        "passed": bool(passed),
    }


def _kill(cid: str, description: str, observed: dict, triggered: bool) -> dict:
    return {
        "id": cid,
        "description": description,
        "observed": observed,
        "triggered": bool(triggered),
    }


def evaluate_gate(reports_dir: str | Path = PROJECT_ROOT / "reports") -> dict:
    reports = Path(reports_dir)
    benchmark = _load(reports, "benchmark.json")
    browser = _load(reports, "browser_validation.json")
    prior_art = _load(reports, "prior_art.json")

    summary = benchmark["summary"]
    browser_summary = browser["summary"]
    configs_by_id = {config["id"]: config for config in benchmark["configs"]}
    browser_by_id = {row["case_id"]: row for row in browser["cases"]}

    # ---- S1: W3C PFE cross-subset Cyrillic + period kerning reproduction ----
    s1_threshold = THRESHOLDS["S1"]
    w3c = benchmark.get("w3c_pfe_reproduction", {})
    examples = {item["text"]: item for item in w3c.get("examples", [])}
    ru = examples.get("Р.")
    ghe = examples.get("Г.")
    cyr_browser = browser_by_id.get(f"probe:{w3c.get('config_id', 'broken-notosans-cyr-punct')}")
    ru_delta = None if ru is None else ru.get("advance_delta_units")
    ghe_delta = None if ghe is None else ghe.get("advance_delta_units")
    ru_fields = [] if ru is None else list(ru.get("fields_changed", []))
    ghe_fields = [] if ghe is None else list(ghe.get("fields_changed", []))
    browser_width_delta = None if cyr_browser is None else cyr_browser.get("width_delta_px")
    browser_noise = None if cyr_browser is None else cyr_browser["noise"]["pixel_noise_max"]
    s1_passed = (
        ru_delta is not None
        and ghe_delta is not None
        and browser_width_delta is not None
        and browser_noise is not None
        and ru_delta >= s1_threshold["ru_min_advance_delta_units"]
        and ghe_delta >= s1_threshold["g_min_advance_delta_units"]
        and ru_fields == s1_threshold["required_fields_changed"]
        and ghe_fields == s1_threshold["required_fields_changed"]
        and cyr_browser is not None
        and cyr_browser.get("deterministic") is True
        and cyr_browser.get("width_changed") is True
        and cyr_browser.get("browser_visible_difference") is True
        and browser_noise <= THRESHOLDS["K1"]["max_repeat_pixel_noise"]
        and browser_width_delta >= s1_threshold["browser_min_width_delta_px"]
    )
    criteria = [
        _criterion(
            "S1",
            "Reproduce the W3C PFE cross-subset Cyrillic+period kerning example (HarfBuzz and Chromium).",
            (
                f"Noto Sans broken-notosans-cyr-punct: HarfBuzz advance delta >= {s1_threshold['ru_min_advance_delta_units']} units for Р. "
                f"and >= {s1_threshold['g_min_advance_delta_units']} for Г., changed fields == ['x_advance']; "
                f"deterministic Chromium width delta >= {s1_threshold['browser_min_width_delta_px']} px with zero pixel noise."
            ),
            {
                "config_id": w3c.get("config_id"),
                "harfbuzz_advance_delta_units": {"Р.": ru_delta, "Г.": ghe_delta},
                "harfbuzz_fields_changed": {"Р.": ru_fields, "Г.": ghe_fields},
                "browser_width_delta_px": browser_width_delta,
                "browser_pixel_noise_max": browser_noise,
                "browser_deterministic": None if cyr_browser is None else cyr_browser.get("deterministic"),
                "browser_width_changed": None if cyr_browser is None else cyr_browser.get("width_changed"),
            },
            s1_passed,
        )
    ]

    # ---- S2: detect >= 90% of 30 deliberately broken configurations ----
    s2_threshold = THRESHOLDS["S2"]
    broken_total = summary["broken_total"]
    broken_detected = summary["broken_detected"]
    detection_rate = summary["broken_detection_rate"]
    probes_confirmed = summary["broken_probes_confirmed"]
    invalid_probes = list(summary.get("broken_invalid_probes", []))
    s2_passed = (
        broken_total == s2_threshold["expected_broken_total"]
        and detection_rate >= s2_threshold["min_detection_rate"]
        and probes_confirmed == s2_threshold["required_probes_confirmed"]
        and not invalid_probes
        and broken_detected == int(round(detection_rate * broken_total))
    )
    criteria.append(
        _criterion(
            "S2",
            "Detect at least 90% of 30 deliberately broken configurations with all construction probes confirmed.",
            (
                f"broken_total == {s2_threshold['expected_broken_total']}, detection rate >= {s2_threshold['min_detection_rate']:.2f}, "
                f"probes confirmed == {s2_threshold['required_probes_confirmed']}, no invalid probes."
            ),
            {
                "broken_total": broken_total,
                "broken_detected": broken_detected,
                "detection_rate": detection_rate,
                "probes_confirmed": probes_confirmed,
                "invalid_probes": invalid_probes,
                "missed": list(summary.get("missed_broken", [])),
            },
            s2_passed,
        )
    )

    # ---- S3: >= 5 confirmed regressions across >= 3 published font families ----
    s3_threshold = THRESHOLDS["S3"]
    confirmed: list[dict] = []
    for row in browser["cases"]:
        if row.get("kind") != "broken":
            continue
        if not row.get("browser_visible_difference") or not row.get("deterministic"):
            continue
        if row["noise"]["pixel_noise_max"] != THRESHOLDS["K1"]["max_repeat_pixel_noise"]:
            continue
        if not row.get("harfbuzz"):
            continue
        config = configs_by_id.get(row["config_id"])
        if config is None:
            continue
        confirmed.append(
            {
                "case_id": row["case_id"],
                "config_id": row["config_id"],
                "font": config["font"],
                "browser_width_delta_px": row.get("width_delta_px"),
                "pixel_diff_any": row["pixel_diff_runs"][0].get("pixels_any"),
            }
        )
    confirmed_fonts = sorted({item["font"] for item in confirmed})
    confirmed_count = len(confirmed)
    s3_passed = (
        confirmed_count >= s3_threshold["min_confirmed_regressions"]
        and len(confirmed_fonts) >= s3_threshold["min_distinct_font_families"]
    )
    criteria.append(
        _criterion(
            "S3",
            (
                "Confirm at least five HarfBuzz + deterministic Chromium regressions across at least three distinct "
                "published pinned font families (generated split collections; not third-party deployed-site bugs)."
            ),
            (
                f"confirmed_regressions >= {s3_threshold['min_confirmed_regressions']} and "
                f"distinct_font_families >= {s3_threshold['min_distinct_font_families']}."
            ),
            {
                "confirmed_regressions": confirmed_count,
                "distinct_font_families": len(confirmed_fonts),
                "fonts": confirmed_fonts,
                "confirmed_config_ids": [item["config_id"] for item in confirmed],
            },
            s3_passed,
        )
    )

    # ---- S4: false positives < 5% on intact controls ----
    s4_threshold = THRESHOLDS["S4"]
    hb_controls_total = summary["controls_total"]
    hb_controls_flagged = summary["controls_flagged"]
    hb_fp_rate = summary["false_positive_rate"]
    browser_controls = browser_summary["control_cases"]
    browser_controls_flagged = browser_summary["control_false_positives"]
    browser_fp_rate = browser_controls_flagged / browser_controls if browser_controls else None
    max_fp = s4_threshold["max_false_positive_rate_exclusive"]
    s4_passed = (
        hb_controls_total == s4_threshold["expected_hb_controls"]
        and hb_fp_rate < max_fp
        and browser_controls >= s4_threshold["min_browser_controls"]
        and browser_fp_rate is not None
        and browser_fp_rate < max_fp
    )
    criteria.append(
        _criterion(
            "S4",
            "Keep false positives under 5% on intact controls (HarfBuzz benchmark and Chromium validation).",
            (
                f"Hb controls total == {s4_threshold['expected_hb_controls']} with flagged/total < {max_fp}; "
                f"browser controls >= {s4_threshold['min_browser_controls']} with flagged/total < {max_fp}."
            ),
            {
                "harfbuzz_controls_total": hb_controls_total,
                "harfbuzz_controls_flagged": hb_controls_flagged,
                "harfbuzz_false_positive_rate": hb_fp_rate,
                "harfbuzz_false_positive_ids": list(summary.get("false_positive_ids", [])),
                "browser_controls_total": browser_controls,
                "browser_controls_flagged": browser_controls_flagged,
                "browser_false_positive_rate": browser_fp_rate,
            },
            s4_passed,
        )
    )

    # ---- Kill criteria ----
    k1_cases = browser_summary["cases"]
    k1_deterministic = browser_summary["deterministic_cases"]
    k1_noise = browser_summary["pixel_noise_max"]
    k1_triggered = (
        k1_cases == 0
        or k1_noise > THRESHOLDS["K1"]["max_repeat_pixel_noise"]
        or k1_deterministic < k1_cases
    )
    kill_criteria = [
        _kill(
            "K1",
            "Browser rasterization noise prevents repeatable identification of real shaping differences.",
            {
                "browser_cases": k1_cases,
                "deterministic_cases": k1_deterministic,
                "pixel_noise_max": k1_noise,
                "broken_browser_visible": browser_summary["broken_browser_visible"],
            },
            k1_triggered,
        )
    ]

    evaluated_configs = len(benchmark["configs"])
    k2_triggered = (
        evaluated_configs < THRESHOLDS["K2"]["min_evaluated_configs"]
        or confirmed_count < THRESHOLDS["K2"]["min_confirmed_regressions"]
    )
    kill_criteria.append(
        _kill(
            "K2",
            (
                "Fewer than two meaningful deployed-collection examples (generated split collections with deterministic "
                "Chromium-visible regressions) from at least 50 evaluated configurations."
            ),
            {
                "evaluated_configs": evaluated_configs,
                "confirmed_browser_visible_regressions": confirmed_count,
            },
            k2_triggered,
        )
    )

    tools = prior_art["tools"]
    covering = [
        tool["name"]
        for tool in tools
        if tool.get("generates_boundary_sensitive_strings") is True
        and tool.get("verifies_deployed_css_collections_in_browsers") is True
    ]
    k3_triggered = len(covering) > THRESHOLDS["K3"]["max_tools_covering_both_capabilities"]
    kill_criteria.append(
        _kill(
            "K3",
            "An existing general-purpose tool already generates boundary-sensitive strings and verifies deployed CSS collections in browsers.",
            {
                "tools_reviewed": len(tools),
                "covering_tools": covering,
                "review_type": prior_art.get("review_type"),
                "reviewed_on": prior_art.get("reviewed_on"),
                "caveat": "Bounded review, not a systematic search; absence of a covering tool is not proof of nonexistence.",
            },
            k3_triggered,
        )
    )

    all_success_passed = all(item["passed"] for item in criteria)
    kill_triggered = any(item["triggered"] for item in kill_criteria)
    gate_passed = all_success_passed and not kill_triggered

    evidence = {}
    for filename in EVIDENCE_FILES:
        path = reports / filename
        evidence[filename] = {"sha256": _sha256(path), "bytes": path.stat().st_size}
    return {
        "project": "glyphseam",
        "gate_version": "1",
        "evidence": evidence,
        "thresholds": THRESHOLDS,
        "criteria": criteria,
        "kill_criteria": kill_criteria,
        "all_success_passed": all_success_passed,
        "kill_triggered": kill_triggered,
        "gate_passed": gate_passed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reports-dir", default=str(PROJECT_ROOT / "reports"), help="directory containing benchmark.json, browser_validation.json, prior_art.json")
    parser.add_argument("--output", default=None, help="path for gate.json (default: <reports-dir>/gate.json)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    reports = Path(args.reports_dir)
    try:
        result = evaluate_gate(reports)
    except (FileNotFoundError, KeyError, json.JSONDecodeError, TypeError) as exc:
        print(f"glyphseam gate: error: {exc}", file=sys.stderr)
        return 2
    output = Path(args.output) if args.output else reports / "gate.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.quiet:
        for item in result["criteria"]:
            print(f"{item['id']} {'PASS' if item['passed'] else 'FAIL'}: {item['description']}")
            print(f"   threshold: {item['threshold']}")
            print(f"   observed:  {json.dumps(item['observed'], ensure_ascii=False)}")
        for item in result["kill_criteria"]:
            print(f"{item['id']} {'TRIGGERED' if item['triggered'] else 'not triggered'}: {item['description']}")
            print(f"   observed:  {json.dumps(item['observed'], ensure_ascii=False)}")
        print(
            f"all_success_passed={result['all_success_passed']} kill_triggered={result['kill_triggered']} "
            f"gate_passed={result['gate_passed']} -> {output}"
        )
    return 0 if result["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
