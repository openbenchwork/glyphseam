"""Live tests against pinned fonts, fontTools subsetting and HarfBuzz shaping."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from glyphseam import cli
from glyphseam.analysis import minimize_sequence, shape_and_compare
from glyphseam.benchmark import (
    CONTROL_TEXTS,
    build_browser_cases,
    w3c_pfe_reproduction,
)
from glyphseam.fontio import load_font_file
from glyphseam.fonts import FONT_PINS
from glyphseam.report import write_benchmark_reports
from glyphseam.repro import ReproSpec, build_repro_html, subset_labels
from glyphseam.shaping import shape_text
from glyphseam.subsets import build_collection, materialize_subset

pytestmark = pytest.mark.live
REPO_ROOT = Path(__file__).resolve().parents[1]


def _built(pinned, bench_specs, config_id):
    spec = bench_specs[config_id]
    return spec, build_collection(spec, pinned["fonts"][spec.font_key], FONT_PINS[spec.font_key].sha256)


def _mark_pairs(relations, rule_kind=None):
    return {
        (anchor, mark)
        for kind, anchor, mark, _rule in relations.iter_mark_pairs()
        if rule_kind is None or kind == rule_kind
    }


def test_pinned_fonts_verified_and_cmaps(pinned):
    expected_cmaps = {"noto-sans": 2840, "noto-sans-arabic": 1161, "noto-sans-devanagari": 272}
    for key, path in pinned["paths"].items():
        pin = FONT_PINS[key]
        data = path.read_bytes()
        assert len(data) == pin.size
        assert hashlib.sha256(data).hexdigest() == pin.sha256
        font = pinned["fonts"][key]
        assert len(font.cmap) == expected_cmaps[key]
        assert "fvar" not in font.ttf  # static fonts only
        assert int(font.ttf["head"].unitsPerEm) == 1000
    assert all(ord(ch) in pinned["fonts"]["noto-sans"].cmap for ch in "Р.ГATo")
    assert all(ord(ch) in pinned["fonts"]["noto-sans-arabic"].cmap for ch in "لا به\u064e٨٧")
    assert all(ord(ch) in pinned["fonts"]["noto-sans-devanagari"].cmap for ch in "क्षक\u0941\u093c")
    ofl = REPO_ROOT / "licenses" / "OFL-Noto.txt"
    assert ofl.is_file() and "SIL OPEN FONT LICENSE" in ofl.read_text(encoding="utf-8")
    assert "Copyright" in ofl.read_text(encoding="utf-8")


def test_relations_known_pairs_and_rules(pinned):
    relations = pinned["relations"]
    sans = relations["noto-sans"]
    # Noto Sans: 35k+ PairPos pairs (including placement pairs), ligatures, mark rules.
    assert len(sans.kern) >= 30_000
    assert len(sans.ligatures) >= 190
    assert sans.counts()["mark_rules"] >= 5 and sans.counts()["mark_pairs"] >= 400_000
    assert sans.kern[("Р", ".")].value == -130 and sans.kern[("Р", ".")].field == "XAdvance (1)"
    assert sans.kern[("T", "o")].value == -70
    assert sans.kern[("A", '"')].value == -70
    assert sans.kern[("T", "-")].value == -40
    assert sans.kern[("Γ", ",")].value == -80
    assert sans.ligatures["fi"].features == ("liga",) and sans.ligatures["ffi"].ligature_glyph == "f_f_i"
    assert sans.ligatures["A\u0328"].features == ("ccmp",) and sans.ligatures["A\u0328"].ligature_glyph == "Aogonek"
    sans_marks = _mark_pairs(sans, "mark-base")
    assert ("q", "\u0301") in sans_marks and ("A", "\u0328") in sans_marks
    assert any(kind == "mark-mark" for kind, _a, _m, _r in sans.iter_mark_pairs())

    arabic = relations["noto-sans-arabic"]
    assert len(arabic.kern) >= 90 and arabic.kern[("٨", "٧")].value == -40
    assert arabic.kern[("٤", "٦")].value == -45
    for text in ("لا", "لأ", "لإ", "لآ", "لى"):
        assert text in arabic.ligatures and "rlig" in arabic.ligatures[text].features
    assert "\u064b\u0651" in arabic.ligatures  # mark ccmp ligature (fathatan + shadda)
    arabic_marks = _mark_pairs(arabic, "mark-base")
    assert ("ب", "\u064e") in arabic_marks and ("\u0644", "\u064e") in arabic_marks
    assert ("\u0651", "\u064e") in _mark_pairs(arabic, "mark-mark")  # shadda anchor + fatha mark

    deva = relations["noto-sans-devanagari"]
    assert len(deva.ligatures) >= 270
    assert deva.ligatures["क्ष"].ligature_glyph == "kassadeva" and "akhn" in deva.ligatures["क्ष"].features
    assert deva.ligatures["क्र"].ligature_glyph == "karadeva"
    assert deva.ligatures["क़"].ligature_glyph == "qadeva" and "nukt" in deva.ligatures["क़"].features
    deva_marks = _mark_pairs(deva, "mark-base")
    assert ("क", "\u0941") in deva_marks and ("क", "\u0902") in deva_marks
    assert deva.mark_rules and deva.counts()["mark_pairs"] >= 1000


def test_subset_deterministic_gids_and_within_subset_shaping(pinned, tmp_path):
    full = pinned["fonts"]["noto-sans"]
    pin = FONT_PINS["noto-sans"]
    ranges = [(0x54, 0x54), (0x6F, 0x6F)]  # T and o
    first = materialize_subset(full, "noto-sans", pin.sha256, ranges, use_cache=False, cache_root=tmp_path / "c1")
    second = materialize_subset(full, "noto-sans", pin.sha256, ranges, use_cache=False, cache_root=tmp_path / "c2")
    assert first.ttf_sha256 == second.ttf_sha256 and first.woff2_sha256 == second.woff2_sha256
    assert first.woff2_size == second.woff2_size < 20_000
    subset = load_font_file(first.woff2_path)
    assert 0x54 in subset.cmap and 0x6F in subset.cmap and 0x420 not in subset.cmap
    # GID preservation: same-run "To" shapes identically to the full font (kerning preserved).
    full_to = shape_text(full, "To")
    subset_to = shape_text(subset, "To")
    assert subset_to == full_to
    assert full_to.advance == 486 + 605 == 1091  # T is kerned from 556 to 486 units against o
    assert shape_text(full, "T").advance == 556
    # Cyrillic + period subset preserves GIDs comparable to the full font.
    cyr_ranges = [(0x0400, 0x052F), (0x2E, 0x2E)]
    art = materialize_subset(full, "noto-sans", pin.sha256, cyr_ranges, use_cache=False, cache_root=tmp_path / "c3")
    cyr_subset = load_font_file(art.woff2_path)
    full_ru = shape_text(full, "Р.")
    subset_ru = shape_text(cyr_subset, "Р.")
    assert subset_ru == full_ru
    assert [full.glyph_name(g.gid) for g in subset_ru.glyphs] == ["uni0420", "period"]
    assert full_ru.advance == 475 + 268


def test_w3c_cyrillic_period_repro_live(pinned, bench_specs):
    spec, built = _built(pinned, bench_specs, "broken-notosans-cyr-punct")
    full_font = pinned["fonts"]["noto-sans"]
    assert [subset.name for subset in spec.subsets] == ["rest", "cyrillic"]
    full, split, diff = shape_and_compare(full_font, built.collection, "Р.")
    assert diff is not None
    assert full.advance == 743 and split.advance == 873 and diff.advance_delta == 130
    assert diff.glyph_count_delta == 0 and diff.fields_changed == ("x_advance",)
    assert built.collection.face_indices("Р.") == (1, 0)  # Cyrillic subset then rest subset
    assert [run.face_index for run in split.runs] == [1, 0] and [run.text for run in split.runs] == ["Р", "."]
    _, _, diff_g = shape_and_compare(full_font, built.collection, "Г.")
    assert diff is not None and diff_g is not None and diff_g.advance_delta == 60
    _, _, diff_te = shape_and_compare(full_font, built.collection, "Т.")
    assert diff_te is not None and diff_te.advance_delta == 60


def test_live_split_shaping_mechanisms(pinned, bench_specs):
    sans = pinned["fonts"]["noto-sans"]
    arabic = pinned["fonts"]["noto-sans-arabic"]
    deva = pinned["fonts"]["noto-sans-devanagari"]

    # Latin fi ligature: full = one glyph; split = f run + i run (same advance).
    _, built = _built(pinned, bench_specs, "broken-notosans-f-ligatures")
    full, split, diff = shape_and_compare(sans, built.collection, "fi")
    assert diff is not None and diff.glyph_count_delta == 1 and diff.advance_delta == 0
    assert len(full.glyphs) == 1 and [sans.glyph_name(g.gid) for g in full.glyphs] == ["fi"]
    assert "gid" in diff.fields_changed and "glyph_count" in diff.fields_changed
    minimal, _, _, minimal_diff, _ = minimize_sequence(sans, built.collection, "ffi")
    assert minimal == "fi" and minimal_diff is not None

    # Latin marks: mark offset lost and cluster order changes; ccmp composition breaks.
    _, built = _built(pinned, bench_specs, "broken-notosans-latin-marks")
    full, split, diff = shape_and_compare(sans, built.collection, "q\u0301")
    assert diff is not None and diff.advance_delta == 0 and diff.glyph_count_delta == 0
    assert "x_offset" in diff.fields_changed and "cluster" in diff.fields_changed
    # The acute mark is now a separate run: same glyph ID, but cluster 0 -> 1 and offset -35 -> 0.
    assert full.glyphs[1].gid == split.glyphs[1].gid
    assert sans.glyph_name(full.glyphs[1].gid) == "acutecomb"
    assert full.glyphs[1].x_offset == -35 and split.glyphs[1].x_offset == 0
    assert full.glyphs[1].cluster == 0 and split.glyphs[1].cluster == 1
    _, _, diff_ccmp = shape_and_compare(sans, built.collection, "A\u0328")
    assert diff_ccmp is not None and diff_ccmp.glyph_count_delta == 1

    # Arabic lam-alef: one RTL ligature glyph becomes two isolated glyphs in visual (reversed) run order.
    _, built = _built(pinned, bench_specs, "broken-arabic-lam-alef")
    full, split, diff = shape_and_compare(arabic, built.collection, "لا")
    assert diff is not None and full.direction == "rtl" and full.advance == 582 and diff.glyph_count_delta == 1
    assert [arabic.glyph_name(g.gid) for g in full.glyphs] == ["uniFEFB"]
    assert [g.cluster for g in split.glyphs] == [1, 0]  # visual order reversed for RTL runs
    assert split.runs[0].text == "ل" and split.runs[1].text == "ا"

    # Arabic haraka mark attachment lost (advance unchanged, offsets differ).
    _, built = _built(pinned, bench_specs, "broken-arabic-marks")
    full, split, diff = shape_and_compare(arabic, built.collection, "ب\u064e")
    assert diff is not None and diff.advance_delta == 0 and diff.glyph_count_delta == 0
    assert "x_offset" in diff.fields_changed and "y_offset" in diff.fields_changed
    assert full.glyphs[0].y_offset != 0 and split.glyphs[0].y_offset == 0

    # Arabic-Indic digit kerning.
    _, built = _built(pinned, bench_specs, "broken-arabic-digit-kerning")
    _, _, diff = shape_and_compare(arabic, built.collection, "٨٧")
    assert diff is not None and diff.advance_delta == 40 and diff.fields_changed == ("x_advance",)

    # Devanagari conjunct broken when virama is isolated.
    _, built = _built(pinned, bench_specs, "broken-deva-virama")
    full, _, diff = shape_and_compare(deva, built.collection, "क्ष")
    assert diff is not None and diff.advance_delta == 628 and diff.glyph_count_delta == 2
    assert [deva.glyph_name(g.gid) for g in full.glyphs] == ["kassadeva"]

    # Devanagari vowel sign detached from consonant: same advance, offset/cluster differ.
    _, built = _built(pinned, bench_specs, "broken-deva-vowel-signs")
    _, _, diff = shape_and_compare(deva, built.collection, "क\u0941")
    assert diff is not None and diff.advance_delta == 0 and "x_offset" in diff.fields_changed


def test_benchmark_detection_metrics_live(benchmark_run):
    summary = benchmark_run.outcomes
    assert len(summary) == 60
    broken = [o for o in summary if o.spec.kind == "broken"]
    controls = [o for o in summary if o.spec.kind == "control"]
    assert len(broken) == 30 and len(controls) == 30
    assert all(o.detection.detected for o in broken)
    assert all(o.probe_diff is not None for o in broken)
    assert all(not o.detection.detected and o.detection.witnesses == [] for o in controls)
    assert all(o.detection.candidates_tested > 0 for o in summary)
    assert all(o.headline is not None for o in broken)
    from glyphseam.benchmark import benchmark_summary

    metrics = benchmark_summary(benchmark_run)
    assert metrics["broken_detected"] == 30 and metrics["broken_detection_rate"] == 1.0
    assert metrics["broken_probes_confirmed"] == 30 and metrics["broken_invalid_probes"] == []
    assert metrics["missed_broken"] == [] and metrics["controls_flagged"] == 0
    assert metrics["false_positive_rate"] == 0.0 and metrics["false_positive_ids"] == []
    assert set(metrics["witness_kinds"]) == {"kern", "mark", "ligature"}
    for font_key, row in metrics["by_font"].items():
        assert row["broken_detected"] == row["broken"] == (12 if font_key == "noto-sans" else 9)
        assert row["controls_flagged"] == 0 and row["controls"] == 10
    w3c = w3c_pfe_reproduction(benchmark_run)
    assert w3c["config_id"] == "broken-notosans-cyr-punct"
    examples = {item["text"]: item for item in w3c["examples"]}
    assert examples["Р."]["advance_delta_units"] == 130 and examples["Р."]["advance_delta_px_at_72"] == 9.36
    assert examples["Г."]["advance_delta_units"] == 60 and examples["Г."]["advance_delta_px_at_72"] == 4.32
    assert examples["Р."]["full_glyphs"] == ["uni0420", "period"]
    # Controls also produce no difference on a representative mixed sample text.
    for outcome in controls:
        sample = CONTROL_TEXTS[outcome.spec.font_key]
        _, _, diff = shape_and_compare(benchmark_run.full_fonts[outcome.spec.font_key], outcome.built.collection, sample)
        assert diff is None, f"control {outcome.spec.config_id} differs on {sample!r}"


def test_browser_case_builder_live(benchmark_run):
    cases = build_browser_cases(benchmark_run)
    assert len(cases) == 42
    broken = [case for case in cases if case.kind == "broken"]
    controls = [case for case in cases if case.kind == "control"]
    assert len(broken) == 30 and len(controls) == 12
    assert all(case.text and case.case_id.startswith("probe:broken-") for case in broken)
    assert {case.config_id.rsplit("-", 1)[-1] for case in controls} >= {"original", "all", "isolated", "components"}
    assert all(case.text for case in controls)


def test_cli_build_coverage_detect_end_to_end_live(pinned, tmp_path, capsys):
    broken_dir = tmp_path / "broken"
    assert cli.main(["build", "--config-id", "broken-notosans-cyr-punct", "--out", str(broken_dir)]) == 0
    built_out = capsys.readouterr().out
    assert "glyphseam.css" in built_out and "family\tGlyphSeam-broken-notosans-cyr-punct" in built_out
    assert (broken_dir / "glyphseam.css").is_file() and (broken_dir / "rest.woff2").is_file()
    assert (broken_dir / "cyrillic.woff2").is_file()

    assert cli.main(["coverage", str(broken_dir / "glyphseam.css"), "--json"]) == 0
    coverage = json.loads(capsys.readouterr().out)
    assert len(coverage) == 2
    assert {row["src"] for row in coverage} == {"rest.woff2", "cyrillic.woff2"}
    cyr = next(row for row in coverage if row["src"] == "cyrillic.woff2")
    assert cyr["cmap_codepoints"] == 304 and cyr["available_cmap_in_range"] == 304

    assert cli.main(["detect", "--css", str(broken_dir / "glyphseam.css"), "--font", "noto-sans", "--json"]) == 0
    detected = json.loads(capsys.readouterr().out)
    assert detected["summary"]["detected"] is True and detected["summary"]["witnesses"] >= 1
    assert any("x_advance" in witness["diff"]["fields_changed"] for witness in detected["witnesses"])

    # --fail-on-difference exits 1 when differences exist.
    assert (
        cli.main(
            ["detect", "--css", str(broken_dir / "glyphseam.css"), "--font", "noto-sans", "--fail-on-difference", "--max-witnesses", "1"]
        )
        == 1
    )
    capsys.readouterr()

    # A subset-all control built through the same CLI has no difference.
    control_dir = tmp_path / "control"
    assert cli.main(["build", "--config-id", "control-notosans-single-subset-all", "--out", str(control_dir)]) == 0
    capsys.readouterr()
    control_css = (control_dir / "glyphseam.css").read_text(encoding="utf-8")
    assert "unicode-range" not in control_css
    assert cli.main(["detect", "--css", str(control_dir / "glyphseam.css"), "--font", "noto-sans", "--json"]) == 0
    clean = json.loads(capsys.readouterr().out)
    assert clean["summary"]["detected"] is False and clean["summary"]["witnesses"] == 0
    assert clean["summary"]["candidates_tested"] > 0


def test_repro_html_real_font_live(pinned, bench_specs):
    spec, built = _built(pinned, bench_specs, "broken-notosans-cyr-punct")
    assert subset_labels(built) == ["rest", "cyrillic"]
    repro = ReproSpec(
        case_id="probe:broken-notosans-cyr-punct",
        config_id=spec.config_id,
        title="W3C PFE style Cyrillic + period kerning loss",
        description=spec.description,
        text="Р.",
        built=built,
        full_font=pinned["fonts"]["noto-sans"],
    )
    html = build_repro_html(repro)
    again = build_repro_html(repro)
    assert html == again  # deterministic, including deterministic WOFF2 compression
    assert html.startswith("<!doctype html>") and len(html) > 150_000
    assert html.count("data:font/woff2;base64,") >= 3  # baseline full + two subsets
    assert 'font-family: "GlyphSeamFull"' in html and 'font-family: "GlyphSeamSplit"' in html
    assert "W3C PFE style Cyrillic + period kerning loss" in html
    assert "Р." in html and "U+0420 U+002E" in html
    assert "Advance delta: <b>+130</b>" in html and "743 → 873" in html
    assert "unicode-range: U+0000-03FF, U+1AB0-FFFD;" in html
    assert "unicode-range: U+0400-052F;" in html
    assert "http://" not in html and "https://" not in html and "src='http" not in html
    assert "No shaping difference" not in html


def test_regenerated_reports_match_checked_in_live(benchmark_run, tmp_path):
    paths = write_benchmark_reports(benchmark_run, tmp_path)
    generated = json.loads(paths["json"].read_text(encoding="utf-8"))
    checked_json = REPO_ROOT / "reports" / "benchmark.json"
    checked = json.loads(checked_json.read_text(encoding="utf-8"))
    assert generated["summary"] == checked["summary"]
    assert generated["w3c_pfe_reproduction"] == checked["w3c_pfe_reproduction"]
    assert len(generated["configs"]) == len(checked["configs"]) == 60
    for new, old in zip(generated["configs"], checked["configs"]):
        assert new["id"] == old["id"] and new["kind"] == old["kind"]
        assert new["detection"]["detected"] == old["detection"]["detected"]
        assert new["detection"]["candidates_tested"] == old["detection"]["candidates_tested"]
        assert new["detection"]["witnesses"] == old["detection"]["witnesses"]
        assert [s["woff2_sha256"] for s in new["subsets"]] == [s["woff2_sha256"] for s in old["subsets"]]
        new_head = new["headline_witness"]
        old_head = old["headline_witness"]
        assert (None if new_head is None else (new_head["kind"], new_head["minimal_text"])) == (
            None if old_head is None else (old_head["kind"], old_head["minimal_text"])
        )
    # CSV and Markdown are deterministic and checked in.
    assert paths["csv"].read_text(encoding="utf-8") == (REPO_ROOT / "reports" / "benchmark.csv").read_text(encoding="utf-8")
    assert paths["summary"].read_text(encoding="utf-8") == (REPO_ROOT / "reports" / "summary.md").read_text(encoding="utf-8")
