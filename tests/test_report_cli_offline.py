"""Offline tests for reporting, standalone repro HTML and CLI helpers."""

from __future__ import annotations

import base64
import csv
import json

from glyphseam import cli
from glyphseam.analysis import DetectionResult, Witness
from glyphseam.benchmark import BenchmarkRun, ConfigOutcome, build_repro_specs, environment_info
from glyphseam.report import render_summary_md, write_benchmark_reports
from glyphseam.repro import ReproSpec, build_repro_html, subset_labels
from glyphseam.shaping import ShapeGlyph, ShapingResult, compare_shapings
from glyphseam.subsets import CollectionSpec, SubsetSpec, build_collection


def _dummy_witness(text="AB", kind="kern", delta=-20):
    full = ShapingResult(text=text, direction="ltr", script="Latn", glyphs=(ShapeGlyph(1, 0, 600, 0, 0, 0),), advance=600)
    split = ShapingResult(
        text=text,
        direction="ltr",
        script="Latn",
        glyphs=(ShapeGlyph(2, 0, 600 + delta, 0, 0, 0),),
        advance=600 + delta,
    )
    diff = compare_shapings(full, split)
    assert diff is not None
    return Witness(
        original_text=text,
        minimal_text=text,
        kind=kind,
        mechanism="synthetic test",
        evidence={"value": delta},
        face_indices=(0, 1),
        face_ranges=("U+0041", "U+0042"),
        cross_subset=True,
        diff=diff,
        full=full,
        split=split,
        minimization_checks=1,
    )


def _fake_run(tmp_path, synthetic_loaded):
    split_spec = CollectionSpec(
        config_id="broken-synthetic",
        font_key="synthetic",
        subsets=(SubsetSpec("a", ((0x41, 0x41),)), SubsetSpec("rest", ((0, 0x40), (0x42, 0x10FFFF)))),
        kind="broken",
        description="A separated from B",
        probe="AB",
    )
    split_built = build_collection(split_spec, synthetic_loaded, "0" * 64, use_cache=False)
    control_spec = CollectionSpec(
        config_id="control-synthetic", font_key="synthetic", subsets=(), kind="control", use_original=True
    )
    control_built = build_collection(control_spec, synthetic_loaded, "0" * 64)
    witness = _dummy_witness()
    broken_outcome = ConfigOutcome(
        spec=split_spec,
        built=split_built,
        detection=DetectionResult(candidates_tested=2, candidates_by_kind={"kern": 2}, witnesses=[witness]),
        headline=witness,
    )
    control_outcome = ConfigOutcome(
        spec=control_spec,
        built=control_built,
        detection=DetectionResult(candidates_tested=1, candidates_by_kind={"kern": 1}, witnesses=[]),
    )
    environment = environment_info()
    environment["fonts"] = {
        "synthetic": {
            "title": "Synthetic",
            "filename": "synthetic.ttf",
            "sha256": "0" * 64,
            "bytes": 1,
            "license": "test",
            "url": "https://example.invalid/synthetic.ttf",
        }
    }
    return BenchmarkRun(
        environment=environment,
        full_fonts={"synthetic": synthetic_loaded},
        relations={},
        outcomes=[broken_outcome, control_outcome],
    )


def test_write_benchmark_reports_offline(monkeypatch, tmp_path, synthetic_loaded):
    monkeypatch.setenv("GLYPHSEAM_RUNTIME", str(tmp_path / "runtime"))
    run = _fake_run(tmp_path, synthetic_loaded)
    paths = write_benchmark_reports(run, tmp_path / "reports")
    data = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert data["summary"]["broken_total"] == 1 and data["summary"]["broken_detected"] == 1
    assert data["summary"]["controls_total"] == 1 and data["summary"]["controls_flagged"] == 0
    assert data["summary"]["false_positive_rate"] == 0.0
    assert len(data["configs"]) == 2
    broken = data["configs"][0]
    assert broken["kind"] == "broken" and broken["probe_check"]["text"] == "AB"
    assert broken["probe_check"]["diff"] is None  # synthetic font has no kerning; report records that honestly
    assert broken["headline_witness"]["minimal_text"] == "AB"
    assert [subset["name"] for subset in broken["subsets"]] == ["a", "rest"]
    assert data["configs"][1]["use_original"] is True and data["configs"][1]["subsets"] == []
    assert data["configs"][1]["headline_witness"] is None
    # CSV structure
    rows = list(csv.DictReader(paths["csv"].read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 2 and rows[0]["config_id"] == "broken-synthetic" and rows[0]["detected"] == "true"
    assert rows[1]["false_positive"] == "false" and rows[1]["probe"] == ""
    summary = paths["summary"].read_text(encoding="utf-8")
    assert "**1 / 1**" in summary and "**0 / 1**" in summary
    assert "broken-synthetic" in summary and "control-synthetic" in summary
    assert "W3C PFE reproduction" not in summary  # absent config in fake run
    # Rendering is deterministic.
    again = render_summary_md(run)
    assert again == summary


def test_repro_html_offline(synthetic_loaded, tmp_path):
    spec = CollectionSpec(config_id="control-synthetic", font_key="synthetic", subsets=(), kind="control", use_original=True)
    built = build_collection(spec, synthetic_loaded, "0" * 64)
    assert subset_labels(built) == ["original"]
    repro = ReproSpec(
        case_id="probe:demo",
        config_id="control-synthetic",
        title="Synthetic <demo>",
        description="A & B demo",
        text="A&B",
        built=built,
        full_font=synthetic_loaded,
    )
    html = build_repro_html(repro)
    assert html.startswith("<!doctype html>")
    assert "data:font/woff2;base64," in html
    assert 'font-family: "GlyphSeamFull"' in html and 'font-family: "GlyphSeamSplit"' in html
    assert "A&amp;B" in html and ">A&B<" not in html
    assert "Synthetic &lt;demo&gt;" in html
    assert "No shaping difference" in html
    assert "g0041" in html and "g0042" in html
    assert "src='http" not in html and "http://" not in html and "https://" not in html

    row = {
        "case_id": "probe:demo",
        "text": "A&B",
        "width_delta_px": 1.5,
        "browser_visible_difference": True,
        "deterministic": True,
        "pixel_diff_runs": [
            {"pixels_any": 12, "pixels_gt8": 3},
            {"pixels_any": 12, "pixels_gt8": 3},
            {"pixels_any": 12, "pixels_gt8": 3},
        ],
        "noise": {"pixel_noise_max": 0},
        "baseline": {"range_width_px_runs": [10.0, 10.0, 10.0]},
        "split": {"range_width_px_runs": [11.5, 11.5, 11.5]},
    }
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii")
    html2 = build_repro_html(
        repro,
        browser_row=row,
        screenshots={"baseline": "data:image/png;base64," + png, "split": "data:image/png;base64," + png},
    )
    assert "Chromium validation" in html2 and "data:image/png;base64," in html2
    assert "pixels_any=[12, 12, 12]" in html2 and "deterministic=True" in html2


def test_repro_specs_selection_live_ids(monkeypatch, tmp_path, synthetic_loaded):
    # build_repro_specs only selects the curated REPRO_CONFIG_IDS that exist in a run.
    monkeypatch.setenv("GLYPHSEAM_RUNTIME", str(tmp_path / "runtime"))
    run = _fake_run(tmp_path, synthetic_loaded)
    assert build_repro_specs(run) == []


def test_cli_parse_css_and_errors(tmp_path, capsys):
    css = tmp_path / "demo.css"
    css.write_text(
        '@font-face { font-family: "Demo"; src: url(demo.woff2); unicode-range: U+0041-005A, U+0301; }\n',
        encoding="utf-8",
    )
    assert cli.main(["parse-css", str(css), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["family"] == "Demo" and rows[0]["src"] == "demo.woff2"
    assert rows[0]["unicode_range"] == "U+0041-005A, U+0301" and rows[0]["order"] == 0

    assert cli.main(["parse-css", str(css)]) == 0
    text_out = capsys.readouterr().out
    assert "unicode-range=U+0041-005A, U+0301" in text_out

    bad = tmp_path / "bad.css"
    bad.write_text("@font-face { src: url(a.woff2); }", encoding="utf-8")
    assert cli.main(["parse-css", str(bad)]) == 2
    assert "missing font-family" in capsys.readouterr().err

    assert cli.main(["parse-css", str(tmp_path / "missing.css")]) == 2
    assert "error" in capsys.readouterr().err


def test_cli_repro_ids_and_help(capsys):
    assert cli.main(["repro-ids"]) == 0
    ids = capsys.readouterr().out.split()
    assert len(ids) == 10 and "broken-notosans-cyr-punct" in ids


def test_cli_fonts_fetch_action(monkeypatch, tmp_path, capsys):
    calls: dict = {}

    def fake_ensure_fonts(keys=None, download=True):
        calls["ensure_fonts"] = (keys, download)
        return {key: tmp_path / pin.filename for key, pin in cli.FONT_PINS.items()}

    def fake_ensure_font(key, download=True):
        calls["ensure_font"] = (key, download)
        return tmp_path / "OFL-Noto.txt"

    monkeypatch.setattr(cli, "ensure_fonts", fake_ensure_fonts)
    monkeypatch.setattr(cli, "ensure_font", fake_ensure_font)
    monkeypatch.setattr(cli, "fonts_dir", lambda: tmp_path)
    assert cli.main(["fonts", "fetch"]) == 0
    out = capsys.readouterr().out
    assert "noto-sans" in out and "license" in out
    assert calls["ensure_fonts"] == (None, True) and calls["ensure_font"] == ("ofl-noto", True)
    assert cli.main(["fonts", "--check"]) == 0
    assert calls["ensure_fonts"] == (None, False) and calls["ensure_font"] == ("ofl-noto", False)
    capsys.readouterr()
