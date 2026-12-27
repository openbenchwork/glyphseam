"""Shared test fixtures and helpers (offline synthetic fonts, live pinned fonts)."""

from __future__ import annotations

import io

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from glyphseam.collection import FontCollection
from glyphseam.css import FULL_RANGE, FontFace
from glyphseam.fontio import LoadedFont, load_font_bytes

SYNTH_CHARS = ("A", "B", "C", "é")


def _box(width: int = 600):
    pen = TTGlyphPen(None)
    pen.moveTo((50, 0))
    pen.lineTo((width - 50, 0))
    pen.lineTo((width - 50, 700))
    pen.lineTo((50, 700))
    pen.closePath()
    return pen.glyph()


def make_synthetic_ttf(chars: tuple[str, ...] = SYNTH_CHARS, advance: int = 600) -> bytes:
    """Build a tiny valid TrueType font with one box glyph per char."""
    names = [f"g{ord(ch):04X}" for ch in chars]
    glyph_order = [".notdef"] + names
    glyphs = {".notdef": _box(500), **{name: _box(advance) for name in names}}
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap({ord(ch): name for ch, name in zip(chars, names)})
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (500 if name == ".notdef" else advance, 50) for name in glyph_order})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "GlyphSeamSynthetic", "styleName": "Regular"})
    builder.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    builder.setupPost()
    buffer = io.BytesIO()
    builder.save(buffer)
    return buffer.getvalue()


def make_synthetic_collection(loaded: LoadedFont, split_specs: list[tuple[str, tuple[tuple[int, int], ...]]]) -> FontCollection:
    faces = tuple(
        FontFace(family="GlyphSeamSynthetic", src=f"{name}.woff2", unicode_range=ranges, order=index)
        for index, (name, ranges) in enumerate(split_specs)
    )
    return FontCollection(
        name="synthetic",
        faces=faces,
        fonts=tuple(loaded for _ in faces),
        family="GlyphSeamSynthetic",
    )


@pytest.fixture(scope="session")
def synthetic_ttf_bytes() -> bytes:
    return make_synthetic_ttf()


@pytest.fixture(scope="session")
def synthetic_loaded(synthetic_ttf_bytes: bytes) -> LoadedFont:
    return load_font_bytes(synthetic_ttf_bytes, source="synthetic.ttf")


@pytest.fixture(scope="session")
def single_full_face() -> tuple[FontFace, ...]:
    return (FontFace(family="Solo", src="solo.ttf", unicode_range=FULL_RANGE, unicode_range_explicit=False),)


@pytest.fixture(scope="session")
def pinned():
    from glyphseam.fontio import load_font_file
    from glyphseam.fonts import ensure_fonts
    from glyphseam.relations import extract_relations
    from glyphseam.suite import FONT_KEYS

    paths = ensure_fonts(list(FONT_KEYS))
    fonts = {key: load_font_file(paths[key]) for key in FONT_KEYS}
    relations = {key: extract_relations(fonts[key]) for key in FONT_KEYS}
    return {"paths": paths, "fonts": fonts, "relations": relations}


@pytest.fixture(scope="session")
def bench_specs(pinned):
    from glyphseam.suite import FONT_KEYS, build_benchmark_specs

    cmaps = {key: pinned["fonts"][key].cmap for key in FONT_KEYS}
    specs = build_benchmark_specs(cmaps, pinned["relations"])
    return {spec.config_id: spec for spec in specs}


@pytest.fixture(scope="session")
def benchmark_run(pinned):
    from glyphseam.benchmark import run_benchmark

    return run_benchmark()
