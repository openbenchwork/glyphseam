"""Offline tests for relation components, candidate generation, minimization and diffs."""

from __future__ import annotations

import pytest

from glyphseam import analysis
from glyphseam.analysis import (
    Candidate,
    DetectionResult,
    Witness,
    detect,
    generate_candidates,
    minimize_sequence,
    relation_components,
)
from glyphseam.collection import FontCollection
from glyphseam.css import FontFace
from glyphseam.relations import KernRule, LigatureRule, MarkRule, RelationSet
from glyphseam.shaping import ShapeGlyph, ShapingResult, compare_shapings
from glyphseam.suite import _control_components


def _collection(loaded, face_ranges):
    faces = tuple(
        FontFace(family="F", src=f"f{i}.woff2", unicode_range=ranges, order=i)
        for i, ranges in enumerate(face_ranges)
    )
    return FontCollection(name="c", faces=faces, fonts=tuple(loaded for _ in faces), family="F")


def _kern(left, right, value):
    return KernRule(left=left, right=right, value=value, field="XAdvance (1)", lookup=2, features=("kern",))


def _lig(components, glyph="liga"):
    return LigatureRule(components=tuple(components), ligature_glyph=glyph, lookup=9, features=("liga",))


def test_relation_components_merges_kern_ligature_and_mark_edges():
    cmap = {cp: f"g{cp:04X}" for cp in (0x41, 0x42, 0x43, 0x61, 0x62, 0x0301, 0x0302, 0x25CC, 0x5D0)}
    relations = RelationSet(
        kern={(("A", "B")): _kern("A", "B", -50)},
        ligatures={"ab": _lig(("a", "b"), "ab_lig")},
        mark_rules=(
            MarkRule(
                kind="mark-base",
                mechanism="GPOS MarkBasePos",
                lookup=3,
                features=("mark",),
                anchors=(("A", (0,)), ("b", (0,))),
                marks_by_class=(("\u0301", "\u0302"),),
            ),
        ),
    )
    comps = relation_components(relations, cmap)
    # A-B (kern), a-b (ligature), and A/b + U+0301/U+0302 (mark rule) form one component.
    big = next(comp for comp in comps if 0x41 in comp)
    assert big == sorted([0x41, 0x42, 0x61, 0x62, 0x0301, 0x0302])
    # Unused C, dotted circle and Hebrew alef stay isolated here.
    assert sorted(c[0] for c in comps if len(c) == 1) == sorted([0x43, 0x25CC, 0x5D0])


def test_control_components_keep_marks_and_dotted_circle_together():
    cmap = {cp: f"g{cp:04X}" for cp in (0x41, 0x61, 0x25CC, 0x0301, 0x1CE2, 0x0903)}
    relations = RelationSet(
        ligatures={"ः᳢": _lig(("\u0903", "\u1CE2"), "visarga_lig")},
    )
    plain = relation_components(relations, cmap)
    assert any(0x0903 in comp and 0x1CE2 in comp and 0x25CC not in comp for comp in plain)
    safe = _control_components(relations, cmap)
    main = next(comp for comp in safe if 0x25CC in comp)
    # All combining marks are merged with the dotted-circle component.
    for cp in (0x0301, 0x1CE2, 0x0903):
        assert cp in main
    assert 0x41 not in main and 0x61 not in main


def test_generate_candidates_ranks_kern_and_marks_by_boundary(synthetic_loaded):
    # Face 0: A, C; Face 1: B, é
    collection = _collection(synthetic_loaded, [((0x41, 0x41), (0x43, 0x43)), ((0x42, 0x42), (0xE9, 0xE9))])
    relations = RelationSet(
        kern={
            ("A", "B"): _kern("A", "B", -20),
            ("C", "B"): _kern("C", "B", -90),
            ("A", "C"): _kern("A", "C", 10),  # within face 0
            ("B", "é"): _kern("B", "é", 15),  # within face 1
        },
        ligatures={"AC": _lig(("A", "C"))},  # within face 0
        mark_rules=(
            MarkRule(
                kind="mark-base",
                mechanism="GPOS MarkBasePos",
                lookup=3,
                features=("mark",),
                anchors=(("B", (0,)), ("é", (0,))),
                marks_by_class=(("A", "C"),),
            ),
        ),
    )
    candidates = generate_candidates(
        collection, relations, max_per_group=2, max_within_per_group=1, max_per_kind=20, include_within=True
    )
    cross_kern = [c for c in candidates if c.kind == "kern" and c.cross_subset]
    assert [c.text for c in cross_kern] == ["CB", "AB"]  # stronger kerning first within boundary (0,1)
    assert all(c.face_indices == (0, 1) for c in cross_kern)
    assert [c.text for c in candidates if c.kind == "kern" and not c.cross_subset] == ["AC", "Bé"]  # top within per face
    assert [c.text for c in candidates if c.kind == "ligature"] == ["AC"]
    mark_texts = [c.text for c in candidates if c.kind == "mark" and c.cross_subset]
    assert mark_texts and all(set(c.face_indices) == {0, 1} for c in candidates if c.kind == "mark" and c.cross_subset)
    # Cross-subset candidates sort before within-subset candidates of the same kind.
    assert candidates.index(cross_kern[0]) < candidates.index(next(c for c in candidates if c.text == "AC" and c.kind == "kern"))
    # Determinism and no cross candidates when only cross_only requested.
    again = generate_candidates(
        collection, relations, max_per_group=2, max_within_per_group=1, max_per_kind=20, include_within=True
    )
    assert [c.as_dict() for c in candidates] == [c.as_dict() for c in again]
    cross_only = generate_candidates(
        collection, relations, max_per_group=2, max_within_per_group=1, max_per_kind=20, include_within=False
    )
    assert all(c.cross_subset for c in cross_only)
    assert {c.kind for c in cross_only} == {"kern", "mark"}


def test_generate_candidates_respects_per_kind_cap(synthetic_loaded):
    collection = _collection(synthetic_loaded, [((0x41, 0x41),), ((0x42, 0x42), (0x43, 0x43), (0xE9, 0xE9))])
    relations = RelationSet(kern={(left, right): _kern(left, right, -10) for left in "ABC" for right in "ABC" if (left, right) != ("A", "A")})
    candidates = generate_candidates(collection, relations, max_per_kind=3, include_within=False)
    assert len(candidates) == 3 and all(c.kind == "kern" for c in candidates)


def test_compare_shapings_reports_fields_and_summary():
    full = ShapingResult(
        text="ab",
        direction="ltr",
        script="Latn",
        glyphs=(ShapeGlyph(1, 0, 600, 0, 0, 0), ShapeGlyph(2, 1, 600, 0, 0, 0)),
        advance=1200,
    )
    same = compare_shapings(full, full)
    assert same is None
    split = ShapingResult(
        text="ab",
        direction="ltr",
        script="Latn",
        glyphs=(ShapeGlyph(1, 0, 500, 0, 0, 0), ShapeGlyph(2, 1, 600, 0, 0, 20)),
        advance=1100,
    )
    diff = compare_shapings(full, split)
    assert diff is not None
    assert diff.advance_delta == -100 and diff.glyph_count_delta == 0
    assert diff.fields_changed == ("x_advance", "y_offset")
    assert diff.first_glyph_mismatch == 0
    summary = diff.summary()
    assert summary["advance_delta"] == -100 and summary["glyph_count_delta"] == 0
    fewer = ShapingResult(text="ab", direction="ltr", script="Latn", glyphs=(ShapeGlyph(9, 0, 900, 0, 0, 0),), advance=900)
    diff2 = compare_shapings(full, fewer)
    assert diff2 is not None and diff2.glyph_count_delta == -1 and "glyph_count" in diff2.fields_changed
    assert diff2.first_glyph_mismatch == 0


def test_minimize_sequence_fake_shaping(monkeypatch):
    def fake_shape_and_compare(_full, _collection, text):
        present = "a" in text and "b" in text
        full = ShapingResult(text=text, direction="ltr", script="Latn", glyphs=(ShapeGlyph(1, 0, 100, 0, 0, 0),), advance=100)
        if present:
            split = ShapingResult(
                text=text, direction="ltr", script="Latn", glyphs=(ShapeGlyph(1, 0, 0, 0, 0, 0), ShapeGlyph(2, 1, 0, 0, 0, 0)), advance=0
            )
            return full, split, compare_shapings(full, split)
        return full, full, None

    monkeypatch.setattr(analysis, "shape_and_compare", fake_shape_and_compare)
    minimal, full, split, diff, checks = minimize_sequence(None, None, "xxabxx")
    assert minimal == "ab" and diff is not None and split.advance == 0 and full.advance == 100
    assert checks >= 1
    with pytest.raises(ValueError):
        minimize_sequence(None, None, "xxxx")


def test_detect_minimizes_and_dedupes_witnesses_offline(monkeypatch, synthetic_loaded):
    # Face 0 handles 'a'; face 1 handles 'b' and 'x'.  The fake shaper does not use the font.
    collection = _collection(synthetic_loaded, [((0x61, 0x61),), ((0x62, 0x62), (0x78, 0x78))])
    fake_candidates = [
        Candidate("xab", "kern", "synthetic", collection.face_indices("xab"), True, {"value": -30}),
        Candidate("xxabxx", "kern", "synthetic", collection.face_indices("xxabxx"), True, {"value": -20}),
        Candidate("AB", "kern", "synthetic", collection.face_indices("AB"), True, {"value": -10}),
    ]
    monkeypatch.setattr(analysis, "generate_candidates", lambda *_args, **_kwargs: fake_candidates)

    def fake_shape_and_compare(_full, _collection, text):
        differs = "a" in text and "b" in text
        full = ShapingResult(text=text, direction="ltr", script="Latn", glyphs=(ShapeGlyph(1, 0, 100, 0, 0, 0),), advance=100)
        if differs:
            split = ShapingResult(text=text, direction="ltr", script="Latn", glyphs=(ShapeGlyph(2, 0, 90, 0, 0, 0),), advance=90)
            return full, split, compare_shapings(full, split)
        return full, full, None

    monkeypatch.setattr(analysis, "shape_and_compare", fake_shape_and_compare)
    result = detect(synthetic_loaded, collection, RelationSet(), include_within=False)
    assert isinstance(result, DetectionResult)
    assert result.candidates_tested == 3
    # Both differing candidates minimize to "ab" (kept cross-subset); the duplicate is kept once.
    assert [w.minimal_text for w in result.witnesses] == ["ab"]
    assert result.detected and result.witnesses[0].original_text == "xab"
    assert result.witnesses[0].cross_subset and result.witnesses[0].face_indices == (0, 1)
    assert result.witnesses[0].minimization_checks >= 1
    # A non-cross candidate is not minimized down to a single character when that would lose the boundary.
    assert collection.is_cross_subset("ab") and not collection.is_cross_subset("a")


def _dummy_witness(text: str, kind: str, adv: int) -> Witness:
    full = ShapingResult(text=text, direction="ltr", script="Latn", glyphs=(ShapeGlyph(1, 0, 600, 0, 0, 0),), advance=600)
    split = ShapingResult(
        text=text,
        direction="ltr",
        script="Latn",
        glyphs=(ShapeGlyph(1, 0, 600 - adv, 0, 0, 0),),
        advance=600 - adv,
    )
    diff = compare_shapings(full, split)
    assert diff is not None
    return Witness(
        original_text=text + "x",
        minimal_text=text,
        kind=kind,
        mechanism="synthetic",
        evidence={},
        face_indices=(0, 1),
        face_ranges=("U+0041", "U+0042"),
        cross_subset=True,
        diff=diff,
        full=full,
        split=split,
        minimization_checks=2,
    )


def test_choose_headline_witness_and_serialization():
    from glyphseam.benchmark import choose_headline_witness

    w1 = _dummy_witness("AB", "kern", 20)
    w2 = _dummy_witness("BC", "ligature", 200)
    detection = DetectionResult(candidates_tested=2, candidates_by_kind={"kern": 1, "ligature": 1}, witnesses=[w1, w2])
    assert choose_headline_witness(detection, "BC") is w2
    assert choose_headline_witness(detection, "ZZ") is w2  # largest impact when no probe match
    assert choose_headline_witness(DetectionResult(0, {}), "AB") is None
    data = w1.as_dict()
    assert data["minimal_text"] == "AB" and data["diff"]["advance_delta"] == -20
    assert data["full"]["glyphs"][0]["x_advance"] == 600
