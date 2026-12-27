"""Browser validation tests (require Playwright Chromium + DejaVu fonts)."""

from __future__ import annotations

import io

import pytest

from glyphseam.benchmark import CONTROL_TEXTS
from glyphseam.browser import BrowserCase, _pixel_diff, run_browser_validation
from glyphseam.fonts import FONT_PINS
from glyphseam.subsets import build_collection

pytestmark = pytest.mark.browser


def _png(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_pixel_diff_helper():
    from PIL import Image

    white = Image.new("RGB", (4, 4), (255, 255, 255))
    black = Image.new("RGB", (4, 4), (0, 0, 0))
    assert _pixel_diff(_png(white), _png(white)) == {
        "pixels_any": 0,
        "pixels_gt8": 0,
        "max_diff": 0,
        "fraction_any": 0.0,
        "bbox": None,
    }
    slightly = Image.new("RGB", (4, 4), (250, 250, 250))
    subtle = _pixel_diff(_png(white), _png(slightly))
    assert subtle["pixels_any"] == 16 and subtle["pixels_gt8"] == 0 and subtle["max_diff"] == 5
    assert subtle["fraction_any"] == 1.0 and subtle["bbox"] == [0, 0, 4, 4]
    diff = _pixel_diff(_png(white), _png(black))
    assert diff["pixels_any"] == 16 and diff["pixels_gt8"] == 16 and diff["max_diff"] == 255
    other_size = _pixel_diff(_png(white), _png(Image.new("RGB", (2, 2), (255, 255, 255))))
    assert "size_mismatch" in other_size


def _build_case(pinned, bench_specs, case_id, config_id, kind, text):
    spec = bench_specs[config_id]
    built = build_collection(spec, pinned["fonts"][spec.font_key], FONT_PINS[spec.font_key].sha256)
    return BrowserCase(
        case_id=case_id,
        config_id=config_id,
        kind=kind,
        text=text,
        built=built,
        full_font=pinned["fonts"][spec.font_key],
    )


def test_browser_validation_small_live(pinned, bench_specs):
    cases = [
        _build_case(pinned, bench_specs, "probe:broken-notosans-cyr-punct", "broken-notosans-cyr-punct", "broken", "Р."),
        _build_case(pinned, bench_specs, "probe:broken-arabic-lam-alef", "broken-arabic-lam-alef", "broken", "لا"),
        _build_case(
            pinned,
            bench_specs,
            "probe:broken-deva-consonants-vs-marks",
            "broken-deva-consonants-vs-marks",
            "broken",
            "क\u0941",
        ),
        _build_case(
            pinned,
            bench_specs,
            "control:control-notosans-single-subset-all",
            "control-notosans-single-subset-all",
            "control",
            CONTROL_TEXTS["noto-sans"],
        ),
    ]
    report = run_browser_validation(cases, repeats=2, capture_screenshots=False)
    browser = report["browser"]
    assert browser["engine"] == "chromium" and browser["headless"] is True
    assert browser["version"].split(".")[0].isdigit() and browser["fontconfig"] == "dejavu-only"
    assert browser["rendering"].startswith("software")
    summary = report["summary"]
    assert summary["cases"] == 4
    assert summary["broken_cases"] == 3 and summary["broken_browser_visible"] == 3
    assert summary["control_cases"] == 1 and summary["control_false_positives"] == 0
    assert summary["deterministic_cases"] == 4 and summary["pixel_noise_max"] == 0
    rows = {row["config_id"]: row for row in report["cases"]}
    cyr = rows["broken-notosans-cyr-punct"]
    assert cyr["deterministic"] and cyr["browser_visible_difference"]
    assert abs(cyr["width_delta_px"] - 9.359375) < 0.01 and cyr["width_changed"] and cyr["pixels_changed"]
    assert cyr["harfbuzz"]["advance_delta"] == 130
    assert cyr["pixel_diff_runs"][0]["pixels_any"] > 0 and cyr["noise"]["pixel_noise_max"] == 0
    assert len(cyr["baseline"]["range_width_px_runs"]) == 2 and len(set(cyr["baseline"]["range_width_px_runs"])) == 1

    arabic = rows["broken-arabic-lam-alef"]
    assert arabic["browser_visible_difference"] and arabic["width_delta_px"] < -1.0
    assert arabic["pixel_diff_runs"][0]["pixels_gt8"] > 100

    deva = rows["broken-deva-consonants-vs-marks"]
    assert deva["browser_visible_difference"] and deva["deterministic"]
    assert deva["pixel_diff_runs"][0]["pixels_gt8"] > 100

    control = rows["control-notosans-single-subset-all"]
    assert control["kind"] == "control" and not control["browser_visible_difference"]
    assert control["width_delta_px"] == 0.0 and control["bbox_delta_px"]["rangeWidth"] == 0.0
    assert [item["pixels_any"] for item in control["pixel_diff_runs"]] == [0, 0]
    assert control["deterministic"] and control["noise"]["pixel_noise_max"] == 0
    assert not control["font_load_errors"]
