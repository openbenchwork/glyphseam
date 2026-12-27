"""CSS ``@font-face`` parsing and CSS ``unicode-range`` arithmetic.

The parser is deliberately strict about the parts GlyphSeam relies on
(``font-family``, ``src`` and ``unicode-range``) and ignores descriptors it
does not need.  Character selection follows the composite-face rule used by
browsers for this project: faces are listed in stylesheet order and a
codepoint is handled by the first face whose ``unicode-range`` contains it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

import tinycss2

Interval = tuple[int, int]
MAX_CODEPOINT = 0x10FFFF
FULL_RANGE: tuple[Interval, ...] = ((0, MAX_CODEPOINT),)


class CssParseError(ValueError):
    """Raised when an ``@font-face`` rule or unicode-range is malformed."""


def normalize_ranges(ranges: Iterable[Interval]) -> tuple[Interval, ...]:
    """Sort, validate and merge overlapping or adjacent inclusive intervals."""
    items = sorted((int(a), int(b)) for a, b in ranges)
    merged: list[Interval] = []
    for start, end in items:
        if start < 0 or end < start or end > MAX_CODEPOINT:
            raise ValueError(f"invalid codepoint interval {start:#x}-{end:#x}")
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _parse_range_tokens(tokens: Sequence) -> tuple[Interval, ...]:
    ranges: list[Interval] = []
    expect_range = True
    for token in tokens:
        if token.type == "whitespace":
            continue
        if token.type == "error":
            raise CssParseError(f"invalid unicode-range token: {token.message}")
        if expect_range:
            if token.type != "unicode-range":
                raise CssParseError(f"expected unicode-range token, got {token.type}")
            start, end = token.start, token.end
            if start is None or end is None or start < 0 or end < start or end > MAX_CODEPOINT:
                raise CssParseError(f"unicode-range out of bounds: {start}-{end}")
            ranges.append((start, end))
            expect_range = False
        else:
            if token.type != "literal" or token.value != ",":
                raise CssParseError(f"expected ',' between unicode ranges, got {token.type}")
            expect_range = True
    if expect_range or not ranges:
        raise CssParseError("empty or trailing unicode-range list")
    return normalize_ranges(ranges)


def parse_unicode_range(text: str) -> tuple[Interval, ...]:
    """Parse a CSS ``unicode-range`` descriptor value into merged intervals.

    Examples: ``U+0400-04FF, U+2000-206F`` or ``U+4??``.
    """
    if not isinstance(text, str) or not text.strip():
        raise CssParseError("unicode-range must be a non-empty string")
    tokens = tinycss2.parse_component_value_list(text)
    return _parse_range_tokens(tokens)


def format_unicode_range(ranges: Iterable[Interval]) -> str:
    """Format intervals as a CSS ``unicode-range`` value (``U+XXXX`` style)."""
    norm = normalize_ranges(ranges)
    parts: list[str] = []
    for start, end in norm:
        if start == end:
            parts.append(f"U+{start:04X}")
        elif end == start + 1:
            parts.append(f"U+{start:04X}, U+{end:04X}")
        else:
            parts.append(f"U+{start:04X}-{end:04X}")
    return ", ".join(parts)


def ranges_contain(ranges: Iterable[Interval], codepoint: int) -> bool:
    for start, end in ranges:
        if start <= codepoint <= end:
            return True
        if start > codepoint:
            return False
    return False


def ranges_intersect(a: Iterable[Interval], b: Iterable[Interval]) -> tuple[Interval, ...]:
    a_norm = normalize_ranges(a)
    b_norm = normalize_ranges(b)
    out: list[Interval] = []
    i = j = 0
    while i < len(a_norm) and j < len(b_norm):
        lo = max(a_norm[i][0], b_norm[j][0])
        hi = min(a_norm[i][1], b_norm[j][1])
        if lo <= hi:
            out.append((lo, hi))
        if a_norm[i][1] < b_norm[j][1]:
            i += 1
        else:
            j += 1
    return tuple(out)


def ranges_count(ranges: Iterable[Interval]) -> int:
    """Number of codepoints covered (no enumeration of wildcard ranges)."""
    return sum(end - start + 1 for start, end in normalize_ranges(ranges))


def ranges_from_codepoints(codepoints: Iterable[int]) -> tuple[Interval, ...]:
    cps = sorted(set(int(cp) for cp in codepoints))
    if not cps:
        return ()
    out: list[Interval] = []
    start = prev = cps[0]
    for cp in cps[1:]:
        if cp == prev + 1:
            prev = cp
            continue
        out.append((start, prev))
        start = prev = cp
    out.append((start, prev))
    return tuple(out)


def ranges_subtract(ranges: Iterable[Interval], cut: Iterable[Interval]) -> tuple[Interval, ...]:
    """Return ``ranges`` minus ``cut``."""
    base = normalize_ranges(ranges)
    cuts = normalize_ranges(cut)
    out: list[Interval] = []
    for start, end in base:
        cur = start
        for cstart, cend in cuts:
            if cend < cur:
                continue
            if cstart > end:
                break
            if cstart > cur:
                out.append((cur, min(end, cstart - 1)))
            cur = max(cur, cend + 1)
            if cur > end:
                break
        if cur <= end:
            out.append((cur, end))
    return tuple(out)


@dataclass(frozen=True)
class FontFace:
    """One parsed ``@font-face`` rule."""

    family: str
    src: str
    unicode_range: tuple[Interval, ...]
    weight: str = "normal"
    style: str = "normal"
    order: int = 0
    unicode_range_explicit: bool = True

    @property
    def ranges_text(self) -> str:
        return format_unicode_range(self.unicode_range)


def _tokens_value(tokens: Sequence) -> list:
    return [t for t in tokens if t.type not in ("whitespace", "comment")]


def _parse_family(tokens: Sequence) -> str:
    value = _tokens_value(tokens)
    if not value:
        raise CssParseError("empty font-family descriptor")
    if len(value) == 1 and value[0].type == "string":
        return value[0].value
    if all(t.type == "ident" for t in value):
        return " ".join(t.value for t in value)
    raise CssParseError("unsupported font-family value")


def _parse_src(tokens: Sequence) -> str:
    value = _tokens_value(tokens)
    for token in value:
        if token.type == "url":
            return token.value
        if token.type == "function" and token.name.lower() == "url":
            args = _tokens_value(token.arguments)
            if args and args[0].type == "string":
                return args[0].value
    raise CssParseError("src descriptor has no url()")


def _parse_keyword(tokens: Sequence, default: str) -> str:
    value = _tokens_value(tokens)
    if not value:
        return default
    parts = []
    for token in value:
        if token.type == "number":
            number = float(token.value)
            parts.append(str(int(number)) if number.is_integer() else str(number))
        else:
            parts.append(str(getattr(token, "value", "")))
    return " ".join(parts)


def parse_font_faces(css_text: str) -> list[FontFace]:
    """Parse all ``@font-face`` rules from a stylesheet."""
    if not isinstance(css_text, str):
        raise CssParseError("stylesheet must be a string")
    rules = tinycss2.parse_stylesheet(css_text, skip_comments=True, skip_whitespace=True)
    faces: list[FontFace] = []
    for rule in rules:
        if rule.type == "error":
            raise CssParseError(f"stylesheet parse error: {rule.message}")
        if rule.type != "at-rule" or rule.lower_at_keyword != "font-face":
            continue
        if rule.content is None:
            raise CssParseError("@font-face rule has no block")
        declarations: dict[str, Sequence] = {}
        for decl in tinycss2.parse_declaration_list(rule.content, skip_comments=True, skip_whitespace=True):
            if decl.type == "error":
                raise CssParseError(f"@font-face declaration error: {decl.message}")
            if decl.type != "declaration":
                continue
            declarations[decl.lower_name] = decl.value
        if "font-family" not in declarations:
            raise CssParseError("@font-face rule is missing font-family")
        if "src" not in declarations:
            raise CssParseError("@font-face rule is missing src")
        family = _parse_family(declarations["font-family"])
        src = _parse_src(declarations["src"])
        if "unicode-range" in declarations:
            # Re-serialize through the tokenizer to validate strictly.
            raw = tinycss2.serialize(declarations["unicode-range"])
            unicode_range = _parse_range_tokens(declarations["unicode-range"])
            explicit = True
        else:
            raw = None
            unicode_range = FULL_RANGE
            explicit = False
        faces.append(
            FontFace(
                family=family,
                src=src,
                unicode_range=unicode_range,
                weight=_parse_keyword(declarations.get("font-weight", []), "normal"),
                style=_parse_keyword(declarations.get("font-style", []), "normal"),
                order=len(faces),
                unicode_range_explicit=explicit,
            )
        )
        _ = raw
    if not faces:
        raise CssParseError("stylesheet contains no @font-face rules")
    return faces


def select_face_index(faces: Sequence[FontFace], codepoint: int) -> int | None:
    """Return the index of the first face whose unicode-range contains a codepoint."""
    for index, face in enumerate(faces):
        if ranges_contain(face.unicode_range, codepoint):
            return index
    return None


def render_font_face_css(
    family: str,
    src: str,
    unicode_range: Iterable[Interval] | None = None,
    *,
    weight: str | None = None,
    style: str | None = None,
) -> str:
    """Render a single deterministic ``@font-face`` block."""
    lines = ["@font-face {", f'  font-family: "{family}";', f'  src: url("{src}");']
    if weight is not None:
        lines.append(f"  font-weight: {weight};")
    if style is not None:
        lines.append(f"  font-style: {style};")
    if unicode_range is not None:
        lines.append(f"  unicode-range: {format_unicode_range(unicode_range)};")
    lines.append("}")
    return "\n".join(lines)


def render_stylesheet(faces: Sequence[FontFace], family: str | None = None, src_for=None) -> str:
    """Render parsed/generated faces back into a deterministic stylesheet.

    ``src_for`` optionally maps a face to its ``src`` value (for example a
    ``data:`` URL in standalone HTML reproductions).
    """
    blocks: list[str] = []
    for index, face in enumerate(faces):
        src = src_for(face, index) if src_for is not None else face.src
        blocks.append(
            render_font_face_css(
                family if family is not None else face.family,
                src,
                face.unicode_range if face.unicode_range_explicit else None,
                weight=None if face.weight == "normal" else face.weight,
                style=None if face.style == "normal" else face.style,
            )
        )
    return "\n\n".join(blocks) + "\n"
