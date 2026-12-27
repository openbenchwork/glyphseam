"""Load TTF/WOFF2 fonts for FontTools inspection and HarfBuzz shaping.

HarfBuzz (as shipped in uharfbuzz) does not decode WOFF2 itself.  Browsers
decompress WOFF2 before shaping, so GlyphSeam decompresses WOFF2 with
FontTools and hands HarfBuzz the uncompressed sfnt bytes.  Glyph IDs are
directly comparable between a full font and subsets built with
``retain_gids=True``.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont


@dataclass
class LoadedFont:
    """A font ready for FontTools and HarfBuzz inspection."""

    source: str
    sfnt: bytes
    ttf: TTFont
    cmap: dict[int, str]
    glyph_order: tuple[str, ...]
    is_woff2: bool
    _hb_face: hb.Face = field(init=False, repr=False)
    _hb_font: hb.Font = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._hb_face = hb.Face(hb.Blob(self.sfnt))
        self._hb_font = hb.Font(self._hb_face)

    @property
    def hb_font(self) -> hb.Font:
        return self._hb_font

    def glyph_name(self, gid: int) -> str:
        if 0 <= gid < len(self.glyph_order):
            return self.glyph_order[gid]
        return f"gid{gid}"


def load_font_bytes(data: bytes, source: str = "<bytes>") -> LoadedFont:
    """Load a TTF/OTF or WOFF2 font from bytes."""
    if not data:
        raise ValueError("empty font data")
    is_woff2 = data[:4] == b"wOF2"
    ttf = TTFont(io.BytesIO(data), recalcTimestamp=False)
    if is_woff2:
        ttf.flavor = None
        buffer = io.BytesIO()
        ttf.save(buffer)
        sfnt = buffer.getvalue()
        # Reload so tables and the glyph order come from the sfnt stream.
        ttf = TTFont(io.BytesIO(sfnt), recalcTimestamp=False)
    else:
        sfnt = data
    cmap = dict(ttf.getBestCmap() or {})
    glyph_order = tuple(ttf.getGlyphOrder())
    return LoadedFont(
        source=source,
        sfnt=sfnt,
        ttf=ttf,
        cmap=cmap,
        glyph_order=glyph_order,
        is_woff2=is_woff2,
    )


def load_font_file(path: str | Path) -> LoadedFont:
    p = Path(path)
    return _load_font_path(str(p.resolve()), p.stat().st_mtime_ns, p.stat().st_size)


@lru_cache(maxsize=64)
def _load_font_path(path: str, _mtime_ns: int, _size: int) -> LoadedFont:
    with open(path, "rb") as handle:
        data = handle.read()
    return load_font_bytes(data, source=path)


def to_woff2_bytes(sfnt_or_ttf: bytes | Path) -> bytes:
    """Recompress an uncompressed font as WOFF2 without subsetting it."""
    data = sfnt_or_ttf.read_bytes() if isinstance(sfnt_or_ttf, Path) else sfnt_or_ttf
    # recalcTimestamp=False keeps head.modified untouched, so repeated WOFF2
    # compression of the same font is byte-for-byte deterministic.
    ttf = TTFont(io.BytesIO(data), recalcTimestamp=False)
    ttf.flavor = "woff2"
    buffer = io.BytesIO()
    ttf.save(buffer)
    return buffer.getvalue()
