"""Offline tests for cmap coverage, font loading and the pinned-font manifest."""

from __future__ import annotations

import pytest

from glyphseam.cmap import brief_ranges, cmap_summary, coverage_for_ranges, missing_cmap_ranges
from glyphseam.fontio import load_font_bytes, to_woff2_bytes
from glyphseam.fonts import FONT_PINS, LICENSE_PIN, NOTO_COMMIT, ensure_font, runtime_dir


def test_load_synthetic_ttf_and_woff2_roundtrip(synthetic_ttf_bytes: bytes, synthetic_loaded):
    assert synthetic_loaded.cmap == {0x41: "g0041", 0x42: "g0042", 0x43: "g0043", 0xE9: "g00E9"}
    assert synthetic_loaded.glyph_order[0] == ".notdef"
    assert synthetic_loaded.glyph_name(1) == "g0041"
    assert synthetic_loaded.is_woff2 is False
    woff2 = to_woff2_bytes(synthetic_ttf_bytes)
    assert woff2[:4] == b"wOF2"
    from_woff2 = load_font_bytes(woff2, source="synthetic.woff2")
    assert from_woff2.is_woff2 is True
    assert from_woff2.cmap == synthetic_loaded.cmap
    assert from_woff2.glyph_order == synthetic_loaded.glyph_order
    assert from_woff2.sfnt[:4] in (b"\x00\x01\x00\x00", b"true", b"OTTO")
    with pytest.raises(ValueError):
        load_font_bytes(b"")


def test_coverage_for_ranges_counts_and_missing_ranges():
    cmap = {0x41: "A", 0x42: "B", 0x61: "a", 0x0301: "acute"}
    advertised = ((0x41, 0x43), (0x61, 0x61), (0x0300, 0x0302))
    report = coverage_for_ranges(cmap, advertised)
    assert report.advertised_codepoints == 3 + 1 + 3
    assert report.cmap_codepoints == 4
    assert report.covered_cmap_codepoints == 4
    assert report.missing_from_cmap == 3
    assert report.cmap_outside_range == 0
    assert report.as_dict()["missing_from_cmap"] == 3
    # Missing ranges are the advertised codepoints that have no glyph (rustled by interval arithmetic).
    assert missing_cmap_ranges(cmap, ((0x41, 0x41),)) == ()
    assert missing_cmap_ranges(cmap, ((0x41, 0x50),)) == ((0x43, 0x50),)
    assert missing_cmap_ranges(cmap, ((0x41, 0x41), (0x50, 0x5A))) == ((0x50, 0x5A),)
    cmap_only = coverage_for_ranges(cmap, ((0x41, 0x41),))
    assert cmap_only.covered_cmap_codepoints == 1 and cmap_only.cmap_outside_range == 3


def test_cmap_summary_and_brief_ranges():
    cmap = {0x41: "A", 0x42: "B", 0x61: "a"}
    summary = cmap_summary(cmap)
    assert summary["codepoints"] == 3 and summary["min"] == "U+0041" and summary["max"] == "U+0061"
    assert summary["ranges"] == 2 and summary["brief"] == "U+0041, U+0042, U+0061"
    ranges = [(i * 0x100, i * 0x100 + 1) for i in range(12)]
    brief = brief_ranges(ranges, max_ranges=3)
    assert "(+9 ranges)" in brief and brief.startswith("U+0000, U+0001, U+0100, U+0101, U+0200, U+0201")
    assert brief_ranges([]) == "(none)"


def test_font_pin_manifest_integrity():
    assert set(FONT_PINS) == {"noto-sans", "noto-sans-arabic", "noto-sans-devanagari"}
    for key, pin in FONT_PINS.items():
        assert pin.key == key
        assert NOTO_COMMIT in pin.url
        assert len(pin.sha256) == 64 and int(pin.sha256, 16) >= 0
        assert pin.size > 10_000 and pin.license == "OFL-1.1"
        assert pin.filename.endswith(".ttf") and not pin.filename.endswith("[wdth,wght].ttf")
    assert NOTO_COMMIT in LICENSE_PIN.url and LICENSE_PIN.filename == "OFL-Noto.txt"
    with pytest.raises(KeyError):
        ensure_font("not-a-pinned-font")


def test_runtime_dir_respects_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("GLYPHSEAM_RUNTIME", str(tmp_path / "rt"))
    assert runtime_dir() == (tmp_path / "rt").resolve()
