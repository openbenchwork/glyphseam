"""Offline tests for deterministic partitioning and subsetting on synthetic fonts."""

from __future__ import annotations

import hashlib

import pytest

from glyphseam.css import FULL_RANGE, parse_font_faces
from glyphseam.fontio import load_font_bytes, load_font_file
from glyphseam.shaping import shape_collection, shape_text
from glyphseam.subsets import (
    CollectionSpec,
    SubsetSpec,
    build_collection,
    build_subset_bytes,
    materialize_subset,
    partition_specs,
    subset_cache_key,
    subset_codepoints,
)

FAKE_PIN_SHA = "0" * 64


def test_partition_specs_merges_only_unavailable_gaps():
    # Cmap has A, B, C, é; D..Z are unavailable gaps, 0x61-0x7A unavailable, space is available.
    cmap = {0x20: "space", 0x41: "A", 0x42: "B", 0x43: "C", 0xE9: "eacute"}
    specs = partition_specs(
        "synthetic",
        cmap,
        {"letters": [0x41, 0x42, 0x43, 0xE9], "other": [0x20]},
    )
    by_name = {spec.name: spec for spec in specs}
    # A-C and é merge because D..Z and 0x61..0xE8 contain no available cmap codepoint
    # (the gap codepoints are unavailable in this font, so the CSS range cannot steal
    # a character from another group).
    assert by_name["letters"].ranges == ((0x41, 0xE9),)
    assert by_name["other"].ranges == ((0x20, 0x20),)
    assert subset_codepoints(cmap, by_name["letters"].ranges) == [0x41, 0x42, 0x43, 0xE9]


def test_partition_specs_does_not_merge_over_other_groups():
    cmap = {0x41: "A", 0x42: "B", 0x43: "C", 0x44: "D"}
    specs = partition_specs("synthetic", cmap, {"left": [0x41, 0x43], "right": [0x42, 0x44]})
    by_name = {spec.name: spec for spec in specs}
    assert by_name["left"].ranges == ((0x41, 0x41), (0x43, 0x43))
    assert by_name["right"].ranges == ((0x42, 0x42), (0x44, 0x44))


def test_partition_specs_rejects_bad_assignments():
    cmap = {0x41: "A", 0x42: "B"}
    with pytest.raises(ValueError):
        partition_specs("synthetic", cmap, {"left": [0x41]})  # missing 0x42
    with pytest.raises(ValueError):
        partition_specs("synthetic", cmap, {"left": [0x41, 0x42], "right": [0x42]})  # overlap
    with pytest.raises(ValueError):
        partition_specs("synthetic", cmap, {"left": [0x41], "right": [0x42], "x": [0x43]})  # not in cmap


def test_subset_cache_key_is_deterministic_and_range_order_independent():
    a = subset_cache_key(FAKE_PIN_SHA, [(0x41, 0x5A), (0x61, 0x7A)])
    b = subset_cache_key(FAKE_PIN_SHA, [(0x61, 0x7A), (0x41, 0x5A)])
    c = subset_cache_key(FAKE_PIN_SHA, [(0x41, 0x7B)])
    assert a == b and a != c and len(a) == 64


def test_build_subset_bytes_synthetic_deterministic_and_gid_preserving(synthetic_loaded):
    first = build_subset_bytes(synthetic_loaded, ((0x41, 0x41), (0x42, 0x42)))
    second = build_subset_bytes(synthetic_loaded, ((0x42, 0x42), (0x41, 0x42)))
    assert first[0] == second[0] and first[1] == second[1]
    ttf_bytes, woff2_bytes, count = first
    assert count == 2 and woff2_bytes[:4] == b"wOF2"
    reloaded = load_font_bytes(woff2_bytes, source="subset.woff2")
    assert reloaded.cmap == {0x41: "g0041", 0x42: "g0042"}
    # retain_gids=True keeps the original glyph IDs so shaping records remain comparable.
    full_a = shape_text(synthetic_loaded, "A")
    sub_a = shape_text(reloaded, "A")
    assert full_a.glyphs == sub_a.glyphs and full_a.advance == sub_a.advance == 600
    # Range without any cmap codepoints yields a valid .notdef-only font.
    ttf_empty, woff2_empty, empty_count = build_subset_bytes(synthetic_loaded, ((0xE000, 0xF8FF),))
    assert empty_count == 0 and woff2_empty[:4] == b"wOF2"
    assert load_font_bytes(ttf_empty).cmap == {}


def test_materialize_subset_cache_and_collection_build(synthetic_loaded, synthetic_ttf_bytes, tmp_path):
    cache_root = tmp_path / "cache"
    first = materialize_subset(synthetic_loaded, "synthetic", FAKE_PIN_SHA, [(0x41, 0x41)], cache_root=cache_root)
    second = materialize_subset(synthetic_loaded, "synthetic", FAKE_PIN_SHA, [(0x41, 0x41)], cache_root=cache_root)
    assert first.cache_key == second.cache_key
    assert first.ttf_sha256 == second.ttf_sha256 and first.woff2_sha256 == second.woff2_sha256
    assert first.ttf_sha256 == hashlib.sha256(first.ttf_path.read_bytes()).hexdigest()
    assert load_font_file(first.woff2_path).cmap == {0x41: "g0041"}

    spec = CollectionSpec(
        config_id="split-ab",
        font_key="synthetic",
        subsets=(SubsetSpec("a", ((0x41, 0x41),)), SubsetSpec("rest", ((0x00, 0x40), (0x42, 0x10FFFF)))),
        kind="broken",
        description="A separated from B",
        probe="AB",
    )
    out_dir = tmp_path / "out"
    built = build_collection(spec, synthetic_loaded, FAKE_PIN_SHA, family="SynthSplit", out_dir=out_dir, use_cache=True)
    assert (out_dir / "glyphseam.css").is_file() and (out_dir / "a.woff2").is_file() and (out_dir / "rest.woff2").is_file()
    faces = parse_font_faces((out_dir / "glyphseam.css").read_text(encoding="utf-8"))
    assert [face.src for face in faces] == ["a.woff2", "rest.woff2"]
    assert faces[0].unicode_range == ((0x41, 0x41),) and faces[1].unicode_range == ((0, 0x40), (0x42, 0x10FFFF))
    assert built.collection.face_indices("AB") == (0, 1)
    assert built.collection.runs("AB")[0].face_index == 0 and built.collection.runs("AB")[1].face_index == 1
    # Without kerning/layout tables the synthetic split still shapes with per-run fonts.
    split = shape_collection(built.collection, "AB")
    assert split.advance == 1200 and [glyph.gid for glyph in split.glyphs] == [1, 2]
    assert split.runs[0].text == "A" and split.runs[1].text == "B"


def test_original_control_build_uses_full_font(synthetic_loaded, synthetic_ttf_bytes, tmp_path):
    spec = CollectionSpec(config_id="ctrl-orig", font_key="synthetic", subsets=(), kind="control", use_original=True)
    built = build_collection(spec, synthetic_loaded, FAKE_PIN_SHA, out_dir=tmp_path / "orig")
    assert built.artifacts == ()
    assert built.collection.faces[0].unicode_range == FULL_RANGE
    assert built.collection.faces[0].unicode_range_explicit is False
    assert built.collection.fonts[0] is synthetic_loaded
    assert (tmp_path / "orig" / "synthetic-original.ttf").read_bytes() == synthetic_ttf_bytes
    assert "unicode-range" not in built.css
