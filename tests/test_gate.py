"""Offline tests for the pre-registered gate check (experiments/check_gate.py)."""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORTS = REPO_ROOT / "reports"


def _load_check_gate():
    spec = importlib.util.spec_from_file_location("glyphseam_check_gate", REPO_ROOT / "experiments" / "check_gate.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


check_gate = _load_check_gate()


def _load_reports() -> tuple[dict, dict, dict]:
    return (
        json.loads((REPORTS / "benchmark.json").read_text(encoding="utf-8")),
        json.loads((REPORTS / "browser_validation.json").read_text(encoding="utf-8")),
        json.loads((REPORTS / "prior_art.json").read_text(encoding="utf-8")),
    )


def _write_reports(directory: Path, benchmark: dict, browser: dict, prior_art: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "benchmark.json").write_text(json.dumps(benchmark, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (directory / "browser_validation.json").write_text(json.dumps(browser, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (directory / "prior_art.json").write_text(json.dumps(prior_art, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return directory


def _by_id(result: dict, key: str, section: str) -> dict:
    items = result[section]
    return next(item for item in items if item["id"] == key)


def test_checked_in_gate_is_consistent_and_passes(tmp_path):
    checked = json.loads((REPORTS / "gate.json").read_text(encoding="utf-8"))
    recomputed = check_gate.evaluate_gate(REPORTS)
    assert recomputed == checked
    assert recomputed["gate_passed"] is True
    assert recomputed["all_success_passed"] is True and recomputed["kill_triggered"] is False
    assert [item["id"] for item in recomputed["criteria"]] == ["S1", "S2", "S3", "S4"]
    assert [item["id"] for item in recomputed["kill_criteria"]] == ["K1", "K2", "K3"]
    assert all(item["passed"] for item in recomputed["criteria"])
    assert not any(item["triggered"] for item in recomputed["kill_criteria"])
    # Observed values are real evidence, not placeholder constants.
    assert _by_id(recomputed, "S2", "criteria")["observed"]["broken_detected"] == 30
    assert _by_id(recomputed, "S3", "criteria")["observed"]["confirmed_regressions"] == 30
    assert _by_id(recomputed, "S4", "criteria")["observed"]["harfbuzz_controls_flagged"] == 0
    for filename, meta in recomputed["evidence"].items():
        assert (REPORTS / filename).is_file() and len(meta["sha256"]) == 64

    # CLI writes gate.json into the target directory and exits 0.
    target = tmp_path / "reports"
    target.mkdir()
    for filename in ("benchmark.json", "browser_validation.json", "prior_art.json"):
        shutil.copy2(REPORTS / filename, target / filename)
    assert check_gate.main(["--reports-dir", str(target), "--quiet"]) == 0
    assert json.loads((target / "gate.json").read_text(encoding="utf-8")) == recomputed


def test_gate_fails_when_detection_or_controls_degrade(tmp_path):
    benchmark, browser, prior_art = _load_reports()

    # S2 failure: only 26 of 30 broken configurations detected.
    bench_s2 = copy.deepcopy(benchmark)
    bench_s2["summary"]["broken_detected"] = 26
    bench_s2["summary"]["broken_detection_rate"] = 26 / 30
    bench_s2["summary"]["missed_broken"] = [c["id"] for c in bench_s2["configs"][:4]]
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "s2", bench_s2, browser, prior_art))
    assert not _by_id(result, "S2", "criteria")["passed"]
    assert result["gate_passed"] is False

    # S4 failure: two controls flagged in HarfBuzz.
    bench_s4 = copy.deepcopy(benchmark)
    bench_s4["summary"]["controls_flagged"] = 2
    bench_s4["summary"]["false_positive_rate"] = 2 / bench_s4["summary"]["controls_total"]
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "s4hb", bench_s4, browser, prior_art))
    assert not _by_id(result, "S4", "criteria")["passed"] and result["gate_passed"] is False

    # S4 failure from browser controls only.
    browser_s4 = copy.deepcopy(browser)
    browser_s4["summary"]["control_false_positives"] = 1  # 1/12 = 8.3% >= 5%
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "s4br", benchmark, browser_s4, prior_art))
    assert not _by_id(result, "S4", "criteria")["passed"] and result["gate_passed"] is False


def test_gate_fails_s1_s3_and_triggers_kill_criteria(tmp_path):
    benchmark, browser, prior_art = _load_reports()

    # S1 failure: W3C kerning delta below threshold.
    bench_s1 = copy.deepcopy(benchmark)
    bench_s1["w3c_pfe_reproduction"]["examples"][0]["advance_delta_units"] = 0
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "s1", bench_s1, browser, prior_art))
    assert not _by_id(result, "S1", "criteria")["passed"] and not result["gate_passed"]

    # S3 failure: only 4 confirmed browser regressions.
    browser_s3 = copy.deepcopy(browser)
    shown = 0
    for row in browser_s3["cases"]:
        if row["kind"] == "broken":
            shown += 1
            if shown > 4:
                row["browser_visible_difference"] = False
    browser_s3["summary"]["broken_browser_visible"] = 4
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "s3", benchmark, browser_s3, prior_art))
    assert not _by_id(result, "S3", "criteria")["passed"]
    # With only 4 confirmed examples K2 ("fewer than two" is not yet hit) stays false, S3 fails on its own.
    assert not _by_id(result, "K2", "kill_criteria")["triggered"] and not result["gate_passed"]

    # K1 trigger: repeat pixel noise > 0 and non-deterministic cases.
    browser_k1 = copy.deepcopy(browser)
    browser_k1["summary"]["pixel_noise_max"] = 3
    browser_k1["summary"]["deterministic_cases"] = 40
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "k1", benchmark, browser_k1, prior_art))
    assert _by_id(result, "K1", "kill_criteria")["triggered"] is True
    assert result["kill_triggered"] is True and result["gate_passed"] is False

    # K2 trigger: fewer than 50 evaluated configurations.
    bench_k2 = copy.deepcopy(benchmark)
    bench_k2["configs"] = bench_k2["configs"][:45]
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "k2", bench_k2, browser, prior_art))
    assert _by_id(result, "K2", "kill_criteria")["triggered"] is True and result["gate_passed"] is False

    # K3 trigger: a reviewed tool claims both wedge capabilities.
    prior_k3 = copy.deepcopy(prior_art)
    prior_k3["tools"][0]["generates_boundary_sensitive_strings"] = True
    prior_k3["tools"][0]["verifies_deployed_css_collections_in_browsers"] = True
    result = check_gate.evaluate_gate(_write_reports(tmp_path / "k3", benchmark, browser, prior_k3))
    k3 = _by_id(result, "K3", "kill_criteria")
    assert k3["triggered"] is True and k3["observed"]["covering_tools"]
    assert result["kill_triggered"] is True and result["gate_passed"] is False


def test_gate_cli_reports_missing_evidence(tmp_path, capsys):
    assert check_gate.main(["--reports-dir", str(tmp_path / "empty"), "--quiet"]) == 2
    assert "required gate evidence is missing" in capsys.readouterr().err
    with pytest.raises(FileNotFoundError):
        check_gate.evaluate_gate(tmp_path / "empty")
