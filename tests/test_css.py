"""Offline tests for CSS parsing and unicode-range arithmetic."""

from __future__ import annotations

import pytest

from glyphseam.css import (
    CssParseError,
    FontFace,
    format_unicode_range,
    normalize_ranges,
    parse_font_faces,
    parse_unicode_range,
    ranges_contain,
    ranges_count,
    ranges_from_codepoints,
    ranges_intersect,
    ranges_subtract,
    render_font_face_css,
    render_stylesheet,
    select_face_index,
)

SAMPLE_CSS = """
/* a comment */
@import url("ignored.css");
@font-face {
  font-family: "Demo Sans";
  src: url(./demo-cyrillic.woff2) format("woff2");
  unicode-range: U+0400-04FF, U+2000-206F;
  font-weight: 400;
  font-style: normal;
}
@font-face {
  font-family: 'Demo Sans';
  src: url("demo-latin.woff2?v=2") format("woff2");
  unicode-range: U+0-3FF;
}
@font-face {
  font-family: Demo Sans;
  src: local("Nope"), url(demo-rest.woff2);
  font-weight: 700;
}
.rule { color: red; }
"""


def test_parse_unicode_range_ranges_and_wildcards():
    assert parse_unicode_range("U+0400-04FF, U+2000-206F") == ((0x0400, 0x04FF), (0x2000, 0x206F))
    assert parse_unicode_range("u+4??") == ((0x0400, 0x04FF),)
    assert parse_unicode_range("U+0-7F") == ((0, 0x7F),)
    assert parse_unicode_range("U+10FFFF") == ((0x10FFFF, 0x10FFFF),)
    # Adjacent ranges merge during normalization.
    assert parse_unicode_range("U+41-45, U+46-50") == ((0x41, 0x50),)
    assert parse_unicode_range("U+00A0, U+00A1, U+00A3") == ((0x00A0, 0x00A1), (0x00A3, 0x00A3))


@pytest.mark.parametrize(
    "text",
    ["", "   ", "foo", "U+", "U+110000", "U+0410-0400", "U+0400-04FF,", ", U+0400", "U+4?0", "U+1234567", "U+0400 U+0500"],
)
def test_parse_unicode_range_rejects_malformed(text: str):
    with pytest.raises(CssParseError):
        parse_unicode_range(text)


def test_format_unicode_range_and_normalize_errors():
    assert format_unicode_range([(0x0410, 0x0415), (0x0417, 0x0417)]) == "U+0410-0415, U+0417"
    assert format_unicode_range([(0x41, 0x42)]) == "U+0041, U+0042"
    assert normalize_ranges([(0x50, 0x60), (0x41, 0x50)]) == ((0x41, 0x60),)
    with pytest.raises(ValueError):
        normalize_ranges([(5, 4)])
    with pytest.raises(ValueError):
        normalize_ranges([(-1, 3)])
    with pytest.raises(ValueError):
        normalize_ranges([(0, 0x110000)])


def test_range_arithmetic_helpers():
    a = ((0, 0x20), (0x41, 0x5A), (0x100, 0x200))
    b = ((0x10, 0x50), (0x300, 0x310))
    assert ranges_intersect(a, b) == ((0x10, 0x20), (0x41, 0x50))
    assert ranges_subtract(a, b) == ((0, 0xF), (0x51, 0x5A), (0x100, 0x200))
    assert ranges_subtract(((0x41, 0x5A),), ((0x40, 0x5B),)) == ()
    assert ranges_count(a) == 0x21 + 0x1A + 0x101
    assert ranges_from_codepoints([3, 1, 2, 10]) == ((1, 3), (10, 10))
    assert ranges_from_codepoints([]) == ()
    assert ranges_contain(a, 0x41)
    assert not ranges_contain(a, 0x40)
    assert ranges_contain(a, 0x200)


def test_parse_font_faces_from_stylesheet():
    faces = parse_font_faces(SAMPLE_CSS)
    assert len(faces) == 3
    first, second, third = faces
    assert first.family == "Demo Sans"
    assert first.src == "./demo-cyrillic.woff2"
    assert first.unicode_range == ((0x0400, 0x04FF), (0x2000, 0x206F))
    assert first.unicode_range_explicit and first.weight == "400" and first.order == 0
    assert second.family == "Demo Sans"
    assert second.src == "demo-latin.woff2?v=2"
    assert second.unicode_range == ((0, 0x3FF),) and second.order == 1
    # Missing unicode-range defaults to the full Unicode range.
    assert third.family == "Demo Sans"
    assert third.src == "demo-rest.woff2"
    assert third.unicode_range == ((0, 0x10FFFF),)
    assert not third.unicode_range_explicit and third.weight == "700" and third.order == 2


@pytest.mark.parametrize(
    "css",
    [
        "",
        ".a { color: red }",
        "@font-face { src: url(a.woff2); }",
        "@font-face { font-family: X; }",
        "@font-face { font-family: X; src: local('only-local'); }",
        "@font-face { font-family: X; src: url(a.woff2); unicode-range: nope; }",
        "@font-face { font-family: X; src: url(a.woff2); color red }",
        "@font-face;",
    ],
)
def test_parse_font_faces_rejects_invalid_rules(css: str):
    with pytest.raises(CssParseError):
        parse_font_faces(css)


def test_select_face_index_first_match_wins_and_default_range():
    faces = (
        FontFace(family="F", src="a.woff2", unicode_range=((0x40, 0x50),), order=0),
        FontFace(family="F", src="b.woff2", unicode_range=((0x00, 0x3F), (0x41, 0x60)), order=1),
        FontFace(family="F", src="c.woff2", unicode_range=((0, 0x10FFFF),), unicode_range_explicit=False, order=2),
    )
    # U+0041 belongs to both faces 0 and 1; first declared face wins.
    assert select_face_index(faces, 0x41) == 0
    assert select_face_index(faces, 0x40) == 0
    assert select_face_index(faces, 0x60) == 1
    assert select_face_index(faces, 0x70) == 2
    assert select_face_index(faces, 0x1F600) == 2
    only_limited = (
        FontFace(family="F", src="a.woff2", unicode_range=((0x41, 0x5A),)),
        FontFace(family="F", src="b.woff2", unicode_range=((0x61, 0x7A),)),
    )
    assert select_face_index(only_limited, 0x30) is None


def test_render_css_roundtrip():
    face = FontFace(family="Fam", src="a.woff2", unicode_range=parse_unicode_range("U+0041-005A, U+0301"))
    css = render_font_face_css("Fam", "a.woff2", face.unicode_range, weight="700")
    assert 'font-family: "Fam";' in css and "unicode-range: U+0041-005A, U+0301;" in css and "font-weight: 700;" in css
    parsed = parse_font_faces(css)
    assert parsed[0].family == "Fam" and parsed[0].unicode_range == face.unicode_range and parsed[0].weight == "700"
    faces = [
        FontFace(family="F", src="a.woff2", unicode_range=((0x41, 0x5A),), unicode_range_explicit=True),
        FontFace(family="F", src="b.woff2", unicode_range=((0, 0x10FFFF),), unicode_range_explicit=False),
    ]
    sheet = render_stylesheet(faces, src_for=lambda _face, index: f"file{index}.woff2")
    assert 'url("file0.woff2")' in sheet and 'url("file1.woff2")' in sheet
    reparsed = parse_font_faces(sheet)
    assert len(reparsed) == 2 and not reparsed[1].unicode_range_explicit
